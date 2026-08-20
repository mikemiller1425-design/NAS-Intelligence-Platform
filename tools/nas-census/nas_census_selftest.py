#!/usr/bin/env python3
"""Self-test for NAS_READONLY_CENSUS.py against a synthetic fixture.

Deliberately kept OUT of NAS_READONLY_CENSUS.py. The census module must
contain no fixture creation, no cleanup, and no deletion of any kind, so that
its read-only property can be proven by inspection. All fixture construction
and teardown lives here, and only ever under a temporary directory.

    python3 nas_census_selftest.py            # build fixture, run census, assert
    python3 nas_census_selftest.py --keep      # leave the fixture on disk

Exit code 0 means every assertion passed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
CENSUS = os.path.join(HERE, "NAS_READONLY_CENSUS.py")

# --------------------------------------------------------------------------
# Declarative fixture. Expectations are derived from these lists rather than
# hardcoded, so the test cannot drift from the fixture it builds.
# --------------------------------------------------------------------------
NFD_NAME = "café_menu.md"          # NFD: 'e' + combining acute
BIG_FILE_BYTES = 5000                     # exceeds the test --large-file-bytes

# (relative path, size in bytes) — ordinary user material that MUST be counted.
USER_FILES = [
    ("photos/beach.jpg", 120),
    ("photos/sunset.jpeg", 130),
    ("photos/raw/shot.dng", 400),
    ("photos/Photo.JPG", 111),            # case-collides with photo.jpg below
    ("photos/photo.jpg", 112),
    ("video/clip.mp4", 900),
    ("video/drone/flight.mov", BIG_FILE_BYTES),
    ("notes/readme.md", 60),
    (f"notes/{NFD_NAME}", 55),
    ("data/table.csv", 70),
    ("data/rows.tsv", 45),
    ("data/config.json", 80),
    ("data/events.jsonl", 85),
    ("code/tool.py", 200),
    ("code/nested/deep/helper.py", 210),
    ("code/notebook.ipynb", 220),
    ("misc/LICENSE", 30),                 # no extension
    ("misc/Makefile", 31),                # no extension
    ("misc/empty.txt", 0),                # zero-byte
    ("misc/archive.zip", 300),            # 'other' category
]

# Material that MUST NOT contaminate user counts.
EXCLUDED_FILES = [
    ("photos/@eaDir/beach.jpg/SYNOPHOTO_THUMB_M.jpg", 5000),
    ("photos/@eaDir/sunset.jpeg/SYNOPHOTO_THUMB_XL.jpg", 6000),
    ("#recycle/deleted_movie.mov", 7000),
    ("#recycle/nested/old.jpg", 800),
    ("@tmp/scratch.dat", 400),
    ("@sharebin/binned.png", 500),
    ("photos/.DS_Store", 60),
    ("notes/Thumbs.db", 70),
    ("photos/._beach.jpg", 40),           # AppleDouble sidecar
]

# Created separately in build_fixture but still ordinary user material.
EXTRA_USER_FILES = [("misc/trailing_space ", 12)]

# Inside a chmod 000 directory. Counted only when the process can read it,
# which is the case for euid 0 — so expectations are computed conditionally.
LOCKED_FILE = ("locked_dir/unreadable.jpg", 123)

# Lives outside the censused root; reachable only through a symlink.
OUTSIDE_FILES = [("secret_area/should_not_be_counted.jpg", 999)]


def load_live_patterns():
    """Read the forbidden live-path patterns from the governing policy document.

    Returns None when the policy is not reachable (e.g. the script was copied
    out of the repository on its own).
    """
    policy = os.path.normpath(
        os.path.join(HERE, "..", "..", "docs", "05-governance", "path-policy.md"))
    if not os.path.exists(policy):
        return None
    with open(policy, encoding="utf-8") as fh:
        text = fh.read()
    marker = "### Live path patterns"
    if marker not in text:
        return None
    rest = text[text.index(marker) + len(marker):]
    end = rest.find("\n### ")
    section = rest if end == -1 else rest[:end]
    found = re.findall(r"^\| `(.+?)` \|", section, re.M)
    return found or None


def _write(path: str, size: int) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"x" * size)


def build_fixture(base: str) -> tuple[str, str]:
    """Create the synthetic tree. Returns (root, outside)."""
    root = os.path.join(base, "fixture_share")
    outside = os.path.join(base, "outside")
    for rel, size in USER_FILES + EXCLUDED_FILES:
        _write(os.path.join(root, rel), size)
    for rel, size in OUTSIDE_FILES:
        _write(os.path.join(outside, rel), size)

    # Symlinks — the census must record these and never traverse them.
    os.symlink(os.path.join(outside, "secret_area"), os.path.join(root, "link_external"))
    os.symlink(os.path.join(root, "photos"), os.path.join(root, "link_internal"))
    os.symlink(os.path.join(root, "does_not_exist"), os.path.join(root, "link_broken"))

    # Trailing-space name — a real hazard for a later copy.
    for rel, size in EXTRA_USER_FILES:
        _write(os.path.join(root, rel), size)

    # Permission-denied simulation.
    rel, size = LOCKED_FILE
    _write(os.path.join(root, rel), size)
    os.chmod(os.path.join(root, os.path.dirname(rel)), 0o000)
    return root, outside


def snapshot(root: str) -> dict:
    """Content hash + metadata for every fixture entry, to prove non-mutation."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        # Restore readability is NOT done here; unreadable dirs simply report.
        for name in sorted(dirnames + filenames):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root)
            try:
                st = os.lstat(full)
            except OSError as exc:
                out[rel] = f"lstat-error:{type(exc).__name__}"
                continue
            digest = ""
            if stat.S_ISREG(st.st_mode):
                try:
                    with open(full, "rb") as fh:
                        digest = hashlib.sha256(fh.read()).hexdigest()
                except OSError as exc:
                    digest = f"read-error:{type(exc).__name__}"
            out[rel] = f"{stat.S_IFMT(st.st_mode)}:{st.st_size}:{st.st_mtime_ns}:{digest}"
    return out


# --------------------------------------------------------------------------
# Assertions
# --------------------------------------------------------------------------
class Results:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        self.rows.append((("PASS" if ok else "FAIL"), name, detail))

    def skip(self, name: str, detail: str) -> None:
        self.rows.append(("SKIP", name, detail))

    @property
    def failed(self) -> int:
        return sum(1 for s, _, _ in self.rows if s == "FAIL")

    def render(self) -> str:
        width = max(len(n) for _, n, _ in self.rows)
        lines = ["=" * (width + 34)]
        for status, name, detail in self.rows:
            lines.append(f"[{status}] {name.ljust(width)}  {detail}")
        lines.append("=" * (width + 34))
        p = sum(1 for s, _, _ in self.rows if s == "PASS")
        k = sum(1 for s, _, _ in self.rows if s == "SKIP")
        lines.append(f"RESULT: {p} passed, {self.failed} failed, {k} skipped")
        lines.append("=" * (width + 34))
        return "\n".join(lines)


def expected_user_counts(include_locked: bool) -> dict:
    """Derive expectations from the fixture lists, never hardcoded.

    include_locked: euid 0 can read a chmod 000 directory, so the locked file
    is counted. A normal user cannot, and it is reported as permission_denied.
    """
    files = USER_FILES + EXTRA_USER_FILES + ([LOCKED_FILE] if include_locked else [])
    cats = {"image": 0, "video": 0, "markdown": 0, "csv": 0, "json": 0, "python": 0, "other": 0}
    ext_of = lambda p: os.path.splitext(p)[1].lower()
    mapping = {
        ".jpg": "image", ".jpeg": "image", ".dng": "image", ".png": "image",
        ".mp4": "video", ".mov": "video",
        ".md": "markdown", ".csv": "csv", ".tsv": "csv",
        ".json": "json", ".jsonl": "json",
        ".py": "python", ".ipynb": "python",
    }
    no_ext = 0
    total_bytes = 0
    for rel, size in files:
        e = ext_of(rel)
        total_bytes += size
        if not e:
            no_ext += 1
        cats[mapping.get(e, "other")] += 1
    return {"count": len(files), "bytes": total_bytes, "no_ext": no_ext, "categories": cats}


def run_census(root: str, outdir: str, extra=()) -> dict:
    cmd = [sys.executable, CENSUS, "--root", root, "--output-dir", outdir,
           "--large-file-bytes", str(BIG_FILE_BYTES), "--top-extensions", "0",
           "--measure-excluded", "--quiet", *extra]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"census failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
    with open(os.path.join(outdir, "nas_census.json"), encoding="utf-8") as fh:
        return json.load(fh)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="leave the fixture on disk")
    args = ap.parse_args()

    base = tempfile.mkdtemp(prefix="nas_census_selftest_")
    r = Results()
    try:
        root, outside = build_fixture(base)
        before = snapshot(root)

        outdir = os.path.join(base, "census_out")
        doc = run_census(root, outdir)
        rd = doc["roots"][0]
        totals, cats, hz = rd["totals"], rd["categories"], rd["hazards"]
        exc = rd["excluded_system_material"]
        running_as_root = (os.geteuid() == 0) if hasattr(os, "geteuid") else False
        exp = expected_user_counts(include_locked=running_as_root)

        # 1 — user file count is exact
        r.check("user file count is exact",
                totals["file_count"] == exp["count"],
                f"got {totals['file_count']}, expected {exp['count']}")

        # 2 — user byte total is exact
        r.check("user apparent bytes exact",
                totals["apparent_bytes"] == exp["bytes"],
                f"got {totals['apparent_bytes']}, expected {exp['bytes']}")

        # 3 — every category matches
        bad = [f"{c}: got {cats[c]['count']} want {exp['categories'][c]}"
               for c in exp["categories"] if cats[c]["count"] != exp["categories"][c]]
        r.check("category rollups exact", not bad, "; ".join(bad) or "image/video/md/csv/json/python/other")

        # 4 — extensionless files counted
        r.check("extensionless files counted",
                totals["no_extension_count"] == exp["no_ext"],
                f"got {totals['no_extension_count']}, expected {exp['no_ext']}")

        # 5 — THE CRITICAL ONE: excluded material never contaminates user counts
        excluded_bytes_total = sum(sz for _, sz in EXCLUDED_FILES)
        r.check("excluded system material counted separately",
                exc["file_count"] == len(EXCLUDED_FILES)
                and exc["apparent_bytes"] == excluded_bytes_total,
                f"{exc['file_count']} files / {exc['apparent_bytes']} B "
                f"(expected {len(EXCLUDED_FILES)} / {excluded_bytes_total})")

        # 6 — no @eaDir thumbnail leaked into the image category
        thumb_bytes = sum(sz for p, sz in EXCLUDED_FILES if "@eaDir" in p)
        r.check("@eaDir thumbnails absent from image totals",
                cats["image"]["bytes"] < thumb_bytes,
                f"image bytes {cats['image']['bytes']} < @eaDir bytes {thumb_bytes}")

        # 7 — every excluded dir name was seen and skipped
        seen = set(exc["directory_names_encountered"])
        r.check("all excluded dir names encountered",
                {"@eaDir", "#recycle", "@tmp", "@sharebin"} <= seen,
                f"seen={sorted(seen)}")

        # 8 — symlinks recorded
        r.check("external symlink recorded", hz.get("symlink_external", {}).get("count", 0) >= 1)
        r.check("internal symlink recorded", hz.get("symlink_internal", {}).get("count", 0) >= 1)
        r.check("broken symlink recorded", hz.get("symlink_broken", {}).get("count", 0) >= 1)

        # 9 — symlink NOT followed, proven two ways.
        # link_external -> outside/secret_area: if traversed, its file appears.
        # link_internal -> photos/: if traversed, photos/ is counted twice.
        outside_bytes = sum(sz for _, sz in OUTSIDE_FILES)
        photo_files = sum(1 for p, _ in USER_FILES if p.startswith("photos/"))
        r.check("external symlink not traversed",
                totals["apparent_bytes"] == exp["bytes"],
                f"outside file of {outside_bytes} B absent from totals")
        r.check("internal symlink not traversed (no double count)",
                cats["image"]["count"] == exp["categories"]["image"],
                f"images={cats['image']['count']}, not {photo_files * 2} — photos/ counted once")

        # 10 — nested directories traversed
        r.check("nested directories traversed", totals["max_depth"] >= 3,
                f"max_depth={totals['max_depth']}")

        # 11 — permission denial recorded
        denied = hz.get("permission_denied", {}).get("count", 0)
        if running_as_root:
            r.skip("permission denial recorded",
                   "running as root/euid 0 — chmod 000 does not deny; untestable here")
        else:
            r.check("permission denial recorded", denied >= 1, f"count={denied}")

        # 12 — filename hazards
        r.check("non-NFC filename detected", hz.get("non_nfc_name", {}).get("count", 0) >= 1,
                f"fixture contains {unicodedata.normalize('NFD', NFD_NAME)!r}")
        r.check("case collision detected", hz.get("case_collision", {}).get("count", 0) >= 1)
        r.check("risky characters detected", hz.get("risky_characters", {}).get("count", 0) >= 1,
                "trailing-space name")
        r.check("large file flagged", hz.get("large_file", {}).get("count", 0) >= 1)
        r.check("zero-byte file flagged", hz.get("zero_byte_file", {}).get("count", 0) >= 1)
        r.check("AppleDouble sidecar flagged",
                hz.get("appledouble_sidecar", {}).get("count", 0) >= 1)

        # 13 — declared read-only posture in the output
        t = doc["tool"]
        r.check("output declares read-only posture",
                t["content_read"] is False and t["hashing_performed"] is False
                and t["symlinks_followed"] is False and t["duplicate_analysis_performed"] is False)

        # 14 — tool does not classify roots
        r.check("tool assigns no LEGACY/KEEP_ACTIVE classification",
                doc["classification"]["assigned"] is None)

        # 15 — hostname not recorded (Class A)
        r.check("hostname not recorded", doc["run"]["hostname_recorded"] is False)

        # 16 — NEGATIVE TEST: refuses to write inside a scanned root
        inside = os.path.join(root, "census_out")
        proc = subprocess.run(
            [sys.executable, CENSUS, "--root", root, "--output-dir", inside, "--quiet"],
            capture_output=True, text=True)
        r.check("refuses --output-dir inside a scanned root",
                proc.returncode != 0 and "REFUSING TO RUN" in (proc.stdout + proc.stderr),
                f"exit={proc.returncode}")
        r.check("refused run created nothing inside root", not os.path.exists(inside))

        # 17 — static proof: no mutation verbs in the census module
        src = open(CENSUS, encoding="utf-8").read()
        banned = ["shutil.copy", "shutil.move", "shutil.rmtree", "os.remove", "os.unlink",
                  "os.rmdir", "os.rename", "os.replace", "os.chmod", "os.chown",
                  "os.truncate", "os.link", "os.symlink", "os.mknod", "subprocess"]
        hits = [b for b in banned if b in src]
        r.check("census module contains no mutation calls", not hits, f"hits={hits}")

        # 18 — only one write site, and it targets the output dir
        r.check("census module has exactly one open-for-write",
                src.count('open(') == 1 and 'open(path, "w"' in src,
                f"open() occurrences={src.count('open(')}")

        # 19 — no literal live path (Class B compliance).
        # The forbidden patterns are read from the policy document at runtime
        # rather than embedded here. That is the same structural technique
        # scripts/check_path_policy.py uses, and it is what lets this test
        # enforce the rule without itself violating it — tools/ is Class B and
        # admits no exemption.
        patterns = load_live_patterns()
        if patterns is None:
            r.skip("census module embeds no literal live path",
                   "policy document not reachable from this checkout")
        else:
            literals = [pat for pat in patterns if pat in src]
            r.check("census module embeds no literal live path", not literals,
                    f"{len(patterns)} patterns read from path-policy.md; hits={literals}")

        # 20 — output conforms to the published schema (optional dependency)
        schema_path = os.path.join(HERE, "NAS_CENSUS_OUTPUT_SCHEMA.json")
        try:
            import jsonschema  # not stdlib; the census itself never needs it
        except ImportError:
            r.skip("output conforms to NAS_CENSUS_OUTPUT_SCHEMA.json",
                   "jsonschema not installed (optional)")
        else:
            with open(schema_path, encoding="utf-8") as fh:
                schema = json.load(fh)
            jsonschema.Draft202012Validator.check_schema(schema)
            errs = list(jsonschema.Draft202012Validator(schema).iter_errors(doc))
            r.check("output conforms to NAS_CENSUS_OUTPUT_SCHEMA.json", not errs,
                    "; ".join(f"{list(e.path)}: {e.message}" for e in errs[:3]) or "0 errors")

        # 21 — THE OTHER CRITICAL ONE: fixture is byte-for-byte unmodified
        after = snapshot(root)
        changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
        r.check("no fixture file modified by the census", not changed,
                f"{len(before)} entries hashed before/after; changed={changed[:5]}")

        print(r.render())
        if running_as_root:
            print("\nNOTE: the permission-denied assertion was SKIPPED because this "
                  "process is euid 0. Re-run as a normal user to exercise it — which "
                  "is how it will run on the Mac mini.")
        return 1 if r.failed else 0
    finally:
        if args.keep:
            print(f"\nfixture kept at {base}")
        else:
            for dirpath, dirnames, _ in os.walk(base):
                for d in dirnames:
                    try:
                        os.chmod(os.path.join(dirpath, d), 0o755)
                    except OSError:
                        pass
            shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
