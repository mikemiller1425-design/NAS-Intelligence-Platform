# M001C — First-Share Census Authorization

**Authorizes exactly one thing:** a read-only census of a single mounted share, executed locally on the Mac mini by the Founder.

**Documentary record only.** Nothing here executes. The remote Claude environment has no NAS access and will not run this.

---

## 1. Authorization

| Field | Value |
| --- | --- |
| ID | **M001C** |
| Granted by | Founder / Jarvis |
| Predicate | `M001B_MACOS_PREFLIGHT = PASS` — see `M001B_MACOS_PREFLIGHT_EVIDENCE.md` |
| `FIRST_SHARE` | **`00_MIGRATION_CONTROL`** |
| Mount path | `/Volumes/00_MIGRATION_CONTROL` |
| Tooling | `NAS_READONLY_CENSUS.py` v1.1.0 at commit `691dd5a`, unmodified |
| Executed by | Founder, locally on the Mac mini, **unprivileged** |
| Executed from | **Not** the remote Claude environment |

### Scope — what is permitted

**One read-only metadata census of `/Volumes/00_MIGRATION_CONTROL` and its subtree.** Nothing else.

### Scope — what is NOT authorized

Explicitly excluded. None of the following is permitted under M001C:

| Not authorized |
| --- |
| Any other share |
| Reading the contents of any file |
| Migration of any kind |
| Copying |
| Moving |
| Renaming |
| Deletion |
| Deduplication |
| Classification as `LEGACY` / `KEEP_ACTIVE` / `SYSTEM` / `UNKNOWN` |
| Hashing ordinary NAS files |
| NAS configuration changes, including quotas |

The tooling enforces most of these structurally rather than by policy: it never opens a scanned file (so contents cannot be read or hashed), contains no copy/move/rename/delete call, performs no duplicate analysis, and always emits `classification.assigned: null`. See `NAS_CENSUS_SAFETY.md`.

**Scope is limited by the `--root` argument.** The command below names one share. It does not use `--scan-children-of`, which would enumerate every mounted share.

---

## 2. Pre-run checks

Run these first. Each is read-only.

```bash
cd ~/Desktop/Development/nas-foundation/nas-census-tooling/tools/nas-census

# 1. Tooling identity must match the authorized commit.
shasum -a 256 NAS_READONLY_CENSUS.py
# expect: 1823748add9270cbae26313843f0e58827cb0d89a26a2dae7dbc77febd3f2cdb

# 2. Confirm the intended share is mounted, and see what else is.
ls -la /Volumes/

# 3. Confirm you are NOT root.
id -u          # expect a non-zero value
```

**Do not use `sudo`.** Running unprivileged is deliberate: the OS itself then guarantees the process cannot write to the NAS, and genuine permission-denied areas are recorded rather than silently bypassed.

If the hash in check 1 differs, stop — the preflight evidence does not apply to that file.

---

## 3. The authorized command

```bash
cd ~/Desktop/Development/nas-foundation/nas-census-tooling/tools/nas-census

python3 NAS_READONLY_CENSUS.py \
  --root /Volumes/00_MIGRATION_CONTROL \
  --output-dir ~/Desktop/Development/nas-foundation/census/00_MIGRATION_CONTROL \
  --top-extensions 0 \
  --measure-excluded
```

That is the whole operation. It reads metadata and writes two report files.

### Why each argument

| Argument | Why |
| --- | --- |
| `--root /Volumes/00_MIGRATION_CONTROL` | Scopes the run to **exactly one share**. Repeating `--root` or using `--scan-children-of` would exceed M001C |
| `--output-dir …/census/00_MIGRATION_CONTROL` | Outside the NAS, under the agreed census root. **Per-share subdirectory** so a later share cannot overwrite this one — the census always writes the same two filenames |
| `--top-extensions 0` | List every extension rather than the top 40. A control share should be small enough to show in full |
| `--measure-excluded` | Also size `@eaDir` / `#recycle` trees. Read-only; excluded material stays in its own bucket and never joins the user totals |

If the run turns out to be slow, prefix it with `caffeinate -i` to stop the Mac sleeping. Ctrl-C at any point is safe — it leaves the NAS untouched and simply produces no report.

---

## 4. Expected output

Written to `~/Desktop/Development/nas-foundation/census/00_MIGRATION_CONTROL/`:

| File | Purpose |
| --- | --- |
| `<OUTPUT_DIR>/nas_census.json` | Machine-readable, conforming to `NAS_CENSUS_OUTPUT_SCHEMA.json` |
| `<OUTPUT_DIR>/nas_census_summary.md` | Human-readable — read this first |

The output directory is **outside the NAS**, as required. The script refuses to start if `--output-dir` resolves inside a scanned root, so it cannot write into the share even by mistake.

Progress prints to stderr and looks roughly like:

```
[census] 00_MIGRATION_CONTROL …
[census] 00_MIGRATION_CONTROL: N files, X MiB
[census] done — N user files, X MiB across 1/1 roots
```

### Send back

`<OUTPUT_DIR>/nas_census_summary.md`, and `<OUTPUT_DIR>/nas_census.json` if convenient.

---

## 5. Reading the result — cautions

Carried forward from the recovered prior work. These affect interpretation, not safety.

1. **`@eaDir` is hidden over SMB.** DSM does not expose it to SMB clients by default, so the excluded-material bucket will likely read zero even though thumbnails exist on the NAS. **Absence in the report is not proof of absence on disk.**
2. **Hard links are unreliable over SMB** — `st_nlink` often reports 1, so `hard_link_member` undercounts.
3. **Apparent bytes, not disk usage** — totals are `st_size` sums; sparse files, compression and block overhead are not reflected.
4. **Check `hazards.permission_denied` before treating any total as complete.**
5. **`filesystem.case_sensitivity`** reports what the probe found through the SMB mount, which may differ from the NAS's own filesystem behaviour.

---

## 6. Observation, not classification

`00_MIGRATION_CONTROL` appears in `docs/02-specification/taxonomy-model.md` as **intended** structure, never confirmed live. Its presence under `/Volumes` is the first direct evidence that a share by that name exists.

**This is an observation only.** M001C does not resolve `OD-001` (exact share roots in and out of scope), does not confirm the remaining fifteen intended share names, and does not classify this share as `LEGACY`, `KEEP_ACTIVE`, `SYSTEM`, or `UNKNOWN`. Classification is a separate decision, made after the census is read.

Related: `docs/observations/NAS_OBSERVED_ANOMALIES.md` records `OBS-001` (the `50_MEDIA` capacity anomaly), which remains observation-only and is **out of scope** for M001C.

---

## 7. State

On completion of the run, the next admissible input is the census output.

```
4O_STATE = WAITING_FIRST_SHARE_CENSUS_EXECUTION
```
