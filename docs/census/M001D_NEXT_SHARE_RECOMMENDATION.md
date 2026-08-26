# M001D — Next-Share Recommendation

**Recommendation only. This authorizes nothing and nothing here has been executed.**

The command below is prepared for review. It must not run until the Founder authorizes M001D explicitly.

---

## 1. Recommendation

| Field | Value |
| --- | --- |
| **Recommended next share** | **`80_ARCHIVE`** |
| Mount path | `/Volumes/80_ARCHIVE` |
| Status | **Not authorized** — recommendation pending Founder decision |
| Existence | **Unconfirmed.** Listed as *intended* structure only; confirm it is mounted before running |

## 2. Why `80_ARCHIVE`

The goal is to find the **legacy material** to consolidate into a format-grouped legacy root. M001C established where it is *not* — `00_MIGRATION_CONTROL` is tooling and databases, with zero images and zero videos.

| Criterion | Assessment |
| --- | --- |
| Name semantics | `80_ARCHIVE` is described as **cold archive** in `docs/02-specification/taxonomy-model.md`. Of every intended share name, this is the most direct match for "legacy" |
| Sensitivity | **Not** marked sensitive — unlike `01_PRIVATE_VAULT`, `02_FAMILY_VAULT`, `03_INTEL_VAULT`, `60_BUSINESS`, `70_PERSONAL` |
| Not a system share | Unlike `homes`, `photo`, `05_BACKUPS` |
| Hypothesis value | Directly tests "the legacy material lives in the archive share." A **negative** result is nearly as informative as a positive one — it eliminates the single most likely candidate |
| Expected content | A cold archive should contain exactly the mix the target structure is built for: images, videos, documents, CSV, JSON, and stray Python |

### Shares deliberately not recommended

| Share | Why not now |
| --- | --- |
| `01_PRIVATE_VAULT`, `02_FAMILY_VAULT`, `03_INTEL_VAULT`, `60_BUSINESS`, `70_PERSONAL` | Marked **sensitive**; the Founder asked to prefer data/library shares. Defer |
| `homes`, `photo`, `05_BACKUPS` | System/service-managed. `05_BACKUPS` is explicitly *not* a classification target |
| `10_CORE` | "Core durable library content" reads as **current**, not legacy |
| `30_DRONE`, `40_MAKERLAB` | Narrow subject shares — informative later, low value for locating the bulk |
| `04_DATA_VAULT` | Structured data; would inform the CSV/JSON buckets but not the dominant image/video question |

### The one genuine alternative

**`50_MEDIA`** is the runner-up, and the case for it is real: it is the general media library, so it speaks directly to the largest intended buckets (`MEDIA/IMAGES`, `MEDIA/VIDEOS`), and at ~10 GiB it would be **fast**. Scanning it would also gather read-only evidence on `OBS-001` (see `docs/observations/NAS_OBSERVED_ANOMALIES.md`).

I still recommend `80_ARCHIVE` first, because `50_MEDIA`'s ~10 GiB apparent ceiling means it is **too small to hold the bulk** of a legacy corpus — it will characterise a slice, not locate the mass. If the Founder would rather resolve `OBS-001` sooner, `50_MEDIA` is the better pick and the cost is one quick scan.

---

## 3. Prepared command — NOT authorized

### Pre-run checks

```bash
cd ~/Desktop/Development/nas-foundation/nas-census-tooling/tools/nas-census

# 1. Tooling identity must still match the qualified candidate.
shasum -a 256 NAS_READONLY_CENSUS.py
# expect: 1823748add9270cbae26313843f0e58827cb0d89a26a2dae7dbc77febd3f2cdb

# 2. Confirm the share is actually mounted (its existence is unconfirmed).
ls -la /Volumes/

# 3. Confirm you are NOT root.
id -u          # expect a non-zero value
```

### The command

```bash
cd ~/Desktop/Development/nas-foundation/nas-census-tooling/tools/nas-census

caffeinate -i python3 NAS_READONLY_CENSUS.py \
  --root /Volumes/80_ARCHIVE \
  --output-dir ~/Desktop/Development/nas-foundation/census/80_ARCHIVE \
  --top-extensions 0 \
  --measure-excluded
```

If it proves long-running, detach it:

```bash
nohup caffeinate -i python3 NAS_READONLY_CENSUS.py \
  --root /Volumes/80_ARCHIVE \
  --output-dir ~/Desktop/Development/nas-foundation/census/80_ARCHIVE \
  --top-extensions 0 --measure-excluded \
  > ~/Desktop/Development/nas-foundation/census/80_ARCHIVE_run.log 2>&1 &
```

### Differences from the M001C command

| Change | Reason |
| --- | --- |
| `caffeinate -i` promoted into the main command | `00_MIGRATION_CONTROL` was small (2,239 files). A cold archive on a ~14 TiB pool could be **orders of magnitude larger**, and the Mac must not sleep mid-scan |
| `nohup` variant offered | Same reason — the run may outlast a terminal session |
| Per-share output subdirectory | Unchanged practice: the census always writes the same two filenames, so each share needs its own directory |

Everything else is identical. Single `--root`, so exactly one share is scanned.

### Expected runtime

**Unknown, and possibly long.** One `lstat` per file over SMB, latency-bound — roughly 500–3,000 files/second. `00_MIGRATION_CONTROL`'s 2,239 files were near-instant; an archive share holding millions of files could take hours. Ctrl-C is safe at any point and leaves the NAS untouched.

---

## 4. Scope this would carry

If authorized, M001D would permit **only** a read-only census of `/Volumes/80_ARCHIVE`. It would **not** authorize any other share, file-content reading, hashing of NAS files, migration, copying, moving, renaming, deletion, deduplication, classification, or NAS configuration changes — the same envelope as M001C.

---

## 5. State

```
4O_STATE = WAITING_NEXT_SHARE_AUTHORIZATION
```

---

## Outcome

**Authorized as M001D on 2026-08-21** by the Founder ("authorize M001D for 80_ARCHIVE"). The recommendation above is preserved unchanged as the basis for that decision; the authorization itself is recorded in `M001D_SECOND_SHARE_CENSUS_AUTHORIZATION.md`.
