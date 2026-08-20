# NAS Census Runbook — 4O NAS-M001B

**Audience:** the Founder, running on the Mac mini.
**Mission:** produce a read-only census of the Synology NAS so shares can later be classified `LEGACY` / `KEEP_ACTIVE` / `SYSTEM` / `UNKNOWN`.

> **This runbook contains no live path, share name, or hostname.** `tools/` is a Class B runtime surface under `docs/05-governance/path-policy.md`, which admits no exemption. Wherever you see `<VOLUME_ROOT>` or `<SHARE_PATH>`, substitute your real path at the command line. The script takes every path as an argument and hardcodes none.

---

## 0. What this does and does not do

**Does:** counts files and directories, sums apparent bytes, tallies extensions, rolls up image/video/Markdown/CSV/JSON/Python, counts extensionless files, and records migration hazards — all from filesystem metadata.

**Does not:** read any file's contents, hash anything, look for duplicates, inspect Python source, follow any symlink, or classify any share. It also never copies, moves, renames, or deletes.

Runtime posture is asserted in the output itself (`tool.content_read: false`, `tool.hashing_performed: false`, `tool.symlinks_followed: false`) and proven in `NAS_CENSUS_SAFETY.md`.

---

## 1. Prerequisites

| Requirement | Check | If missing |
| --- | --- | --- |
| Python 3.8+ | `python3 --version` | `xcode-select --install`, or install from python.org |
| Read access to the shares | `ls <SHARE_PATH>` | Mount the share in Finder first |
| Free disk for output | a few MB | — |

**No third-party packages are needed.** The census uses only the standard library. (`jsonschema` is optional and only used by one self-test assertion.)

**Do not run as `root` or with `sudo`.** Running unprivileged is deliberate: it guarantees the process cannot write to the NAS even if something were wrong, and it lets genuine permission-denied areas be *recorded* rather than silently bypassed.

---

## 2. Get the tooling

```bash
mkdir -p ~/Desktop/Development/nas-foundation
cd ~/Desktop/Development/nas-foundation

git clone --branch claude/nas-prior-work-recovery-iel5vm \
  https://github.com/mikemiller1425-design/NAS-Intelligence-Platform.git nas-census-tooling

cd nas-census-tooling/tools/nas-census
```

Confirm the script identity before running it — the expected hash is in the handoff message and in §8:

```bash
shasum -a 256 NAS_READONLY_CENSUS.py
```

---

## 3. Self-test first — before touching the NAS

```bash
python3 nas_census_selftest.py
```

**On the Mac mini, expect exactly this:**

```
fixture filesystem: case-INsensitive  ·  platform=darwin
...
REQUIRED : 32 passed, 0 failed
SKIPPED  : 1 platform (invariant covered elsewhere), 1 optional (not a safety result)
SELFTEST = FULL_PASS
```

**The gate is the last line: `SELFTEST = FULL_PASS`**, which means zero *required* failures. Do not proceed to the NAS without it.

The two skips are expected on a stock Mac and are **not** safety failures:

| Skip | Kind | Why |
| --- | --- | --- |
| `case collision detected on disk` | platform | macOS is case-insensitive, so `Photo.JPG` and `photo.jpg` cannot coexist. The fixture omits the pair rather than silently collapsing it, and the invariant is covered by two pure-function assertions that run everywhere |
| `output conforms to NAS_CENSUS_OUTPUT_SCHEMA.json` | optional | `jsonschema` is not installed. Purely a documentation check; install it with `pip3 install jsonschema` if you want it to run |

On a case-sensitive filesystem (Linux) the first skip becomes a passing assertion and the count is `33 passed`.

The self-test builds a synthetic fixture in a temp directory, runs the census against it, and proves — among other things — that `@eaDir` thumbnails never contaminate image counts, that symlinks are recorded but not traversed, and that **no fixture file is modified**.

To exercise the macOS code path from a case-sensitive machine:

```bash
python3 nas_census_selftest.py --assume-case-insensitive
```

---

## 4. Mount the shares

In Finder: **Go → Connect to Server**, connect to the NAS, and mount the shares you want censused. They appear under `/Volumes/`.

```bash
ls /Volumes
```

**Prefer SMB over AFP.** AFP is deprecated and its metadata behaviour is worse.

---

## 5. Dry sanity run on a small local folder

Prove the command shape works before pointing it at the NAS:

```bash
python3 NAS_READONLY_CENSUS.py \
  --root ~/Downloads \
  --output-dir ~/Desktop/Development/nas-foundation/census/_sanity
```

Open the summary it writes. If that reads sensibly, continue.

---

## 6. Run the census

### Option A — census every mounted share at once (recommended)

`--scan-children-of` treats each immediate subdirectory as its own root:

```bash
caffeinate -i python3 NAS_READONLY_CENSUS.py \
  --scan-children-of /Volumes \
  --output-dir ~/Desktop/Development/nas-foundation/census
```

### Option B — name shares explicitly

```bash
caffeinate -i python3 NAS_READONLY_CENSUS.py \
  --root /Volumes/<SHARE_A> \
  --root /Volumes/<SHARE_B> \
  --output-dir ~/Desktop/Development/nas-foundation/census
```

`caffeinate -i` stops the Mac sleeping mid-scan. For a very long run, detach it:

```bash
nohup caffeinate -i python3 NAS_READONLY_CENSUS.py \
  --scan-children-of /Volumes \
  --output-dir ~/Desktop/Development/nas-foundation/census \
  > ~/Desktop/Development/nas-foundation/census/run.log 2>&1 &
```

### Useful options

| Option | Effect |
| --- | --- |
| `--measure-excluded` | Also size `@eaDir`/`#recycle` trees. Slower, but tells you how much space Synology thumbnails and recycle bins actually occupy. Totals stay in the separate excluded bucket regardless. |
| `--large-file-bytes 5368709120` | Flag files ≥ 5 GiB instead of the 1 GiB default |
| `--top-extensions 0` | List every extension rather than the top 40 |
| `--deep-path-depth 15` | Flag directories deeper than 15 |
| `--quiet` | Suppress per-share progress |

**Safe to interrupt.** Ctrl-C at any point leaves the NAS untouched; you simply get no report for that run.

**Safe to re-run.** Re-running overwrites only the two files in `--output-dir`.

### How long will it take?

Honestly: unknown until you try, because the file count is exactly what we don't know yet. It is one `lstat` per file over SMB, so throughput is latency-bound — expect roughly 500–3,000 files/second on wired gigabit. Start with a single small share to calibrate before scanning everything.

---

## 7. Output

Written to `--output-dir` — suggested `~/Desktop/Development/nas-foundation/census/`:

| File | Purpose |
| --- | --- |
| `<OUTPUT_DIR>/nas_census.json` | Machine-readable, conforms to `NAS_CENSUS_OUTPUT_SCHEMA.json` |
| `<OUTPUT_DIR>/nas_census_summary.md` | Human-readable summary — read this first |

**The output directory must never be inside a scanned root.** The script checks this and refuses to run otherwise, so the census can never write into the NAS source tree. It must also never be written into the historical NAS Intelligence Platform repository.

Send back `<OUTPUT_DIR>/nas_census_summary.md`, and `<OUTPUT_DIR>/nas_census.json` if you can.

---

## 8. Accuracy caveats — read before interpreting results

These are carried forward from the recovered prior work (PR #1) and matter for how much you trust the numbers.

1. **`@eaDir` is hidden over SMB.** DSM does not expose `@eaDir` to SMB clients by default, so an SMB-mounted census will likely report **zero** excluded thumbnail material even though it exists on the NAS. **Absence of `@eaDir` in the report is not evidence of its absence on disk.** To measure it, run the census over SSH on the NAS itself (§9).
2. **Hard links are unreliable over SMB.** `st_nlink` often reports 1, so `hard_link_member` will undercount.
3. **File identity is path-only over SMB.** Established in `docs/02-specification/file-identity-model.md:241,248`. This census does not depend on inode identity, but any *later* de-duplication must not either.
4. **Unicode normalization.** macOS presents NFD; the NAS stores what it was given. `non_nfc_name` counts are indicative, not authoritative, when measured through an SMB mount.
5. **Apparent bytes, not disk usage.** Totals are `st_size` sums. Sparse files, compression, and block overhead are not reflected.
6. **Case collisions are a real hazard here.** The NAS filesystem is normally case-sensitive; macOS normally is not. If a share holds both `Photo.JPG` and `photo.jpg`, **they cannot both survive a copy to the Mac.** Each root reports a read-only `filesystem.case_sensitivity` probe so you can tell which side is which; check the `case_collision` hazard before planning any copy.
7. **Permission-denied areas are recorded, never skipped silently.** Check `hazards.permission_denied` before treating any total as complete — this is the `record_unresolved_do_not_fail_silently` policy from the recovered exclusions config.

---

## 9. Optional — run on the NAS itself for higher accuracy

Running over SSH on the NAS sees the real filesystem: `@eaDir` becomes visible, `st_nlink` is meaningful, and there is no SMB latency.

```bash
# On the Mac mini — copy the script to the NAS:
scp NAS_READONLY_CENSUS.py <user>@<nas-host>:/tmp/

# Then, in an SSH session on the NAS:
python3 /tmp/NAS_READONLY_CENSUS.py \
  --scan-children-of <VOLUME_ROOT> \
  --output-dir /tmp/nas_census_out \
  --measure-excluded

# Back on the Mac mini — retrieve the results:
scp <user>@<nas-host>:/tmp/nas_census_out/* \
  ~/Desktop/Development/nas-foundation/census/
```

Requires SSH enabled in DSM and a Python 3 package installed. Write output to `/tmp` on the NAS, **never into a share**, and delete it afterwards.

If DSM has no Python 3 and you would rather not install one, stay with the Mac mini route and accept caveat 1.

---

## 10. After the run

**Do not classify shares yourself in the JSON.** `classification.assigned` is deliberately `null`; the tool never sets it. Deciding `LEGACY` / `KEEP_ACTIVE` / `SYSTEM` / `UNKNOWN` is the next mission, made with the census in front of you.

Nothing in this runbook authorizes creating `MIGRATED_LEGACY`, or copying, moving, or deleting anything.

---

## 11. Troubleshooting

| Symptom | Cause | Action |
| --- | --- | --- |
| `REFUSING TO RUN: --output-dir is inside a scanned root` | Output would land in the NAS tree | Point `--output-dir` at a local path |
| `FAIL: no roots` | Neither `--root` nor `--scan-children-of` given | Supply one |
| `root is a symlink; refusing to traverse it` | A `/Volumes` entry is a symlink | Pass the real path |
| Many `permission_denied` hazards | Share permissions, or running as the wrong user | Note it; totals for that subtree are incomplete |
| Very slow | SMB latency, one stat per file | Use `caffeinate` + `nohup`, or run on the NAS (§9) |
| `command not found: python3` | No Python 3 | `xcode-select --install` |
