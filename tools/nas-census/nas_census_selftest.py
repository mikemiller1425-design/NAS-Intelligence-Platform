#!/usr/bin/env python3
"""Self-test for NAS_READONLY_CENSUS.py against a synthetic fixture.

Deliberately kept OUT of NAS_READONLY_CENSUS.py. The census module must
contain no fixture creation, no cleanup, and no deletion of any kind, so that
its read-only property can be proven by inspection. All fixture construction
and teardown lives here, and only ever under a temporary directory.

PLATFORM AWARENESS
------------------
The fixture adapts to the filesystem it is built on. macOS (APFS/HFS+) is
normally case-INSENSITIVE and case-preserving, so a fixture containing both
"Photo.JPG" and "photo.jpg" cannot exist there: the second write lands on the
first file. Building it blindly corrupts every downstream count.

Where the on-disk form of a condition cannot exist on the host filesystem, the
underlying invariant is still tested — via the pure function the census uses —
and the on-disk assertion is reported as a PLATFORM skip with its reason.

    python3 nas_census_selftest.py
    python3 nas_census_selftest.py --keep                      # leave fixture
    python3 nas_census_selftest.py --assume-case-insensitive   # force that branch

Exit code 0 means every REQUIRED assertion passed. Optional skips (a missing
`jsonschema`) never fail the run.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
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
# Declarative fixture. Expectations are derived from the lists actually used
# to build it, never hardcoded, so the test cannot drift from the fixture.
# --------------------------------------------------------------------------
NFD_NAME = unicodedata.normalize("NFD", "caf\u00e9_menu.md")
# Built with normalize() rather than written as a literal: a source file
# can be normalised to NFC in transit, which would silently disarm this
# test by creating a precomposed name the census correctly ignores.
BIG_FILE_BYTES = 5000                     # exceeds the test --large-file-bytes
OUTSIDE_EXT = ".outsideonly"              # unique: appears ONLY beyond a symlink

# Ordinary user material present on every platform.
BASE_USER_FILES = [
    ("photos/beach.jpg", 120),
    ("photos/sunset.jpeg", 130),
    ("photos/raw/shot.dng", 400),         # unique ext: internal-symlink probe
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
    ("misc/trailing_space ", 12),         # risky name
]

# Two names differing only in case. Creatable ONLY on a case-sensitive
# filesystem; on macOS the second write would land on the first file.
CASE_COLLISION_PAIR = [("photos/Photo.JPG", 111), ("photos/photo.jpg", 112)]

# The stand-in used when the host filesystem cannot hold the pair.
CASE_INSENSITIVE_SUBSTITUTE = [("photos/photo.jpg", 112)]

# Inside a chmod 000 directory. Counted only when the process can read it,
# which is the case for euid 0 — so expectations are computed conditionally.
LOCKED_FILE = ("locked_dir/unreadable.jpg", 123)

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

# Lives outside the censused root; reachable only through a symlink.
OUTSIDE_FILES = [(f"secret_area/should_not_be_counted{OUTSIDE_EXT}", 999)]

CATEGORY_OF_EXT = {
    ".jpg": "image", ".jpeg": "image", ".dng": "image", ".png": "image",
    ".mp4": "video", ".mov": "video",
    ".md": "markdown", ".csv": "csv", ".tsv": "csv",
    ".json": "json", ".jsonl": "json",
    ".py": "python", ".ipynb": "python",
}


def load_census_module():
    spec = importlib.util.spec_from_file_location("nas_readonly_census", CENSUS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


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


def detect_case_sensitivity(base: str) -> bool:
    """True when the filesystem under `base` distinguishes case.

    Probes by creating one temporary file and looking for its lowercased name.
    Confined to the self-test's own temp area; the census never does this.
    """
    probe_dir = os.path.join(base, "_case_probe")
    os.makedirs(probe_dir, exist_ok=True)
    upper = os.path.join(probe_dir, "CaseProbe.tmp")
    with open(upper, "wb") as fh:
        fh.write(b"probe")
    sensitive = not os.path.exists(os.path.join(probe_dir, "caseprobe.tmp"))
    shutil.rmtree(probe_dir, ignore_errors=True)
    return sensitive


def _write(path: str, size: int) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"x" * size)


def build_fixture(base: str, case_sensitive: bool) -> tuple:
    """Create the synthetic tree. Returns (root, outside, user_files)."""
    root = os.path.join(base, "fixture_share")
    outside = os.path.join(base, "outside")

    user_files = list(BASE_USER_FILES)
    user_files += CASE_COLLISION_PAIR if case_sensitive else CASE_INSENSITIVE_SUBSTITUTE

    for rel, size in user_files + EXCLUDED_FILES:
        _write(os.path.join(root, rel), size)
    for rel, size in OUTSIDE_FILES:
        _write(os.path.join(outside, rel), size)

    # Symlinks — the census must record these and never traverse them.
    os.symlink(os.path.join(outside, "secret_area"), os.path.join(root, "link_external"))
    os.symlink(os.path.join(root, "photos"), os.path.join(root, "link_internal"))
    os.symlink(os.path.join(root, "does_not_exist"), os.path.join(root, "link_broken"))

    # Permission-denied simulation.
    rel, size = LOCKED_FILE
    _write(os.path.join(root, rel), size)
    os.chmod(os.path.join(root, os.path.dirname(rel)), 0o000)
    return root, outside, user_files


def snapshot(root: str) -> dict:
    """Content hash + metadata for every fixture entry, to prove non-mutation."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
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


class Results:
    """PASS/FAIL/SKIP tracker that separates required from optional outcomes."""

    def __init__(self) -> None:
        self.rows: list = []

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        self.rows.append(("PASS" if ok else "FAIL", name, detail, None))

    def skip(self, name: str, detail: str, kind: str = "optional") -> None:
        self.rows.append(("SKIP", name, detail, kind))

    @property
    def failed(self) -> int:
        return sum(1 for s, *_ in self.rows if s == "FAIL")

    def render(self) -> str:
        width = max(len(n) for _, n, _, _ in self.rows)
        lines = ["=" * (width + 40)]
        for status, name, detail, kind in self.rows:
            tag = f"SKIP/{kind}" if status == "SKIP" else status
            lines.append(f"[{tag:<13}] {name.ljust(width)}  {detail}")
        lines.append("=" * (width + 40))
        passed = sum(1 for s, *_ in self.rows if s == "PASS")
        opt = sum(1 for s, _, _, k in self.rows if s == "SKIP" and k == "optional")
        plat = sum(1 for s, _, _, k in self.rows if s == "SKIP" and k == "platform")
        lines.append(f"REQUIRED : {passed} passed, {self.failed} failed")
        lines.append(f"SKIPPED  : {plat} platform (invariant covered elsewhere), "
                     f"{opt} optional (not a safety result)")
        lines.append("=" * (width + 40))
        lines.append(f"SELFTEST = {'FULL_PASS' if self.failed == 0 else 'FAIL'}")
        lines.append("=" * (width + 40))
        return "\n".join(lines)


def expected_user_counts(user_files, include_locked: bool) -> dict:
    """Derive expectations from the fixture actually built, never hardcoded.

    include_locked: euid 0 can read a chmod 000 directory, so the locked file
    is counted. A normal user cannot, and it is reported as permission_denied.
    """
    files = list(user_files) + ([LOCKED_FILE] if include_locked else [])
    cats = {"image": 0, "video": 0, "markdown": 0, "csv": 0, "json": 0,
            "python": 0, "other": 0}
    no_ext = 0
    total_bytes = 0
    for rel, size in files:
        ext = os.path.splitext(rel)[1].lower()
        total_bytes += size
        if not ext:
            no_ext += 1
        cats[CATEGORY_OF_EXT.get(ext, "other")] += 1
    return {"count": len(files), "bytes": total_bytes, "no_ext": no_ext,
            "categories": cats}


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
    ap.add_argument("--assume-case-insensitive", action="store_true",
                    help="force the case-insensitive fixture branch, so the "
                         "macOS code path can be exercised from any platform")
    args = ap.parse_args()

    base = tempfile.mkdtemp(prefix="nas_census_selftest_")
    r = Results()
    try:
        real_sensitive = detect_case_sensitivity(base)
        case_sensitive = real_sensitive and not args.assume_case_insensitive
        fs_label = ("case-sensitive" if case_sensitive else "case-INsensitive")
        forced = " (forced)" if args.assume_case_insensitive and real_sensitive else ""
        print(f"fixture filesystem: {fs_label}{forced}  ·  platform={sys.platform}\n")

        root, outside, user_files = build_fixture(base, case_sensitive)
        before = snapshot(root)

        outdir = os.path.join(base, "census_out")
        doc = run_census(root, outdir)
        rd = doc["roots"][0]
        totals, cats, hz = rd["totals"], rd["categories"], rd["hazards"]
        exc = rd["excluded_system_material"]

        running_as_root = (os.geteuid() == 0) if hasattr(os, "geteuid") else False
        exp = expected_user_counts(user_files, include_locked=running_as_root)
        ext_items = {i["extension"]: i for i in rd["extensions"]["items"]}

        # 1 — user file count is exact
        r.check("user file count is exact",
                totals["file_count"] == exp["count"],
                f"got {totals['file_count']}, expected {exp['count']} "
                f"({len(user_files)} fixture files, {fs_label})")

        # 2 — user byte total is exact
        r.check("user apparent bytes exact",
                totals["apparent_bytes"] == exp["bytes"],
                f"got {totals['apparent_bytes']}, expected {exp['bytes']}")

        # 3 — every category matches
        bad = [f"{c}: got {cats[c]['count']} want {exp['categories'][c]}"
               for c in exp["categories"] if cats[c]["count"] != exp["categories"][c]]
        r.check("category rollups exact", not bad,
                "; ".join(bad) or "image/video/md/csv/json/python/other")

        # 4 — extensionless files counted
        r.check("extensionless files counted",
                totals["no_extension_count"] == exp["no_ext"],
                f"got {totals['no_extension_count']}, expected {exp['no_ext']}")

        # 5 — CRITICAL: excluded material never contaminates user counts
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

        # 9 — symlinks NOT traversed. Measured directly against unique markers
        # rather than against grand totals, so an unrelated count discrepancy
        # can never masquerade as a symlink-traversal failure.
        r.check("external symlink not traversed",
                OUTSIDE_EXT not in ext_items,
                f"{OUTSIDE_EXT} (exists only beyond link_external) absent from "
                f"{len(ext_items)} extensions")
        dng = ext_items.get(".dng", {}).get("count", 0)
        r.check("internal symlink not traversed (no double count)",
                dng == 1,
                f".dng count={dng}; link_internal -> photos/ would make it 2")

        # 10 — nested directories traversed
        r.check("nested directories traversed", totals["max_depth"] >= 3,
                f"max_depth={totals['max_depth']}")

        # 11 — permission denial recorded
        denied = hz.get("permission_denied", {}).get("count", 0)
        if running_as_root:
            r.skip("permission denial recorded",
                   "euid 0 — chmod 000 does not deny; exercised when unprivileged",
                   kind="platform")
        else:
            r.check("permission denial recorded", denied >= 1, f"count={denied}")

        # 12 — filename hazards
        nfd_present = any(unicodedata.normalize("NFC", n) != n
                          for n in os.listdir(os.path.join(root, "notes")))
        if nfd_present:
            r.check("non-NFC filename detected",
                    hz.get("non_nfc_name", {}).get("count", 0) >= 1,
                    "fixture retained an NFD name")
        else:
            r.skip("non-NFC filename detected",
                   "filesystem normalised the NFD fixture name to NFC (e.g. HFS+)",
                   kind="platform")

        r.check("risky characters detected", hz.get("risky_characters", {}).get("count", 0) >= 1,
                "trailing-space name")
        r.check("large file flagged", hz.get("large_file", {}).get("count", 0) >= 1)
        r.check("zero-byte file flagged", hz.get("zero_byte_file", {}).get("count", 0) >= 1)
        r.check("AppleDouble sidecar flagged",
                hz.get("appledouble_sidecar", {}).get("count", 0) >= 1)

        # 13 — CASE COLLISION.
        # The invariant is always tested through the pure function the census
        # uses. The on-disk form is only testable where the filesystem can hold
        # two names differing solely by case.
        census_mod = load_census_module()
        groups = census_mod.find_case_collisions(
            ["Photo.JPG", "photo.jpg", "beach.jpg", "A.txt", "a.TXT", "solo.md"])
        r.check("case-collision detector (pure function)",
                groups == [["Photo.JPG", "photo.jpg"], ["A.txt", "a.TXT"]],
                f"{len(groups)} groups found, non-colliding names ignored")
        r.check("case-collision detector NFC-normalises before folding",
                census_mod.find_case_collisions(
                    [unicodedata.normalize("NFD", "Café.txt"),
                     unicodedata.normalize("NFC", "café.txt")]) != [],
                "NFD vs NFC spellings of the same name collide")

        if case_sensitive:
            r.check("case collision detected on disk",
                    hz.get("case_collision", {}).get("count", 0) >= 1,
                    "Photo.JPG + photo.jpg coexist on this filesystem")
        else:
            r.skip("case collision detected on disk",
                   "filesystem is case-insensitive; the pair cannot coexist, so "
                   "the fixture omits it. Invariant covered by the two pure-"
                   "function assertions above",
                   kind="platform")
            r.check("case-insensitive fixture avoided a silent collapse",
                    totals["file_count"] == exp["count"]
                    and ".jpg" in ext_items,
                    "substitute single photo.jpg present; no file was overwritten")

        # 14 — case-sensitivity probe reports the truth about this filesystem
        probed = rd["filesystem"]["case_sensitivity"]
        r.check("census case-sensitivity probe agrees with the filesystem",
                probed == ("case_sensitive" if real_sensitive else "case_insensitive"),
                f"probe={probed}, actual={'case_sensitive' if real_sensitive else 'case_insensitive'}"
                f", basis={rd['filesystem']['probe_basis']!r}")

        # 15 — declared read-only posture in the output
        t = doc["tool"]
        r.check("output declares read-only posture",
                t["content_read"] is False and t["hashing_performed"] is False
                and t["symlinks_followed"] is False and t["duplicate_analysis_performed"] is False)

        # 16 — tool does not classify roots
        r.check("tool assigns no LEGACY/KEEP_ACTIVE classification",
                doc["classification"]["assigned"] is None)

        # 17 — hostname not recorded (Class A)
        r.check("hostname not recorded", doc["run"]["hostname_recorded"] is False)

        # 18 — NEGATIVE TEST: refuses to write inside a scanned root
        inside = os.path.join(root, "census_out")
        proc = subprocess.run(
            [sys.executable, CENSUS, "--root", root, "--output-dir", inside, "--quiet"],
            capture_output=True, text=True)
        r.check("refuses --output-dir inside a scanned root",
                proc.returncode != 0 and "REFUSING TO RUN" in (proc.stdout + proc.stderr),
                f"exit={proc.returncode}")
        r.check("refused run created nothing inside root", not os.path.exists(inside))

        # 19 — static proof: no mutation verbs in the census module
        src = open(CENSUS, encoding="utf-8").read()
        banned = ["shutil.copy", "shutil.move", "shutil.rmtree", "os.remove", "os.unlink",
                  "os.rmdir", "os.rename", "os.replace", "os.chmod", "os.chown",
                  "os.truncate", "os.link", "os.symlink", "os.mknod", "subprocess"]
        hits = [b for b in banned if b in src]
        r.check("census module contains no mutation calls", not hits, f"hits={hits}")

        # 20 — only one write site, and it targets the output dir
        r.check("census module has exactly one open-for-write",
                src.count('open(') == 1 and 'open(path, "w"' in src,
                f"open() occurrences={src.count('open(')}")

        # 21 — no literal live path (Class B compliance). Patterns are read from
        # the policy document at runtime rather than embedded here.
        patterns = load_live_patterns()
        if patterns is None:
            r.skip("census module embeds no literal live path",
                   "policy document not reachable from this checkout",
                   kind="platform")
        else:
            literals = [pat for pat in patterns if pat in src]
            r.check("census module embeds no literal live path", not literals,
                    f"{len(patterns)} patterns read from path-policy.md; hits={literals}")

        # 22 — output conforms to the published schema (optional dependency)
        schema_path = os.path.join(HERE, "NAS_CENSUS_OUTPUT_SCHEMA.json")
        try:
            import jsonschema  # not stdlib; the census itself never needs it
        except ImportError:
            r.skip("output conforms to NAS_CENSUS_OUTPUT_SCHEMA.json",
                   "jsonschema not installed — optional, never a safety result",
                   kind="optional")
        else:
            with open(schema_path, encoding="utf-8") as fh:
                schema = json.load(fh)
            jsonschema.Draft202012Validator.check_schema(schema)
            errs = list(jsonschema.Draft202012Validator(schema).iter_errors(doc))
            r.check("output conforms to NAS_CENSUS_OUTPUT_SCHEMA.json", not errs,
                    "; ".join(f"{list(e.path)}: {e.message}" for e in errs[:3]) or "0 errors")

        # 23 — CRITICAL: fixture is byte-for-byte unmodified
        after = snapshot(root)
        changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
        r.check("no fixture file modified by the census", not changed,
                f"{len(before)} entries hashed before/after; changed={changed[:5]}")

        print(r.render())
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
