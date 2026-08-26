#!/usr/bin/env python3
"""NAS_CONSOLIDATE — format-bucket consolidation engine.

Phases, each explicit and separately invoked:

    discover   read-only walk + SHA-256 of every candidate. Writes nothing
               outside the state directory.
    plan       group by content hash, elect one ORIGINAL per group, route
               duplicates to the duplicates bucket. Pure computation.
    execute    copy -> fsync -> re-hash at destination -> rename into place
               -> delete source. Journaled per file, resumable, interruptible.
    verify     re-hash a sample (or all) of placed files against the journal.
    status     print current progress as JSON.

SAFETY MODEL
------------
* `execute` is refused unless BOTH --execute and --i-understand are passed.
  Without them every phase is a dry run.
* A source file is deleted ONLY after its bytes are re-read from the
  destination and the SHA-256 matches. Any mismatch aborts that file and
  leaves the source untouched.
* The destination root is never scanned as a source, and refused outright if
  it sits inside any source root.
* The state directory must live outside every source root and outside the
  destination root.
* Every action is appended to a JSONL journal and fsynced before the next
  step, so an interrupted run resumes without redoing or double-deleting.
* Symlinks are never followed and never moved; they are recorded.
* Synology/OS system material is excluded, never moved, never deleted.

No literal live path, share name, host, or credential is embedded here; all
paths arrive as arguments. Python 3.8+, standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import time
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone

ENGINE_VERSION = "1.0.0"
JOURNAL_SCHEMA = "1.0.0"

# --------------------------------------------------------------------------
# Buckets. Order matters: first match wins.
# --------------------------------------------------------------------------
BUCKETS = {
    "ZIP": {
        ".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".tbz", ".tbz2",
        ".xz", ".txz", ".zst", ".lz", ".lz4", ".lzma", ".cab", ".arj", ".z",
    },
    "MARKDOWN": {".md", ".markdown", ".mdown", ".mkd", ".mdx", ".rmd"},
    "CSV": {".csv", ".tsv", ".tab"},
    "JSON": {".json", ".jsonl", ".ndjson", ".geojson", ".json5"},
    "PYTHON_SH": {
        ".py", ".pyw", ".pyi", ".pyx", ".pyc", ".pyo", ".pyd", ".ipynb",
        ".sh", ".bash", ".zsh", ".ksh", ".command", ".bat", ".ps1",
    },
    "IMAGES": {
        ".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".gif", ".bmp", ".tif",
        ".tiff", ".heic", ".heif", ".webp", ".avif", ".ico", ".svg", ".psd",
        ".ai", ".eps", ".raw", ".dng", ".cr2", ".cr3", ".nef", ".nrw", ".arw",
        ".srf", ".sr2", ".orf", ".rw2", ".raf", ".pef", ".x3f", ".3fr",
        ".erf", ".kdc", ".mos", ".exr", ".hdr",
    },
    "VIDEOS": {
        ".mp4", ".m4v", ".mov", ".avi", ".mkv", ".wmv", ".flv", ".webm",
        ".mpg", ".mpeg", ".mpe", ".m2v", ".mts", ".m2ts", ".ts", ".3gp",
        ".3g2", ".mxf", ".vob", ".ogv", ".rm", ".rmvb", ".asf", ".r3d",
        ".braw", ".insv", ".divx",
    },
    "DOCUMENTS": {
        ".pdf", ".doc", ".docx", ".dot", ".dotx", ".xls", ".xlsx", ".xlsm",
        ".ppt", ".pptx", ".pot", ".potx", ".txt", ".rtf", ".odt", ".ods",
        ".odp", ".pages", ".numbers", ".key", ".epub", ".mobi", ".djvu",
        ".tex", ".log",
    },
    "AUDIO": {
        ".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".oga", ".opus",
        ".wma", ".aiff", ".aif", ".aifc", ".alac", ".ape", ".mid", ".midi",
        ".amr", ".caf",
    },
}
BUCKET_ORDER = list(BUCKETS)
OTHER_BUCKET = "OTHER_REVIEW"
DUPLICATES_BUCKET = "_DUPLICATES"
ALL_BUCKETS = BUCKET_ORDER + [OTHER_BUCKET]

_EXT_TO_BUCKET = {ext: b for b, exts in BUCKETS.items() for ext in exts}

# --------------------------------------------------------------------------
# Exclusions. Carried forward from the census work.
# --------------------------------------------------------------------------
EXCLUDED_DIR_NAMES = frozenset({
    "@eaDir", "#recycle", "@tmp", "@sharebin", "@S2S", "@sharesnap",
    ".Snapshot", ".snapshot", ".git", "node_modules", ".Trashes",
    ".TemporaryItems", ".DocumentRevisions-V100", ".Spotlight-V100",
    ".fseventsd", "@autoupdate", "@database", "@synologydrive",
})
EXCLUDED_FILE_NAMES = frozenset({
    ".DS_Store", "Thumbs.db", "desktop.ini", ".apdisk", ".VolumeIcon.icns",
    ".localized",
})
APPLEDOUBLE_PREFIX = "._"

HASH_CHUNK = 4 * 1024 * 1024
STATUS_EVERY_SECONDS = 2.0


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def bucket_for(ext: str) -> str:
    return _EXT_TO_BUCKET.get(ext.lower(), OTHER_BUCKET)


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(HASH_CHUNK)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def human(n: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if abs(n) < 1024 or unit == "PiB":
            return f"{n:,.1f} {unit}" if unit != "B" else f"{int(n):,} B"
        n /= 1024.0
    return f"{n:,.1f} PiB"


# --------------------------------------------------------------------------
# State: journal, control, status
# --------------------------------------------------------------------------
class State:
    """Owns the state directory. The ONLY place this engine writes, besides
    the destination root during execute."""

    def __init__(self, state_dir: str) -> None:
        self.dir = os.path.abspath(state_dir)
        os.makedirs(self.dir, exist_ok=True)
        self.inventory_path = os.path.join(self.dir, "inventory.json")
        self.plan_path = os.path.join(self.dir, "plan.json")
        self.journal_path = os.path.join(self.dir, "journal.jsonl")
        self.status_path = os.path.join(self.dir, "status.json")
        self.control_path = os.path.join(self.dir, "control.json")
        self._journal = None

    # -- journal ---------------------------------------------------------
    def open_journal(self):
        self._journal = open(self.journal_path, "a", encoding="utf-8")

    def record(self, event: dict) -> None:
        """Append one event and force it to disk before the caller proceeds."""
        event["ts"] = utc_now()
        self._journal.write(json.dumps(event, ensure_ascii=False) + "\n")
        self._journal.flush()
        os.fsync(self._journal.fileno())

    def close_journal(self):
        if self._journal:
            self._journal.close()
            self._journal = None

    def completed_sources(self) -> dict:
        """Replay the journal. Returns {source_path: event} for finished work."""
        done = {}
        if not os.path.exists(self.journal_path):
            return done
        with open(self.journal_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("event") in ("placed", "source_removed", "skipped"):
                    done[ev["source"]] = ev
        return done

    # -- control ---------------------------------------------------------
    def read_control(self) -> dict:
        try:
            with open(self.control_path, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, json.JSONDecodeError):
            return {}

    def write_control(self, control: dict) -> None:
        self._atomic(self.control_path, json.dumps(control, indent=2))

    # -- status ----------------------------------------------------------
    def write_status(self, status: dict) -> None:
        self._atomic(self.status_path, json.dumps(status, indent=2))

    def _atomic(self, path: str, text: str) -> None:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)

    def load(self, path: str):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def save(self, path: str, obj) -> None:
        self._atomic(path, json.dumps(obj, indent=2, ensure_ascii=False))


# --------------------------------------------------------------------------
# Path guards
# --------------------------------------------------------------------------
def _inside(child: str, parent: str) -> bool:
    c, p = os.path.realpath(child), os.path.realpath(parent)
    return c == p or c.startswith(p + os.sep)


def assert_layout(sources, dest, state_dir) -> None:
    """Refuse any layout where the engine could eat its own output."""
    for s in sources:
        if not os.path.isdir(s):
            sys.exit(f"REFUSING: source root is not a directory: {s}")
        if _inside(dest, s):
            sys.exit(
                "REFUSING: destination is inside a source root.\n"
                f"  dest:   {os.path.realpath(dest)}\n  source: {os.path.realpath(s)}\n"
                "The destination must never be scanned as a source."
            )
        if _inside(state_dir, s):
            sys.exit(f"REFUSING: state directory is inside source root {s}")
    if _inside(state_dir, dest):
        sys.exit("REFUSING: state directory is inside the destination root.")
    for i, a in enumerate(sources):
        for b in sources[i + 1:]:
            if _inside(a, b) or _inside(b, a):
                sys.exit(f"REFUSING: source roots overlap: {a} and {b}")


# --------------------------------------------------------------------------
# DISCOVER
# --------------------------------------------------------------------------
def discover(args, st: State) -> dict:
    sources = [os.path.abspath(s) for s in args.source]
    assert_layout(sources, os.path.abspath(args.dest), st.dir)

    files, hazards = [], defaultdict(list)
    counts = defaultdict(int)
    t0 = time.time()
    last_status = 0.0
    hashed_bytes = 0

    for root in sources:
        stack = [root]
        while stack:
            current = stack.pop()
            try:
                with os.scandir(current) as it:
                    entries = list(it)
            except PermissionError as exc:
                hazards["permission_denied"].append({"path": current, "error": str(exc)})
                continue
            except OSError as exc:
                hazards["unreadable"].append({"path": current, "error": str(exc)})
                continue

            for e in sorted(entries, key=lambda x: x.name):
                name = e.name
                try:
                    est = e.stat(follow_symlinks=False)
                except OSError as exc:
                    hazards["unreadable"].append({"path": e.path, "error": str(exc)})
                    continue
                mode = est.st_mode

                if stat.S_ISLNK(mode):
                    hazards["symlink"].append({"path": e.path})
                    continue
                if stat.S_ISDIR(mode):
                    if name in EXCLUDED_DIR_NAMES:
                        counts["excluded_dirs"] += 1
                        continue
                    if _inside(e.path, os.path.abspath(args.dest)) or _inside(e.path, st.dir):
                        continue
                    stack.append(e.path)
                    continue
                if not stat.S_ISREG(mode):
                    hazards["special_file"].append({"path": e.path})
                    continue
                if name in EXCLUDED_FILE_NAMES or name.startswith(APPLEDOUBLE_PREFIX):
                    counts["excluded_files"] += 1
                    continue

                ext = os.path.splitext(name)[1].lower()
                bucket = bucket_for(ext)
                if args.only and bucket not in args.only:
                    continue

                try:
                    digest = sha256_of(e.path)
                except OSError as exc:
                    hazards["hash_failed"].append({"path": e.path, "error": str(exc)})
                    continue

                hashed_bytes += est.st_size
                files.append({
                    "source": e.path,
                    "root": root,
                    "rel": os.path.relpath(e.path, root),
                    "name": name,
                    "ext": ext,
                    "bucket": bucket,
                    "size": est.st_size,
                    "mtime": est.st_mtime,
                    "sha256": digest,
                })
                counts[bucket] += 1

                now = time.time()
                if now - last_status >= STATUS_EVERY_SECONDS:
                    last_status = now
                    st.write_status({
                        "phase": "discover", "running": True,
                        "files_seen": len(files),
                        "bytes_hashed": hashed_bytes,
                        "elapsed_s": round(now - t0, 1),
                        "buckets": dict(counts),
                        "updated": utc_now(),
                    })
                if not args.quiet and len(files) % 500 == 0 and files:
                    print(f"[discover] {len(files):,} files, {human(hashed_bytes)} hashed",
                          file=sys.stderr, flush=True)

    inventory = {
        "engine_version": ENGINE_VERSION,
        "phase": "discover",
        "generated": utc_now(),
        "sources": sources,
        "dest": os.path.abspath(args.dest),
        "elapsed_s": round(time.time() - t0, 1),
        "totals": {
            "files": len(files),
            "bytes": sum(f["size"] for f in files),
            "excluded_dirs": counts.get("excluded_dirs", 0),
            "excluded_files": counts.get("excluded_files", 0),
        },
        "buckets": {b: counts.get(b, 0) for b in ALL_BUCKETS},
        "hazards": {k: {"count": len(v), "samples": v[:100]} for k, v in hazards.items()},
        "files": files,
    }
    st.save(st.inventory_path, inventory)
    st.write_status({
        "phase": "discover", "running": False, "complete": True,
        "files_seen": len(files), "bytes_hashed": hashed_bytes,
        "buckets": {b: counts.get(b, 0) for b in ALL_BUCKETS},
        "updated": utc_now(),
    })
    return inventory


# --------------------------------------------------------------------------
# PLAN
# --------------------------------------------------------------------------
def elect_original(group: list) -> list:
    """Deterministic: oldest mtime, then shortest path, then lexicographic.

    Returns the group ordered with the elected ORIGINAL first.
    """
    return sorted(group, key=lambda f: (f["mtime"], len(f["source"]), f["source"]))


def plan(args, st: State) -> dict:
    inv = st.load(st.inventory_path)
    dest = inv["dest"]

    by_hash = defaultdict(list)
    for f in inv["files"]:
        by_hash[(f["size"], f["sha256"])].append(f)

    actions, used_names = [], defaultdict(set)
    dup_groups = 0
    dup_files = 0
    dup_bytes = 0

    for _, group in sorted(by_hash.items(), key=lambda kv: kv[0][1]):
        ordered = elect_original(group)
        original, duplicates = ordered[0], ordered[1:]
        if duplicates:
            dup_groups += 1

        target_dir = os.path.join(dest, original["bucket"])
        if original["bucket"] == OTHER_BUCKET:
            sub = original["ext"].lstrip(".").upper() or "NO_EXTENSION"
            target_dir = os.path.join(target_dir, sub)
        final = unique_name(target_dir, original["name"], used_names)
        actions.append({
            "role": "original", "source": original["source"],
            "bucket": original["bucket"], "dest": final,
            "size": original["size"], "sha256": original["sha256"],
            "duplicate_of": None,
        })

        for d in duplicates:
            dup_files += 1
            dup_bytes += d["size"]
            # Preserve the duplicate's own relative path so identically named
            # copies from different folders cannot collide in the archive.
            rel_dir = os.path.dirname(d["rel"])
            dup_dir = os.path.join(dest, DUPLICATES_BUCKET, d["bucket"],
                                   os.path.basename(d["root"]), rel_dir)
            dfinal = unique_name(dup_dir, d["name"], used_names)
            actions.append({
                "role": "duplicate", "source": d["source"],
                "bucket": d["bucket"], "dest": dfinal,
                "size": d["size"], "sha256": d["sha256"],
                "duplicate_of": original["source"],
            })

    per_bucket = defaultdict(lambda: {"originals": 0, "duplicates": 0, "bytes": 0})
    for a in actions:
        per_bucket[a["bucket"]]["originals" if a["role"] == "original" else "duplicates"] += 1
        per_bucket[a["bucket"]]["bytes"] += a["size"]

    out = {
        "engine_version": ENGINE_VERSION,
        "phase": "plan",
        "generated": utc_now(),
        "dest": dest,
        "totals": {
            "actions": len(actions),
            "originals": sum(1 for a in actions if a["role"] == "original"),
            "duplicates": dup_files,
            "duplicate_groups": dup_groups,
            "reclaimable_bytes": dup_bytes,
            "bytes": sum(a["size"] for a in actions),
        },
        "per_bucket": {k: dict(v) for k, v in sorted(per_bucket.items())},
        "actions": actions,
    }
    st.save(st.plan_path, out)
    return out


def unique_name(target_dir: str, name: str, used: dict) -> str:
    """Collision-free destination path, stable across runs."""
    stem, ext = os.path.splitext(name)
    stem = unicodedata.normalize("NFC", stem)
    candidate = os.path.join(target_dir, stem + ext)
    n = 1
    while candidate.lower() in used[target_dir.lower()]:
        candidate = os.path.join(target_dir, f"{stem}__{n}{ext}")
        n += 1
    used[target_dir.lower()].add(candidate.lower())
    return candidate


# --------------------------------------------------------------------------
# EXECUTE
# --------------------------------------------------------------------------
def execute(args, st: State) -> dict:
    planned = st.load(st.plan_path)
    actions = planned["actions"]
    if args.only:
        actions = [a for a in actions if a["bucket"] in args.only]

    live = bool(args.execute and args.i_understand)
    if live:
        # A typo in --dest must never silently conjure a new folder tree and
        # move real files into it. The destination root is created by the
        # operator, deliberately and once; the engine only fills it.
        dest_root = planned["dest"]
        if not os.path.isdir(dest_root):
            sys.exit(
                "REFUSING: destination root does not exist.\n"
                f"  {dest_root}\n"
                "Create it yourself first, then re-run. The engine fills a "
                "destination root; it never creates one."
            )
    done = st.completed_sources()
    st.open_journal()
    st.record({"event": "run_start", "engine": ENGINE_VERSION,
               "schema": JOURNAL_SCHEMA, "live": live,
               "actions": len(actions), "only": sorted(args.only) if args.only else None})

    counters = defaultdict(int)
    moved_bytes = 0
    t0 = time.time()
    last_status = 0.0
    stopped = False

    for idx, a in enumerate(actions):
        control = st.read_control()
        cmd = control.get("command", "run")
        while cmd == "pause":
            st.write_status(_status(planned, counters, moved_bytes, t0, "paused", idx, len(actions)))
            time.sleep(1.0)
            cmd = st.read_control().get("command", "run")
        if cmd == "stop":
            st.record({"event": "run_stopped", "at_index": idx})
            stopped = True
            break
        disabled = control.get("disabled_buckets") or []
        if a["bucket"] in disabled:
            counters["skipped_disabled"] += 1
            continue

        if a["source"] in done:
            counters["already_done"] += 1
            continue

        src, dst = a["source"], a["dest"]
        try:
            if not os.path.exists(src):
                st.record({"event": "skipped", "source": src, "reason": "source missing"})
                counters["missing"] += 1
                continue

            if not live:
                counters["planned"] += 1
                moved_bytes += a["size"]
            else:
                _place_one(st, a)
                counters["placed"] += 1
                counters[f"placed_{a['role']}"] += 1
                moved_bytes += a["size"]
        except Exception as exc:  # noqa: BLE001 - must never abort the whole run
            st.record({"event": "error", "source": src, "dest": dst,
                       "error": f"{type(exc).__name__}: {exc}"})
            counters["errors"] += 1

        now = time.time()
        if now - last_status >= STATUS_EVERY_SECONDS:
            last_status = now
            st.write_status(_status(planned, counters, moved_bytes, t0,
                                    "running" if live else "dry_run", idx + 1, len(actions)))
        if not args.quiet and (idx + 1) % 200 == 0:
            print(f"[execute] {idx + 1:,}/{len(actions):,}  {human(moved_bytes)}",
                  file=sys.stderr, flush=True)

    st.record({"event": "run_end", "counters": dict(counters), "stopped": stopped})
    st.close_journal()
    final = _status(planned, counters, moved_bytes, t0,
                    "stopped" if stopped else "complete", len(actions), len(actions))
    final["live"] = live
    st.write_status(final)
    return final


def _place_one(st: State, a: dict) -> None:
    """copy -> fsync -> re-hash destination -> rename -> delete source.

    The source is removed only after its bytes are proven present and correct
    at the destination. Any mismatch leaves the source untouched.
    """
    src, dst = a["source"], a["dest"]
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".part"

    st.record({"event": "copy_begin", "source": src, "dest": dst,
               "sha256": a["sha256"], "size": a["size"], "role": a["role"]})

    with open(src, "rb") as fsrc, open(tmp, "wb") as fdst:
        shutil.copyfileobj(fsrc, fdst, HASH_CHUNK)
        fdst.flush()
        os.fsync(fdst.fileno())

    actual = sha256_of(tmp)
    if actual != a["sha256"]:
        os.remove(tmp)
        st.record({"event": "verify_failed", "source": src, "dest": dst,
                   "expected": a["sha256"], "actual": actual})
        raise RuntimeError(f"hash mismatch after copy: {src}")

    try:
        shutil.copystat(src, tmp)
    except OSError:
        pass
    os.replace(tmp, dst)
    st.record({"event": "placed", "source": src, "dest": dst,
               "sha256": actual, "size": a["size"], "role": a["role"]})

    os.remove(src)
    st.record({"event": "source_removed", "source": src, "dest": dst})


def _status(planned, counters, moved_bytes, t0, phase, idx, total) -> dict:
    elapsed = max(time.time() - t0, 0.001)
    return {
        "phase": "execute",
        "state": phase,
        "running": phase in ("running", "dry_run", "paused"),
        "index": idx,
        "total": total,
        "percent": round(100.0 * idx / total, 2) if total else 100.0,
        "bytes_done": moved_bytes,
        "bytes_total": planned["totals"]["bytes"],
        "rate_bytes_s": round(moved_bytes / elapsed, 1),
        "elapsed_s": round(elapsed, 1),
        "counters": dict(counters),
        "per_bucket": planned["per_bucket"],
        "updated": utc_now(),
    }


# --------------------------------------------------------------------------
# VERIFY
# --------------------------------------------------------------------------
def verify(args, st: State) -> dict:
    checked = ok = bad = missing = 0
    problems = []
    with open(st.journal_path, encoding="utf-8") as fh:
        for line in fh:
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("event") != "placed":
                continue
            checked += 1
            if args.sample and checked % args.sample != 0:
                continue
            dst = ev["dest"]
            if not os.path.exists(dst):
                missing += 1
                problems.append({"dest": dst, "problem": "missing"})
                continue
            if sha256_of(dst) == ev["sha256"]:
                ok += 1
            else:
                bad += 1
                problems.append({"dest": dst, "problem": "hash mismatch"})
    return {"placed_in_journal": checked, "verified_ok": ok,
            "mismatched": bad, "missing": missing, "problems": problems[:50]}


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def parse_args(argv=None):
    p = argparse.ArgumentParser(
        prog="nas_consolidate.py",
        description="Consolidate files into format buckets. Dry run unless "
                    "--execute AND --i-understand are both given.")
    p.add_argument("phase", choices=["discover", "plan", "execute", "verify", "status"])
    p.add_argument("--source", action="append", default=[], metavar="PATH",
                   help="Source root to consolidate. Repeatable. (discover)")
    p.add_argument("--dest", metavar="PATH", help="Destination root folder.")
    p.add_argument("--state-dir", required=True, metavar="DIR",
                   help="Where inventory/plan/journal/status live. Must be "
                        "outside every source and the destination.")
    p.add_argument("--only", action="append", default=[], metavar="BUCKET",
                   help="Restrict to these buckets. Repeatable.")
    p.add_argument("--execute", action="store_true",
                   help="Perform real copies and deletions. Requires --i-understand.")
    p.add_argument("--i-understand", action="store_true",
                   help="Confirms sources are deleted after verified copy.")
    p.add_argument("--sample", type=int, default=0, metavar="N",
                   help="verify: check every Nth placed file (0 = all).")
    p.add_argument("--quiet", action="store_true")
    p.add_argument("--version", action="version", version=f"nas_consolidate {ENGINE_VERSION}")
    args = p.parse_args(argv)
    args.only = set(args.only) if args.only else set()
    for b in args.only:
        if b not in ALL_BUCKETS and b != DUPLICATES_BUCKET:
            p.error(f"unknown bucket {b!r}. Known: {', '.join(ALL_BUCKETS)}")
    if args.phase == "discover" and (not args.source or not args.dest):
        p.error("discover requires --source (repeatable) and --dest")
    if args.phase == "execute" and args.execute and not args.i_understand:
        p.error("--execute requires --i-understand; refusing to delete sources otherwise")
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    st = State(args.state_dir)

    if args.phase == "discover":
        inv = discover(args, st)
        t = inv["totals"]
        print(f"\ndiscovered {t['files']:,} files, {human(t['bytes'])}")
        for b in ALL_BUCKETS:
            if inv["buckets"].get(b):
                print(f"  {b:<14} {inv['buckets'][b]:,}")
        print(f"\ninventory -> {st.inventory_path}")

    elif args.phase == "plan":
        pl = plan(args, st)
        t = pl["totals"]
        print(f"\n{t['actions']:,} actions: {t['originals']:,} originals, "
              f"{t['duplicates']:,} duplicates in {t['duplicate_groups']:,} groups")
        print(f"reclaimable from duplicates: {human(t['reclaimable_bytes'])}")
        for b, v in pl["per_bucket"].items():
            print(f"  {b:<14} {v['originals']:,} orig  {v['duplicates']:,} dup  {human(v['bytes'])}")
        print(f"\nplan -> {st.plan_path}")

    elif args.phase == "execute":
        live = bool(args.execute and args.i_understand)
        if not live:
            print("DRY RUN — nothing will be copied or deleted.\n"
                  "Pass --execute --i-understand to run for real.\n", file=sys.stderr)
        res = execute(args, st)
        print(f"\n{res['state']}: {res['index']:,}/{res['total']:,}  {human(res['bytes_done'])}")
        print(f"counters: {json.dumps(res['counters'])}")

    elif args.phase == "verify":
        res = verify(args, st)
        print(json.dumps(res, indent=2))
        if res["mismatched"] or res["missing"]:
            return 1

    elif args.phase == "status":
        try:
            print(json.dumps(st.load(st.status_path), indent=2))
        except OSError:
            print("{}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
