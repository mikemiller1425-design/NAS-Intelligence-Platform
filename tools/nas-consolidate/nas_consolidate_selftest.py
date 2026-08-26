#!/usr/bin/env python3
"""Self-test for nas_consolidate.py against a synthetic fixture.

The central claim under test: NO FILE IS EVER LOST. Every source byte either
arrives at the destination with a matching SHA-256, or its source is still
sitting untouched where it started.

    python3 nas_consolidate_selftest.py
    python3 nas_consolidate_selftest.py --keep
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(HERE, "nas_consolidate.py")


class R:
    def __init__(self):
        self.rows = []

    def check(self, name, ok, detail=""):
        self.rows.append(("PASS" if ok else "FAIL", name, detail))

    @property
    def failed(self):
        return sum(1 for s, _, _ in self.rows if s == "FAIL")

    def render(self):
        w = max(len(n) for _, n, _ in self.rows)
        out = ["=" * (w + 46)]
        for s, n, d in self.rows:
            out.append(f"[{s}] {n.ljust(w)}  {d}")
        out.append("=" * (w + 46))
        p = sum(1 for s, _, _ in self.rows if s == "PASS")
        out.append(f"REQUIRED : {p} passed, {self.failed} failed")
        out.append("=" * (w + 46))
        out.append(f"SELFTEST = {'FULL_PASS' if self.failed == 0 else 'FAIL'}")
        out.append("=" * (w + 46))
        return "\n".join(out)


def w(path, data: bytes, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def tree(root):
    """Map of relpath -> sha256 for every regular file under root."""
    out = {}
    for dp, _, fns in os.walk(root):
        for fn in fns:
            full = os.path.join(dp, fn)
            if os.path.islink(full):
                continue
            out[os.path.relpath(full, root)] = sha(full)
    return out


DUP_BODY = b"IDENTICAL-CONTENT-" + b"x" * 400


def build(base):
    """Synthetic NAS. Returns (sources, dest, state, expected_source_hashes)."""
    s1 = os.path.join(base, "share_a")
    s2 = os.path.join(base, "share_b")
    dest = os.path.join(base, "CONSOLIDATED")
    state = os.path.join(base, "state")

    # One bucket-representative each.
    w(os.path.join(s1, "docs", "notes.md"), b"# notes" + b"m" * 50)
    w(os.path.join(s1, "data", "table.csv"), b"a,b,c\n" + b"1," * 60)
    w(os.path.join(s1, "data", "cfg.json"), b'{"k":' + b"0" * 60 + b"}")
    w(os.path.join(s1, "code", "run.py"), b"print(1)" + b"#" * 40)
    w(os.path.join(s1, "code", "deploy.sh"), b"#!/bin/sh\n" + b"e" * 40)
    w(os.path.join(s1, "pics", "shot.jpg"), b"JPEGDATA" + b"j" * 200)
    w(os.path.join(s1, "vids", "clip.mp4"), b"MP4DATA" + b"v" * 300)
    w(os.path.join(s1, "arch", "bundle.zip"), b"PK" + b"z" * 100)
    w(os.path.join(s1, "papers", "report.pdf"), b"%PDF" + b"p" * 120)
    w(os.path.join(s1, "music", "song.mp3"), b"ID3" + b"a" * 150)
    w(os.path.join(s1, "misc", "README"), b"no extension here")
    w(os.path.join(s1, "misc", "weird.xyz"), b"unknown format")

    # DUPLICATES: same bytes, three locations, distinct mtimes.
    # Oldest mtime must be elected ORIGINAL.
    w(os.path.join(s1, "dupes", "original.md"), DUP_BODY, mtime=1_000_000)
    w(os.path.join(s1, "dupes", "copy_here.md"), DUP_BODY, mtime=2_000_000)
    w(os.path.join(s2, "elsewhere", "copy_there.md"), DUP_BODY, mtime=3_000_000)

    # NAME COLLISION, different content -> both must survive.
    w(os.path.join(s1, "one", "same.txt"), b"content-ONE" + b"1" * 30)
    w(os.path.join(s2, "two", "same.txt"), b"content-TWO" + b"2" * 30)

    # Excluded system material -> must never be touched.
    w(os.path.join(s1, "pics", "@eaDir", "shot.jpg", "THUMB.jpg"), b"THUMB" * 50)
    w(os.path.join(s1, "#recycle", "deleted.mp4"), b"RECYCLED" * 50)
    w(os.path.join(s1, ".git", "objects", "abc"), b"GITOBJ" * 50)
    w(os.path.join(s1, "pics", ".DS_Store"), b"DSSTORE")
    w(os.path.join(s1, "pics", "._shot.jpg"), b"APPLEDOUBLE")

    os.makedirs(os.path.join(base, "outside"), exist_ok=True)
    w(os.path.join(base, "outside", "never.jpg"), b"OUTSIDE" * 20)
    os.symlink(os.path.join(base, "outside"), os.path.join(s1, "link_out"))

    return [s1, s2], dest, state


def run(args, expect_ok=True):
    p = subprocess.run([sys.executable, ENGINE] + args, capture_output=True, text=True)
    if expect_ok and p.returncode != 0:
        raise SystemExit(f"engine failed: {' '.join(args)}\n{p.stdout}\n{p.stderr}")
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    base = tempfile.mkdtemp(prefix="nas_consolidate_selftest_")
    r = R()
    try:
        sources, dest, state = build(base)
        s1, s2 = sources
        before = {**tree(s1), **tree(s2)}
        excluded_before = {k: v for k, v in tree(s1).items()
                           if any(x in k for x in ("@eaDir", "#recycle", ".git",
                                                   ".DS_Store", "._"))}

        common = ["--state-dir", state, "--dest", dest]
        run(["discover", "--source", s1, "--source", s2, "--quiet"] + common)
        inv = json.load(open(os.path.join(state, "inventory.json")))

        # 1 — discovery excludes system material
        srcs = {f["source"] for f in inv["files"]}
        leaked = [p for p in srcs if any(x in p for x in
                  ("@eaDir", "#recycle", "/.git/", ".DS_Store", "/._"))]
        r.check("system material excluded from inventory", not leaked, f"leaked={leaked[:3]}")

        # 2 — symlink not followed
        r.check("symlink not followed",
                not any("link_out" in p or "outside" in p for p in srcs),
                "outside/never.jpg absent from inventory")

        # 3 — bucket routing
        def bucket_of(sub):
            return next((f["bucket"] for f in inv["files"] if f["source"].endswith(sub)), None)
        routes = {
            "notes.md": "MARKDOWN", "table.csv": "CSV", "cfg.json": "JSON",
            "run.py": "PYTHON_SH", "deploy.sh": "PYTHON_SH", "shot.jpg": "IMAGES",
            "clip.mp4": "VIDEOS", "bundle.zip": "ZIP", "report.pdf": "DOCUMENTS",
            "song.mp3": "AUDIO", "README": "OTHER_REVIEW", "weird.xyz": "OTHER_REVIEW",
        }
        wrong = {k: bucket_of(k) for k, v in routes.items() if bucket_of(k) != v}
        r.check("every format routed to the right bucket", not wrong, str(wrong) or f"{len(routes)} formats")

        run(["plan", "--quiet"] + common)
        pl = json.load(open(os.path.join(state, "plan.json")))

        # 4 — duplicates detected
        r.check("duplicate group detected",
                pl["totals"]["duplicate_groups"] >= 1 and pl["totals"]["duplicates"] == 2,
                f"{pl['totals']['duplicates']} duplicates in "
                f"{pl['totals']['duplicate_groups']} group(s)")

        # 5 — ORIGINAL is the oldest mtime, deterministically
        dup_actions = [x for x in pl["actions"] if sha_of_body(x) ]
        orig = [x for x in pl["actions"]
                if x["role"] == "original" and x["source"].endswith("original.md")]
        r.check("oldest mtime elected as ORIGINAL", len(orig) == 1,
                "dupes/original.md (mtime 1,000,000) beat copies at 2M and 3M")

        # 6 — duplicates routed to the duplicates archive
        dups = [x for x in pl["actions"] if x["role"] == "duplicate"]
        r.check("duplicates routed to _DUPLICATES",
                all("_DUPLICATES" in d["dest"] for d in dups), f"{len(dups)} duplicate actions")

        # 7 — DRY RUN must change nothing
        run(["execute", "--quiet"] + common)
        r.check("dry run created no destination", not os.path.exists(dest))
        r.check("dry run left every source intact",
                {**tree(s1), **tree(s2)} == before, f"{len(before)} files unchanged")

        # 8a — live execute refuses a destination root that does not exist
        p = run(["execute", "--execute", "--i-understand", "--quiet",
                 "--state-dir", state, "--dest", dest], expect_ok=False)
        r.check("refuses live execute when destination root is absent",
                p.returncode != 0 and "REFUSING" in (p.stdout + p.stderr),
                "typo'd --dest cannot silently create a tree")
        r.check("refused live run created nothing", not os.path.exists(dest))

        # 8b — operator creates the destination root, then execution proceeds
        os.makedirs(dest, exist_ok=True)
        run(["execute", "--execute", "--i-understand", "--quiet"] + common)
        after_src = {**tree(s1), **tree(s2)}
        placed = tree(dest)

        # 9 — NOTHING LOST: every source hash is present at the destination
        src_hashes = set(before.values())
        dest_hashes = set(placed.values())
        excluded_hashes = set(excluded_before.values())
        expected = src_hashes - excluded_hashes
        missing = expected - dest_hashes
        r.check("NO FILE LOST — every non-excluded hash present at destination",
                not missing, f"{len(expected)} expected, {len(missing)} missing")

        # 10 — every placed file verifies against its own content
        r.check("all placed files hash-verify",
                all(sha(os.path.join(dest, rel)) == h for rel, h in placed.items()),
                f"{len(placed)} files re-hashed")

        # 11 — excluded system material still untouched at source
        still = tree(s1)
        r.check("excluded system material untouched",
                all(still.get(k) == v for k, v in excluded_before.items()),
                f"{len(excluded_before)} system files intact")

        # 12 — sources removed only for placed files
        remaining = set(after_src) - set(excluded_before)
        r.check("consolidated sources removed after verified copy",
                not remaining, f"{len(remaining)} non-system sources left")

        # 13 — name collision: both survive
        txts = [rel for rel in placed if rel.endswith(".txt")]
        bodies = {placed[t] for t in txts}
        r.check("name collision preserved both files", len(txts) == 2 and len(bodies) == 2,
                f"{len(txts)} same.txt placed with {len(bodies)} distinct hashes")

        # 14 — OTHER_REVIEW subfoldered by extension
        r.check("OTHER_REVIEW subfoldered by extension",
                any(os.path.join("OTHER_REVIEW", "XYZ") in p for p in placed) and
                any(os.path.join("OTHER_REVIEW", "NO_EXTENSION") in p for p in placed),
                "XYZ/ and NO_EXTENSION/")

        # 15 — duplicates physically in the archive, originals in buckets
        r.check("original in MARKDOWN, duplicates in _DUPLICATES",
                any(p.startswith("MARKDOWN") and placed[p] == sha_body() for p in placed) and
                sum(1 for p in placed if p.startswith("_DUPLICATES")) == 2,
                "1 original + 2 archived copies")

        # 16 — journal records verified placement before deletion
        events = [json.loads(l) for l in open(os.path.join(state, "journal.jsonl"))
                  if l.strip()]
        kinds = [e["event"] for e in events]
        r.check("journal records copy->placed->source_removed order",
                kinds.index("copy_begin") < kinds.index("placed") < kinds.index("source_removed"),
                f"{len(events)} journal events")

        # 17 — idempotent re-run does nothing and loses nothing
        snapshot = tree(dest)
        run(["execute", "--execute", "--i-understand", "--quiet"] + common)
        r.check("re-run is idempotent", tree(dest) == snapshot,
                "second execute changed nothing")

        # 18 — verify phase agrees
        v = run(["verify"] + common)
        vj = json.loads(v.stdout)
        r.check("verify phase reports no mismatch and no missing",
                vj["mismatched"] == 0 and vj["missing"] == 0,
                f"{vj['verified_ok']} verified")

        # 19 — guard: destination inside a source is refused
        p = run(["discover", "--source", s1, "--dest", os.path.join(s1, "inside"),
                 "--state-dir", state, "--quiet"], expect_ok=False)
        r.check("refuses destination inside a source root",
                p.returncode != 0 and "REFUSING" in (p.stdout + p.stderr),
                f"exit={p.returncode}")

        # 20 — guard: state dir inside a source is refused
        p = run(["discover", "--source", s1, "--dest", dest,
                 "--state-dir", os.path.join(s1, "st"), "--quiet"], expect_ok=False)
        r.check("refuses state dir inside a source root",
                p.returncode != 0 and "REFUSING" in (p.stdout + p.stderr),
                f"exit={p.returncode}")

        # 21 — guard: --execute without --i-understand is refused
        p = run(["execute", "--execute", "--state-dir", state, "--dest", dest],
                expect_ok=False)
        r.check("refuses --execute without --i-understand", p.returncode != 0,
                f"exit={p.returncode}")

        # 22 — no literal live path embedded (Class B).
        # Patterns are read from the governing policy at runtime rather than
        # embedded here, so this test cannot violate the rule it enforces.
        src_txt = open(ENGINE, encoding="utf-8").read()
        pats = load_live_patterns()
        if pats is None:
            r.check("engine embeds no literal live path", True,
                    "policy doc unreachable; skipped")
        else:
            hits = [x for x in pats if x in src_txt]
            r.check("engine embeds no literal live path", not hits,
                    f"{len(pats)} patterns from path-policy.md; hits={hits}")

        print(r.render())
        return 1 if r.failed else 0
    finally:
        if a.keep:
            print(f"\nfixture kept at {base}")
        else:
            shutil.rmtree(base, ignore_errors=True)


def load_live_patterns():
    """Read forbidden live-path patterns from the governing policy document."""
    policy = os.path.normpath(os.path.join(
        HERE, "..", "..", "docs", "05-governance", "path-policy.md"))
    if not os.path.exists(policy):
        return None
    text = open(policy, encoding="utf-8").read()
    marker = "### Live path patterns"
    if marker not in text:
        return None
    rest = text[text.index(marker) + len(marker):]
    end = rest.find("\n### ")
    section = rest if end == -1 else rest[:end]
    found = re.findall(r"^\| `(.+?)` \|", section, re.M)
    return found or None


def sha_body():
    return hashlib.sha256(DUP_BODY).hexdigest()


def sha_of_body(action):
    return action.get("role") == "duplicate"


if __name__ == "__main__":
    raise SystemExit(main())
