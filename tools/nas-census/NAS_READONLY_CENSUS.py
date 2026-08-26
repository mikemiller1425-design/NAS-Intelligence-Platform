#!/usr/bin/env python3
"""NAS_READONLY_CENSUS — 4O NAS-M001B lightweight read-only census.

Answers "what is actually on the NAS, and roughly where?" using filesystem
metadata only. It is deliberately far smaller than the historical NAS
Intelligence Platform forensic inventory model.

READ-ONLY BY CONSTRUCTION
-------------------------
This module never opens a scanned file, never follows a symlink, and contains
no copy, move, rename, delete, chmod, or truncate operation. The only write in
the entire file is `_write_text`, which writes report files into the operator
supplied --output-dir, and refuses to run if that directory is inside a
scanned root.

It reads metadata via os.scandir and DirEntry.stat(follow_symlinks=False).
File *contents* are never read, so nothing is hashed, parsed, or classified by
content. Extension and size are the only signals used.

No live path, share name, host, or credential is embedded here. Roots are
supplied on the command line. That is what keeps this file compliant with the
Class B rule in docs/05-governance/path-policy.md, which admits no exemption.

Python 3.8+. Standard library only.

    python3 NAS_READONLY_CENSUS.py --root <SHARE_PATH> --output-dir <OUT>

See NAS_CENSUS_RUNBOOK.md for operator instructions and NAS_CENSUS_SAFETY.md
for the safety argument.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone

CENSUS_TOOL_VERSION = "1.1.0"
CENSUS_SCHEMA_VERSION = "1.1.0"

# --------------------------------------------------------------------------
# Exclusions carried forward from the historical work.
# Source: config/exclusions/exclusions.example.yaml, recovered and cited in
# docs/recovery/NAS_REUSABLE_SCRIPTS_AND_LOGIC.md (PR #1).
#
# Content under these names is counted in a SEPARATE excluded bucket and never
# contributes to user file counts, byte totals, or extension distribution.
# @eaDir in particular holds Synology's generated thumbnails; counting it as
# user media would materially overstate the image population.
# --------------------------------------------------------------------------
EXCLUDED_DIR_NAMES = frozenset({
    "@eaDir",      # Synology per-directory thumbnail / index sidecar
    "#recycle",    # Synology share recycle bin
    "@tmp",        # Synology temporary working area
    "@sharebin",   # Synology share bin
    ".Snapshot",   # snapshot mount point
    ".snapshot",
    "@S2S",        # Synology sync scratch
    "@sharesnap",  # Synology share snapshot area
    ".git",
    "node_modules",
})

EXCLUDED_FILE_NAMES = frozenset({
    ".DS_Store",       # macOS Finder metadata
    "Thumbs.db",       # Windows thumbnail cache
    "desktop.ini",
    ".apdisk",
    ".VolumeIcon.icns",
})

# macOS AppleDouble sidecars: "._Foo.jpg" shadowing "Foo.jpg".
APPLEDOUBLE_PREFIX = "._"

# --------------------------------------------------------------------------
# Category rollups. Extension-driven only — no content inspection.
# --------------------------------------------------------------------------
CATEGORY_EXTENSIONS = {
    "image": frozenset({
        ".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".gif", ".bmp", ".tif", ".tiff",
        ".heic", ".heif", ".webp", ".avif", ".ico", ".svg", ".psd", ".ai", ".eps",
        ".raw", ".dng", ".cr2", ".cr3", ".nef", ".nrw", ".arw", ".srf", ".sr2",
        ".orf", ".rw2", ".raf", ".pef", ".x3f", ".3fr", ".erf", ".kdc", ".mos",
    }),
    "video": frozenset({
        ".mp4", ".m4v", ".mov", ".avi", ".mkv", ".wmv", ".flv", ".webm", ".mpg",
        ".mpeg", ".mpe", ".m2v", ".mts", ".m2ts", ".ts", ".3gp", ".3g2", ".mxf",
        ".vob", ".ogv", ".rm", ".rmvb", ".asf", ".r3d", ".braw", ".insv",
    }),
    "markdown": frozenset({".md", ".markdown", ".mdown", ".mkd", ".mdx"}),
    "csv": frozenset({".csv", ".tsv", ".tab"}),
    "json": frozenset({".json", ".jsonl", ".ndjson", ".geojson"}),
    "python": frozenset({".py", ".pyw", ".pyi", ".pyx", ".pyc", ".pyo", ".pyd", ".ipynb"}),
}
CATEGORY_ORDER = ("image", "video", "markdown", "csv", "json", "python", "other")

_EXT_TO_CATEGORY = {ext: cat for cat, exts in CATEGORY_EXTENSIONS.items() for ext in exts}

# Characters that are legal on a Synology/ext4 source but hostile to macOS,
# SMB, or a later copy operation.
RISKY_NAME_CHARS = frozenset('\\:*?"<>|\r\n\t')

DEFAULT_LARGE_FILE_BYTES = 1024 ** 3     # 1 GiB
DEFAULT_DEEP_PATH_DEPTH = 20
MAX_COMPONENT_LEN = 255                  # per-name limit on most filesystems
MAX_PATH_LEN = 1024                      # conservative full-path warning line
HAZARD_SAMPLE_CAP = 200                  # per hazard list, keeps output bounded


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def categorize(ext: str) -> str:
    return _EXT_TO_CATEGORY.get(ext, "other")


def find_case_collisions(names) -> list:
    """Group names that collide when NFC-normalised and case-folded.

    Pure function over a directory listing — no filesystem access. Extracted so
    the invariant can be tested on any platform, including one whose own
    filesystem cannot hold two such names at once (see NAS_CENSUS_SAFETY.md).

    Returns a list of sorted name-groups, each with 2+ members.
    """
    folded = defaultdict(list)
    for name in names:
        folded[unicodedata.normalize("NFC", name).casefold()].append(name)
    return [sorted(group) for group in folded.values() if len(group) > 1]


def probe_case_sensitivity(root: str, max_dirs: int = 20) -> tuple:
    """Determine whether the scanned filesystem is case-sensitive. READ-ONLY.

    Finds an existing entry whose name contains a letter, then lstats the
    case-swapped name. If it resolves to the same inode the filesystem folded
    the case; if it does not exist the filesystem is case-sensitive. Nothing is
    created, modified, or removed.

    Returns (verdict, basis) where verdict is one of
    "case_sensitive" | "case_insensitive" | "undetermined".
    """
    queue, examined = [root], 0
    while queue and examined < max_dirs:
        current = queue.pop(0)
        examined += 1
        try:
            with os.scandir(current) as it:
                entries = list(it)
        except OSError:
            continue
        for entry in entries:
            name = entry.name
            swapped = name.swapcase()
            if swapped == name:
                continue          # no cased letters to flip
            try:
                original = os.lstat(entry.path)
            except OSError:
                continue
            probe_path = os.path.join(current, swapped)
            basis = os.path.relpath(entry.path, root)
            try:
                probed = os.lstat(probe_path)
            except FileNotFoundError:
                return "case_sensitive", basis
            except OSError:
                continue
            same = (probed.st_dev, probed.st_ino) == (original.st_dev, original.st_ino)
            return ("case_insensitive" if same else "case_sensitive"), basis
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False) and entry.name not in EXCLUDED_DIR_NAMES:
                    queue.append(entry.path)
            except OSError:
                continue
    return "undetermined", None


class Hazards:
    """Bounded hazard collector. Counts everything, samples up to a cap."""

    KINDS = (
        "permission_denied", "unreadable_entry", "symlink_internal",
        "symlink_external", "symlink_broken", "hard_link_member",
        "non_nfc_name", "case_collision", "risky_characters",
        "long_component", "long_path", "deep_path", "large_file",
        "zero_byte_file", "appledouble_sidecar", "special_file",
    )

    def __init__(self) -> None:
        self.counts: Counter = Counter()
        self.samples: dict[str, list] = defaultdict(list)

    def add(self, kind: str, detail) -> None:
        self.counts[kind] += 1
        bucket = self.samples[kind]
        if len(bucket) < HAZARD_SAMPLE_CAP:
            bucket.append(detail)

    def to_dict(self) -> dict:
        out = {}
        for kind in self.KINDS:
            total = self.counts.get(kind, 0)
            if not total:
                continue
            shown = self.samples.get(kind, [])
            out[kind] = {
                "count": total,
                "samples_shown": len(shown),
                "truncated": total > len(shown),
                "samples": shown,
            }
        return out


class RootCensus:
    """Accumulates one top-level share/root."""

    def __init__(self, name: str, given_path: str, args) -> None:
        self.name = name
        self.given_path = given_path
        self.observed_path = None
        self.accessible = False
        self.error = None
        self.case_sensitivity = "undetermined"
        self.case_probe_basis = None

        self.file_count = 0
        self.dir_count = 0
        self.total_bytes = 0
        self.no_extension_count = 0
        self.no_extension_bytes = 0

        self.ext_counts: Counter = Counter()
        self.ext_bytes: Counter = Counter()
        self.cat_counts: Counter = Counter()
        self.cat_bytes: Counter = Counter()

        # Excluded system/generated material — tracked, never mixed into user totals.
        self.excluded_dir_hits: Counter = Counter()
        self.excluded_file_hits: Counter = Counter()
        self.excluded_file_count = 0
        self.excluded_bytes = 0
        self.excluded_trees_skipped = 0

        self.max_depth = 0
        self.hazards = Hazards()
        self._args = args
        self._seen_inodes: set = set()

    # -- reporting -------------------------------------------------------
    def to_dict(self) -> dict:
        top_n = self._args.top_extensions
        exts = sorted(
            self.ext_counts.items(),
            key=lambda kv: (-self.ext_bytes[kv[0]], -kv[1], kv[0]),
        )
        shown = exts if top_n <= 0 else exts[:top_n]
        return {
            "name": self.name,
            "given_path": self.given_path,
            "observed_path": self.observed_path,
            "accessible": self.accessible,
            "error": self.error,
            "filesystem": {
                "case_sensitivity": self.case_sensitivity,
                "probe_basis": self.case_probe_basis,
                "note": (
                    "Read-only probe. A case_collision hazard can only occur on a "
                    "case_sensitive source, and only matters when the destination "
                    "is case_insensitive (as macOS normally is)."
                ),
            },
            "totals": {
                "file_count": self.file_count,
                "directory_count": self.dir_count,
                "apparent_bytes": self.total_bytes,
                "max_depth": self.max_depth,
                "no_extension_count": self.no_extension_count,
                "no_extension_bytes": self.no_extension_bytes,
            },
            "categories": {
                cat: {
                    "count": self.cat_counts.get(cat, 0),
                    "bytes": self.cat_bytes.get(cat, 0),
                }
                for cat in CATEGORY_ORDER
            },
            "extensions": {
                "distinct_count": len(self.ext_counts),
                "shown": len(shown),
                "truncated": len(shown) < len(exts),
                "items": [
                    {"extension": e, "count": c, "bytes": self.ext_bytes[e]}
                    for e, c in shown
                ],
            },
            "excluded_system_material": {
                "note": (
                    "Synology/OS generated content. Counted separately and NEVER "
                    "included in the user totals, categories, or extension "
                    "distribution above."
                ),
                "trees_skipped": self.excluded_trees_skipped,
                "file_count": self.excluded_file_count,
                "apparent_bytes": self.excluded_bytes,
                "directory_names_encountered": dict(sorted(self.excluded_dir_hits.items())),
                "file_names_encountered": dict(sorted(self.excluded_file_hits.items())),
            },
            "hazards": self.hazards.to_dict(),
        }


def _classify_symlink(entry_path: str, root_real: str, hz: Hazards, rel: str) -> None:
    """Record a symlink without ever following it into the tree."""
    try:
        target = os.readlink(entry_path)
    except OSError as exc:
        hz.add("unreadable_entry", {"path": rel, "error": str(exc)})
        return
    # os.path.exists follows the link; that is a stat, not a traversal, and is
    # the only way to tell a broken link from a live one.
    try:
        resolved = os.path.realpath(entry_path)
        alive = os.path.exists(entry_path)
    except OSError:
        resolved, alive = None, False

    detail = {"path": rel, "target": target, "resolved": resolved}
    if not alive:
        hz.add("symlink_broken", detail)
    elif resolved and (resolved == root_real or resolved.startswith(root_real + os.sep)):
        hz.add("symlink_internal", detail)
    else:
        # Points outside the scanned root. Recorded, never traversed.
        hz.add("symlink_external", detail)


def census_root(rc: RootCensus, args) -> None:
    """Walk one root iteratively. Never follows symlinks. Never reads content."""
    root = rc.given_path
    try:
        rc.observed_path = os.path.realpath(root)
        st = os.lstat(root)
    except OSError as exc:
        rc.error = f"{type(exc).__name__}: {exc}"
        return
    if stat.S_ISLNK(st.st_mode):
        rc.error = "root is a symlink; refusing to traverse it. Pass the real path."
        return
    if not stat.S_ISDIR(st.st_mode):
        rc.error = "root is not a directory"
        return
    rc.accessible = True
    root_real = rc.observed_path
    rc.case_sensitivity, rc.case_probe_basis = probe_case_sensitivity(root)

    hz = rc.hazards
    stack = [(root, 0)]
    while stack:
        current, depth = stack.pop()
        rc.max_depth = max(rc.max_depth, depth)
        try:
            with os.scandir(current) as it:
                entries = list(it)
        except PermissionError as exc:
            hz.add("permission_denied", {
                "path": os.path.relpath(current, root), "error": str(exc)})
            continue
        except OSError as exc:
            hz.add("unreadable_entry", {
                "path": os.path.relpath(current, root), "error": str(exc)})
            continue

        # Case-insensitive collision check, per directory. macOS is normally
        # case-insensitive while the NAS filesystem is not, so two names that
        # differ only in case cannot coexist after a copy to a Mac.
        for names in find_case_collisions([e.name for e in entries]):
            hz.add("case_collision", {
                "directory": os.path.relpath(current, root),
                "names": names,
            })

        for entry in sorted(entries, key=lambda e: e.name):
            name = entry.name
            rel = os.path.relpath(entry.path, root)

            try:
                est = entry.stat(follow_symlinks=False)
            except OSError as exc:
                hz.add("unreadable_entry", {"path": rel, "error": str(exc)})
                continue
            mode = est.st_mode

            # --- symlinks: record, never traverse -------------------------
            if stat.S_ISLNK(mode):
                _classify_symlink(entry.path, root_real, hz, rel)
                continue

            # --- excluded system directories ------------------------------
            if stat.S_ISDIR(mode):
                if name in EXCLUDED_DIR_NAMES:
                    rc.excluded_dir_hits[name] += 1
                    rc.excluded_trees_skipped += 1
                    if args.measure_excluded:
                        _measure_excluded_tree(entry.path, rc)
                    continue
                rc.dir_count += 1
                if depth + 1 > args.deep_path_depth:
                    hz.add("deep_path", {"path": rel, "depth": depth + 1})
                _check_name(name, rel, entry.path, hz)
                stack.append((entry.path, depth + 1))
                continue

            # --- non-regular files (fifo, socket, device) -----------------
            if not stat.S_ISREG(mode):
                hz.add("special_file", {"path": rel, "mode": stat.filemode(mode)})
                continue

            # --- excluded system files ------------------------------------
            if name in EXCLUDED_FILE_NAMES:
                rc.excluded_file_hits[name] += 1
                rc.excluded_file_count += 1
                rc.excluded_bytes += est.st_size
                continue
            if name.startswith(APPLEDOUBLE_PREFIX):
                hz.add("appledouble_sidecar", {"path": rel, "bytes": est.st_size})
                rc.excluded_file_hits[APPLEDOUBLE_PREFIX + "*"] += 1
                rc.excluded_file_count += 1
                rc.excluded_bytes += est.st_size
                continue

            # --- ordinary user file ---------------------------------------
            size = est.st_size
            rc.file_count += 1
            rc.total_bytes += size

            ext = os.path.splitext(name)[1].lower()
            if ext:
                rc.ext_counts[ext] += 1
                rc.ext_bytes[ext] += size
            else:
                rc.no_extension_count += 1
                rc.no_extension_bytes += size
            cat = categorize(ext)
            rc.cat_counts[cat] += 1
            rc.cat_bytes[cat] += size

            if size >= args.large_file_bytes:
                hz.add("large_file", {"path": rel, "bytes": size})
            if size == 0:
                hz.add("zero_byte_file", {"path": rel})
            if est.st_nlink > 1:
                key = (est.st_dev, est.st_ino)
                if key in rc._seen_inodes:
                    hz.add("hard_link_member", {"path": rel, "nlink": est.st_nlink})
                else:
                    rc._seen_inodes.add(key)
            _check_name(name, rel, entry.path, hz)


def _measure_excluded_tree(path: str, rc: RootCensus) -> None:
    """Size an excluded tree without letting it touch user totals."""
    stack = [path]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for e in it:
                    try:
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISDIR(st.st_mode):
                        stack.append(e.path)
                    elif stat.S_ISREG(st.st_mode):
                        rc.excluded_file_count += 1
                        rc.excluded_bytes += st.st_size
        except OSError:
            continue


def _check_name(name: str, rel: str, full: str, hz: Hazards) -> None:
    """Filename hazards that would surface during a later copy."""
    if unicodedata.normalize("NFC", name) != name:
        # macOS writes NFD; a naive comparison against NFC reports false
        # differences. See docs/02-specification/inventory-model.md nfc_form.
        hz.add("non_nfc_name", {"path": rel})
    if RISKY_NAME_CHARS & set(name) or any(ord(c) < 32 for c in name):
        hz.add("risky_characters", {"path": rel})
    elif name != name.strip() or name.endswith("."):
        hz.add("risky_characters", {"path": rel, "reason": "leading/trailing space or dot"})
    if len(name.encode("utf-8", "surrogateescape")) > MAX_COMPONENT_LEN:
        hz.add("long_component", {"path": rel, "bytes": len(name.encode("utf-8", "surrogateescape"))})
    if len(full.encode("utf-8", "surrogateescape")) > MAX_PATH_LEN:
        hz.add("long_path", {"path": rel, "bytes": len(full.encode("utf-8", "surrogateescape"))})


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------
def human_bytes(n: int) -> str:
    step = 1024.0
    val = float(n)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if abs(val) < step or unit == "PiB":
            return f"{val:,.1f} {unit}" if unit != "B" else f"{int(val):,} B"
        val /= step
    return f"{val:,.1f} PiB"


def build_document(roots: list[RootCensus], args, started: str, finished: str) -> dict:
    ok = [r for r in roots if r.accessible]
    grand_cat_counts: Counter = Counter()
    grand_cat_bytes: Counter = Counter()
    grand_ext_counts: Counter = Counter()
    grand_ext_bytes: Counter = Counter()
    grand_hazards: Counter = Counter()
    for r in ok:
        grand_cat_counts.update(r.cat_counts)
        grand_cat_bytes.update(r.cat_bytes)
        grand_ext_counts.update(r.ext_counts)
        grand_ext_bytes.update(r.ext_bytes)
        grand_hazards.update(r.hazards.counts)

    return {
        "census_schema_version": CENSUS_SCHEMA_VERSION,
        "tool": {
            "name": "NAS_READONLY_CENSUS.py",
            "version": CENSUS_TOOL_VERSION,
            "mission": "4O NAS-M001B",
            "mode": "read-only metadata census",
            "content_read": False,
            "hashing_performed": False,
            "duplicate_analysis_performed": False,
            "symlinks_followed": False,
        },
        "run": {
            "started_utc": started,
            "finished_utc": finished,
            "python_version": sys.version.split()[0],
            "platform": sys.platform,
            "os_name": os.name,
            # Hostname is deliberately NOT recorded. A private hostname is a
            # Class A value under docs/05-governance/path-policy.md.
            "hostname_recorded": False,
            "options": {
                "large_file_bytes": args.large_file_bytes,
                "deep_path_depth": args.deep_path_depth,
                "top_extensions": args.top_extensions,
                "measure_excluded": args.measure_excluded,
            },
        },
        "exclusions": {
            "source": "config/exclusions/exclusions.example.yaml (historical, via PR #1)",
            "directory_names": sorted(EXCLUDED_DIR_NAMES),
            "file_names": sorted(EXCLUDED_FILE_NAMES),
            "appledouble_prefix": APPLEDOUBLE_PREFIX,
            "policy": "excluded material is counted separately and never merged into user totals",
        },
        "summary": {
            "roots_requested": len(roots),
            "roots_accessible": len(ok),
            "roots_inaccessible": len(roots) - len(ok),
            "file_count": sum(r.file_count for r in ok),
            "directory_count": sum(r.dir_count for r in ok),
            "apparent_bytes": sum(r.total_bytes for r in ok),
            "no_extension_count": sum(r.no_extension_count for r in ok),
            "excluded_file_count": sum(r.excluded_file_count for r in ok),
            "excluded_apparent_bytes": sum(r.excluded_bytes for r in ok),
            "distinct_extensions": len(grand_ext_counts),
            "categories": {
                cat: {
                    "count": grand_cat_counts.get(cat, 0),
                    "bytes": grand_cat_bytes.get(cat, 0),
                }
                for cat in CATEGORY_ORDER
            },
            "hazard_counts": dict(sorted(grand_hazards.items())),
        },
        "roots": [r.to_dict() for r in roots],
        "classification": {
            "note": (
                "Roots are NOT classified by this tool. LEGACY / KEEP_ACTIVE / "
                "SYSTEM / UNKNOWN is an operator decision made after reviewing "
                "this census."
            ),
            "allowed_values": ["LEGACY", "KEEP_ACTIVE", "SYSTEM", "UNKNOWN"],
            "assigned": None,
        },
    }


def render_markdown(doc: dict) -> str:
    L: list[str] = []
    s = doc["summary"]
    L.append("# NAS Read-Only Census — Summary\n")
    L.append(f"- Tool: `{doc['tool']['name']}` v{doc['tool']['version']} "
             f"(schema {doc['census_schema_version']})")
    L.append(f"- Started: {doc['run']['started_utc']} · Finished: {doc['run']['finished_utc']}")
    L.append(f"- Mode: read-only metadata. Contents read: **no**. Hashing: **no**. "
             f"Symlinks followed: **no**.\n")
    L.append(f"- Roots: {s['roots_accessible']} accessible / {s['roots_requested']} requested\n")

    L.append("## Totals (user material only)\n")
    L.append("| Metric | Value |")
    L.append("| --- | --- |")
    L.append(f"| Files | {s['file_count']:,} |")
    L.append(f"| Directories | {s['directory_count']:,} |")
    L.append(f"| Apparent bytes | {human_bytes(s['apparent_bytes'])} |")
    L.append(f"| Files with no extension | {s['no_extension_count']:,} |")
    L.append(f"| Distinct extensions | {s['distinct_extensions']:,} |")
    L.append(f"| Excluded system files (NOT counted above) | {s['excluded_file_count']:,} |")
    L.append(f"| Excluded system bytes (NOT counted above) | {human_bytes(s['excluded_apparent_bytes'])} |")
    L.append("")

    L.append("## Categories\n")
    L.append("| Category | Files | Bytes |")
    L.append("| --- | ---: | ---: |")
    for cat in CATEGORY_ORDER:
        c = s["categories"][cat]
        L.append(f"| {cat} | {c['count']:,} | {human_bytes(c['bytes'])} |")
    L.append("")

    if s["hazard_counts"]:
        L.append("## Hazards observed\n")
        L.append("| Hazard | Count |")
        L.append("| --- | ---: |")
        for k, v in s["hazard_counts"].items():
            L.append(f"| {k} | {v:,} |")
        L.append("")

    L.append("## Per-root\n")
    L.append("| Root | Accessible | Files | Dirs | Bytes | Images | Videos | Python | Excluded files |")
    L.append("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for r in doc["roots"]:
        t, c = r["totals"], r["categories"]
        L.append(
            f"| `{r['name']}` | {'yes' if r['accessible'] else '**NO**'} | "
            f"{t['file_count']:,} | {t['directory_count']:,} | "
            f"{human_bytes(t['apparent_bytes'])} | {c['image']['count']:,} | "
            f"{c['video']['count']:,} | {c['python']['count']:,} | "
            f"{r['excluded_system_material']['file_count']:,} |"
        )
    L.append("")

    for r in doc["roots"]:
        if not r["accessible"]:
            L.append(f"> **`{r['name']}` was not accessible:** {r['error']}\n")

    L.append("## Top extensions per root\n")
    for r in doc["roots"]:
        if not r["accessible"]:
            continue
        L.append(f"### `{r['name']}`\n")
        items = r["extensions"]["items"]
        if not items:
            L.append("_No extensioned files._\n")
            continue
        L.append("| Extension | Files | Bytes |")
        L.append("| --- | ---: | ---: |")
        for it in items:
            L.append(f"| `{it['extension']}` | {it['count']:,} | {human_bytes(it['bytes'])} |")
        if r["extensions"]["truncated"]:
            L.append(f"\n_Showing {r['extensions']['shown']} of "
                     f"{r['extensions']['distinct_count']} distinct extensions._")
        L.append("")

    L.append("---\n")
    L.append("**Root classification is not performed by this tool.** LEGACY / "
             "KEEP_ACTIVE / SYSTEM / UNKNOWN is the operator's decision, made "
             "after reviewing this census.\n")
    return "\n".join(L)


# --------------------------------------------------------------------------
# The ONLY write path in this module.
# --------------------------------------------------------------------------
def _write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _assert_output_is_outside_roots(out_dir: str, roots: list[str]) -> None:
    out_real = os.path.realpath(out_dir)
    for r in roots:
        r_real = os.path.realpath(r)
        if out_real == r_real or out_real.startswith(r_real + os.sep):
            sys.exit(
                "REFUSING TO RUN: --output-dir is inside a scanned root.\n"
                f"  output: {out_real}\n  root:   {r_real}\n"
                "Census output must never be written into the NAS source tree."
            )


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        prog="NAS_READONLY_CENSUS.py",
        description="Read-only metadata census of one or more NAS shares/roots.",
        epilog="Reads metadata only. Never reads file contents, follows symlinks, "
               "hashes, copies, moves, renames, or deletes anything.",
    )
    p.add_argument("--root", action="append", default=[], metavar="PATH",
                   help="A top-level share/root to census. Repeatable.")
    p.add_argument("--scan-children-of", metavar="PATH",
                   help="Treat each immediate subdirectory of PATH as its own root. "
                        "Use this to census every share under a volume root at once.")
    p.add_argument("--output-dir", required=True, metavar="DIR",
                   help="Directory for census output. Must be outside every root.")
    p.add_argument("--large-file-bytes", type=int, default=DEFAULT_LARGE_FILE_BYTES,
                   help=f"Flag files at or above this size (default {DEFAULT_LARGE_FILE_BYTES}).")
    p.add_argument("--deep-path-depth", type=int, default=DEFAULT_DEEP_PATH_DEPTH,
                   help=f"Flag directories deeper than this (default {DEFAULT_DEEP_PATH_DEPTH}).")
    p.add_argument("--top-extensions", type=int, default=40,
                   help="Extensions to list per root; 0 for all (default 40).")
    p.add_argument("--measure-excluded", action="store_true",
                   help="Also size excluded system trees (@eaDir etc). Slower; "
                        "totals stay in the separate excluded bucket either way.")
    p.add_argument("--quiet", action="store_true", help="Suppress progress output.")
    p.add_argument("--version", action="version",
                   version=f"NAS_READONLY_CENSUS {CENSUS_TOOL_VERSION} "
                           f"(schema {CENSUS_SCHEMA_VERSION})")
    return p.parse_args(argv)


def resolve_roots(args) -> list[tuple[str, str]]:
    """Return [(display_name, path)]."""
    out: list[tuple[str, str]] = []
    if args.scan_children_of:
        parent = args.scan_children_of
        try:
            with os.scandir(parent) as it:
                for e in sorted(it, key=lambda e: e.name):
                    try:
                        if e.is_dir(follow_symlinks=False):
                            out.append((e.name, e.path))
                    except OSError:
                        continue
        except OSError as exc:
            sys.exit(f"FAIL: cannot list --scan-children-of {parent!r}: {exc}")
    for r in args.root:
        out.append((os.path.basename(os.path.normpath(r)) or r, r))
    return out


def main(argv=None) -> int:
    args = parse_args(argv)
    pairs = resolve_roots(args)
    if not pairs:
        sys.exit("FAIL: no roots. Pass --root PATH (repeatable) or --scan-children-of PATH.")

    _assert_output_is_outside_roots(args.output_dir, [p for _, p in pairs])
    os.makedirs(args.output_dir, exist_ok=True)

    started = _utc_now()
    roots: list[RootCensus] = []
    for name, path in pairs:
        if not args.quiet:
            print(f"[census] {name} …", file=sys.stderr, flush=True)
        rc = RootCensus(name, path, args)
        census_root(rc, args)
        if not args.quiet:
            if rc.accessible:
                print(f"[census] {name}: {rc.file_count:,} files, "
                      f"{human_bytes(rc.total_bytes)}", file=sys.stderr, flush=True)
            else:
                print(f"[census] {name}: NOT ACCESSIBLE — {rc.error}",
                      file=sys.stderr, flush=True)
        roots.append(rc)
    finished = _utc_now()

    doc = build_document(roots, args, started, finished)
    json_path = os.path.join(args.output_dir, "nas_census.json")
    md_path = os.path.join(args.output_dir, "nas_census_summary.md")
    _write_text(json_path, json.dumps(doc, indent=2, sort_keys=False, ensure_ascii=False) + "\n")
    _write_text(md_path, render_markdown(doc))

    if not args.quiet:
        s = doc["summary"]
        print(f"\n[census] done — {s['file_count']:,} user files, "
              f"{human_bytes(s['apparent_bytes'])} across "
              f"{s['roots_accessible']}/{s['roots_requested']} roots",
              file=sys.stderr)
        print(f"[census] wrote {json_path}", file=sys.stderr)
        print(f"[census] wrote {md_path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
