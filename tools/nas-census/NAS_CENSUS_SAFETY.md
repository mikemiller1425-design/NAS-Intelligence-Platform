# NAS Census Safety

**Subject:** `NAS_READONLY_CENSUS.py` v1.1.0
**Claim:** the census reads NAS metadata and writes nothing to the NAS.

Verify what you received before running it (`shasum -a 256 <file>`):

| Artifact | SHA-256 |
| --- | --- |
| `NAS_READONLY_CENSUS.py` | `1823748add9270cbae26313843f0e58827cb0d89a26a2dae7dbc77febd3f2cdb` |
| `nas_census_selftest.py` | `6bc31303f2f264d2ca19142bce69e23527f861bedc66be00b754685e83e6c0dd` |
| `NAS_CENSUS_OUTPUT_SCHEMA.json` | `e672eee11284172ee1fbe8f21359f87d278a9deacd5d931dc0bb523dfa23a67a` |

This document states the claim precisely, then proves it. Every command below is reproducible against the committed file.

---

## 1. The precise claim

> `NAS_READONLY_CENSUS.py` performs **no** copy, move, rename, delete, chmod, chown, truncate, or link operation anywhere, and performs **no** write of any kind inside a scanned root.
>
> It performs exactly **two** write operations in total, both against the operator-supplied `--output-dir`, and it refuses to start if that directory lies inside a scanned root.

It is not claimed that the script writes nothing at all — it must write its report. The claim is that it cannot write to the **source**.

---

## 2. Proof — no mutation operations exist

```
$ grep -nE "shutil\.(copy|move|rmtree)|os\.(remove|unlink|rmdir|rename|replace|chmod|chown|truncate|link|symlink|mknod)|subprocess" NAS_READONLY_CENSUS.py
(no matches)
```

Stronger — the complete set of `os.*` calls in the file:

| Call | Count | Effect |
| --- | --- | --- |
| `os.path.relpath` | 5 | pure string |
| `os.scandir` | 4 | read |
| `os.path.realpath` | 4 | read |
| `os.path.join` | 3 | pure string |
| `os.lstat` | 3 | read |
| `os.readlink` | 1 | read |
| `os.path.splitext` | 1 | pure string |
| `os.path.normpath` | 1 | pure string |
| `os.path.exists` | 1 | read |
| `os.path.basename` | 1 | pure string |
| **`os.makedirs`** | **1** | **write — output dir only** |

Nothing that mutates a file appears anywhere. `shutil` is not imported.

### Imports — standard library only

```
argparse, json, os, stat, sys, unicodedata,
collections.Counter, collections.defaultdict, datetime
```

No third-party package, no network module, no `subprocess`. **The script cannot reach the network or shell out.**

---

## 3. Proof — exactly one write site

```
$ grep -n "open(" NAS_READONLY_CENSUS.py
616:    with open(path, "w", encoding="utf-8") as fh:
```

One `open()` in the entire file, inside `_write_text`, called twice — once for `<OUTPUT_DIR>/nas_census.json`, once for `<OUTPUT_DIR>/nas_census_summary.md`. Both paths are built with `os.path.join(args.output_dir, ...)`.

**No scanned file is ever opened.** That is what makes "no content archaeology" structural rather than a promise: contents cannot be read, hashed, parsed, or classified, because no file handle to a scanned file is ever created.

---

## 4. Proof — output cannot land inside a scanned root

`_assert_output_is_outside_roots` runs **before** `os.makedirs` and before any traversal:

```python
out_real = os.path.realpath(out_dir)
for r in roots:
    r_real = os.path.realpath(r)
    if out_real == r_real or out_real.startswith(r_real + os.sep):
        sys.exit("REFUSING TO RUN: --output-dir is inside a scanned root ...")
```

`realpath` on both sides means a symlinked output path cannot smuggle the report into the source tree.

Verified in both directions by the self-test:

```
[PASS] refuses --output-dir inside a scanned root         exit=1
[PASS] refused run created nothing inside root
```

---

## 5. Exclusions

Carried forward from `config/exclusions/exclusions.example.yaml`, recovered and cited in `docs/recovery/NAS_REUSABLE_SCRIPTS_AND_LOGIC.md` (PR #1).

### Directory names — tree skipped entirely

`@eaDir` · `#recycle` · `@tmp` · `@sharebin` · `@S2S` · `@sharesnap` · `.Snapshot` · `.snapshot` · `.git` · `node_modules`

### File names — counted as excluded, never as user material

`.DS_Store` · `Thumbs.db` · `desktop.ini` · `.apdisk` · `.VolumeIcon.icns` · any name beginning `._` (AppleDouble sidecar)

### The separation rule

Excluded material is accumulated in `excluded_system_material` on each root. It is **never** added to `totals`, `categories`, or `extensions`.

This matters most for `@eaDir`, Synology's per-directory thumbnail store. It is full of JPEGs. A census that counted them as user images would materially overstate the photo population and could send the Founder into a migration decision on fabricated numbers.

Proven by two self-test assertions:

```
[PASS] excluded system material counted separately   9 files / 19870 B (expected 9 / 19870)
[PASS] @eaDir thumbnails absent from image totals    image bytes 996 < @eaDir bytes 11000
```

The fixture deliberately makes `@eaDir` thumbnails *larger* than every real image combined, so contamination cannot hide inside a plausible total.

> **Operational caveat.** DSM hides `@eaDir` from SMB clients by default, so an SMB-mounted census will usually report zero excluded material. **That is a visibility limit, not proof of absence.** See `NAS_CENSUS_RUNBOOK.md` §8.1.

---

## 6. Symlink behaviour

**No symlink is ever traversed.** There is no code path that walks into one.

| Step | Mechanism |
| --- | --- |
| Detection | `entry.stat(follow_symlinks=False)` then `stat.S_ISLNK` |
| Recording | `os.readlink` for the raw target; `os.path.realpath` for the resolved target |
| Classification | `symlink_internal` (resolves inside the root), `symlink_external` (resolves outside), `symlink_broken` (does not resolve) |
| Traversal | **none** — the loop `continue`s immediately after recording |

`os.path.exists` is called once per symlink to distinguish broken from live. That is a `stat`, not a traversal — it does not enumerate or descend into the target.

A root that is *itself* a symlink is refused outright rather than resolved silently:

```
root is a symlink; refusing to traverse it. Pass the real path.
```

Both risks are covered by the self-test, measured against **unique markers** rather than grand totals — so an unrelated counting discrepancy can never masquerade as a symlink-traversal failure:

```
[PASS] external symlink not traversed                    .outsideonly (exists only beyond link_external) absent from 14 extensions
[PASS] internal symlink not traversed (no double count)  .dng count=1; link_internal -> photos/ would make it 2
```

The `.outsideonly` extension exists **only** beyond `link_external`, and `.dng` exists exactly once inside `photos/`. Either symlink being traversed changes one of those two numbers and nothing else.

Directory traversal uses an explicit stack rather than `os.walk`, so there is no `followlinks` parameter to get wrong, and deep trees cannot exhaust the recursion limit.

---

## 7. Permission and error handling

Policy inherited from the recovered config: `permission_error_policy: record_unresolved_do_not_fail_silently`.

| Condition | Behaviour |
| --- | --- |
| `PermissionError` on a directory | recorded as `permission_denied`, traversal continues |
| Other `OSError` on a directory | recorded as `unreadable_entry`, traversal continues |
| `OSError` on a single entry's `stat` | recorded as `unreadable_entry`, entry skipped |
| Unreadable symlink target | recorded as `unreadable_entry` |
| Root missing or unreadable | root marked `accessible: false` with the error; other roots still run |

**Nothing is skipped silently.** A run that could not read part of the tree says so, and the summary carries the count. A total is only as complete as its `permission_denied` count.

The script is designed to run **unprivileged**. Running as root would let it read areas a normal user cannot, producing totals that do not reflect what a later migration could actually access — and it removes the OS-level guarantee that the process cannot write to the NAS.

Exercised in the self-test by a `chmod 000` directory:

```
[PASS] permission denial recorded    count=1
```

---

## 8. Migration hazards recorded

Detected from metadata only, and reported so a later copy is not designed on false assumptions:

| Hazard | Why it threatens a migration |
| --- | --- |
| `symlink_external` | copying the link is not copying the data; following it silently widens scope |
| `symlink_broken` | a copy will fail or produce a dangling link |
| `hard_link_member` | naive copying inflates size and severs the link set (`OD-024`, unresolved) |
| `non_nfc_name` | macOS NFD vs NFC — identical names compare as different (`inventory-model.md:38`) |
| `case_collision` | two names differing only in case cannot coexist on case-insensitive macOS |
| `risky_characters` | `\\ : * ? " < > \|`, control characters, trailing space or dot — hostile to SMB and macOS |
| `long_component` / `long_path` | >255-byte names or >1024-byte paths fail on some targets |
| `deep_path` | deep nesting compounds path-length failures |
| `large_file` | needs its own transfer strategy and timeout budget |
| `zero_byte_file` | often truncation damage already present |
| `appledouble_sidecar` | `._Foo.jpg` shadowing `Foo.jpg` — metadata, not content |
| `special_file` | FIFOs, sockets, devices — cannot be copied as files |
| `permission_denied` / `unreadable_entry` | the totals are incomplete by exactly this much |

Each hazard reports an **exact** `count` and up to 200 samples, with `truncated: true` when the sample list was capped. Counts are never truncated — a capped sample list can never understate the problem.

---

## 9. Privacy

- **No file contents are read**, so no content can leak into the report.
- **Hostname is deliberately not recorded** (`run.hostname_recorded: false`). A private hostname is a Class A value under `docs/05-governance/path-policy.md`, forbidden everywhere without exemption.
- **No credentials are read, requested, or stored.** The script has no authentication code and no network capability.
- Paths do appear in the output — that is the point of a census. **Output therefore lives outside this repository**, per `NAS_CENSUS_RUNBOOK.md` §7.

### Class B compliance

`tools/` is a Class B runtime surface, which admits no exemption. The script embeds no literal live path — every root arrives via `argv`:

```
[PASS] census module embeds no literal live path   hits=[]
```

This is the same structural technique the historical `check_path_policy.py` used: an executable that must handle forbidden patterns should never contain one.

**This does not resolve BLT-B03.** The census *output* still contains literal live paths and remains a Class B generated artifact. That is precisely why the output must never be committed to this repository. The tooling is compliant; the output is kept out of scope by location.

---

## 10. What this tool deliberately does not do

Excluded by mission scope, not by oversight:

| Not done | Deferred to |
| --- | --- |
| Hashing | a later mission, after roots are classified |
| Duplicate detection | a later mission (and must not rely on SMB path identity) |
| Reading Python source | value/IP review, explicitly later |
| Content-based classification | not planned; extension-only is sufficient here |
| Assigning `LEGACY` / `KEEP_ACTIVE` / `SYSTEM` / `UNKNOWN` | **the Founder**, after reading the census |
| Creating `MIGRATED_LEGACY` | not authorized |
| Copying, moving, deleting | not authorized |

`classification.assigned` is always `null`. Asserted by the self-test:

```
[PASS] tool assigns no LEGACY/KEEP_ACTIVE classification
```

---

## 11. Filesystem case behaviour

Each root records a read-only probe:

```json
"filesystem": { "case_sensitivity": "case_sensitive", "probe_basis": "notes" }
```

The probe takes an existing entry whose name contains a letter, then `lstat`s the case-swapped name. Same inode means the filesystem folded the case; `FileNotFoundError` means it did not. **Nothing is created, modified, or removed** — it is two `lstat` calls against names that already exist or do not.

This matters for interpreting the `case_collision` hazard, which is only meaningful when the **source** is case-sensitive and the **destination** is not:

| Source | Destination | Consequence |
| --- | --- | --- |
| case-sensitive (NAS) | case-insensitive (macOS) | **`Photo.JPG` and `photo.jpg` cannot both land.** One overwrites the other |
| case-sensitive | case-sensitive | both survive |
| case-insensitive | anything | the pair cannot exist at source |

A Synology volume is normally case-sensitive and macOS normally is not, so this is a live migration hazard rather than a theoretical one.

## 12. Platform compatibility of the self-test

The fixture adapts to the filesystem it is built on, because some conditions **cannot exist** on some filesystems.

macOS (APFS and HFS+) is case-**insensitive** and case-preserving. A fixture containing both `Photo.JPG` and `photo.jpg` cannot exist there: the second write lands on the first file, which keeps the first name and takes the second content. Building it blindly silently removes one file and corrupts every downstream count — this is exactly the M001B preflight failure, diagnosed in §12.1.

Where the on-disk form of a condition cannot exist:

1. the fixture **omits** the impossible pair rather than creating a corrupted tree;
2. expectations are derived from the fixture **actually built**, never hardcoded;
3. the on-disk assertion is reported as a **platform skip** with its reason;
4. the underlying invariant is still tested — through `find_case_collisions`, the pure function the census itself uses.

`find_case_collisions(names)` takes a directory listing and returns colliding groups. It touches no filesystem, so the invariant is testable everywhere, including where the condition cannot be staged. Two assertions cover it on every platform: exact grouping, and NFC-normalisation before folding, so NFD and NFC spellings of one name are recognised as colliding.

`--assume-case-insensitive` forces the case-insensitive branch on any host, so the macOS code path can be exercised from a case-sensitive machine.

### 12.1 The M001B preflight failure

The Mac mini reported `23 passed, 6 failed, 1 skipped` against v1.0.0. All six failures had **one** root cause — the colliding pair collapsing into a single file:

| Symptom | Cause |
| --- | --- |
| file count 20, expected 21 | one file fewer on disk |
| bytes 8060, expected 8171 | delta of exactly **111** — `Photo.JPG`'s size |
| images 4, expected 5 | the collapsed file was an image |
| case collision not detected | the pair cannot coexist, so there was nothing to detect |
| external symlink not traversed | asserted `totals == expected`; failed on the byte delta, not on symlinks |
| internal symlink not traversed | asserted image count; failed on the image delta, not on symlinks |
| 50 entries hashed, not 51 | one file fewer |

The last two were **cascading failures of a weak assertion**, not real defects: both used a grand total as a proxy for symlink behaviour. They now measure unique markers instead (§6).

Reproduced by forcing the case-insensitive branch, which yields the Mac's exact figures — 20 files, 8060 bytes, 50 hashed entries — and passes.

## 13. Self-test summary

`python3 nas_census_selftest.py` — **33 required assertions, 0 failures** on a case-sensitive filesystem run unprivileged; **32 required, 0 failures** on macOS, where one assertion becomes a platform skip.

The runner separates three outcomes, so an absent optional dependency can never be mistaken for a safety failure:

```
REQUIRED : n passed, 0 failed
SKIPPED  : p platform (invariant covered elsewhere), o optional (not a safety result)
SELFTEST = FULL_PASS
```

`SELFTEST = FULL_PASS` means **zero required failures**. A missing `jsonschema` is an *optional* skip. A condition the host filesystem cannot represent is a *platform* skip, and every platform skip has a covering assertion that tests the same invariant by other means.

The two that matter most:

```
[PASS] no fixture file modified by the census    51 entries hashed before/after; changed=[]
[PASS] excluded system material counted separately
```

The first hashes every fixture entry with SHA-256 before and after the census, together with mode, size, and `mtime_ns`, and requires an empty diff. That is the direct experimental proof of the claim in §1 — the static analysis in §2–3 shows mutation is absent from the code, and this shows it is absent in behaviour.

Full results and the fixture description are in `NAS_CENSUS_RUNBOOK.md` §3.
