# M001C — Census Result: `00_MIGRATION_CONTROL`

Durable evidence record of the **first real read-only NAS census**.

**Documentary record only.** No file was copied, moved, renamed, deleted, hashed, de-duplicated, or classified. No file contents were read.

---

## 1. Run identity

| Field | Value |
| --- | --- |
| Authorization | M001C — `M001C_FIRST_SHARE_CENSUS_AUTHORIZATION.md` |
| Share | `00_MIGRATION_CONTROL` |
| Mount scanned | `/Volumes/00_MIGRATION_CONTROL` |
| Tooling | `NAS_READONLY_CENSUS.py` v1.1.0 at commit `691dd5a` |
| Executed by | Founder, locally on the Mac mini, unprivileged |
| Outcome | **Completed successfully** |

### Authorization compliance

| Authorized constraint | Observed |
| --- | --- |
| One share only | One share scanned |
| Read-only | No mutation occurred |
| No file-content reading | None |
| No hashing of NAS files | None |
| No symlink traversal | None |
| Output outside the NAS | Written under the agreed census root |

**M001C was executed within scope.** Nothing outside the authorization was performed.

---

## 2. Observed figures

| Metric | Value |
| --- | --- |
| User files | **2,239** |
| Directories | **269** |
| Apparent user bytes | **3.1 GiB** |
| Excluded / system files | **1,683** |
| Excluded / system bytes | **277.9 MiB** |
| Python-category files | **1,977** |
| `.py` | 988 |
| `.pyc` | 989 |
| `.db` | 15 (≈ 3.0 GiB) |
| `.csv` | 80 (110.3 MiB) |
| `.json` | 1 |
| External symlinks | 4 |
| Zero-byte files | 29 |
| Permission-denied | **none reported** |

Images reported: **0**. Videos reported: **0**.

### Internal consistency

Checked before acceptance; the figures reconcile.

| Check | Result |
| --- | --- |
| `.py` 988 + `.pyc` 989 = 1,977 | **matches** the reported Python-category total exactly — no other Python-family extension is present |
| `.db` share of bytes | 96.8% of user bytes |
| `.db` + `.csv` | 100.2% of user bytes — i.e. **effectively all of them**, the overshoot being rounding in the source figures |
| Named extensions | 2,073 of 2,239 files; 166 (7.4%) fall in extensions not itemised above |

The exact per-extension byte figures are in `<OUTPUT_DIR>/nas_census.json`; the rounded summary cannot resolve the small remainder.

---

## 3. What the numbers say

1. **The file population is overwhelmingly Python.** 1,977 of 2,239 files — **88.3%** — are Python-category.
2. **The byte population is almost entirely databases.** 15 `.db` files hold ~96.8% of user bytes. The 2,224 non-database files share a remainder too small to resolve at this precision.
3. **Half the Python population is derived bytecode.** 989 of 1,977 are `.pyc` — compiled artifacts with no independent IP value. Any later Python value/IP review is therefore a **~988-file** problem, not a ~1,977-file one.
4. **`.pyc` exceeds `.py` by one.** At least one orphaned bytecode file whose source is gone or renamed. Minor, but a stale-build-artifact indicator.
5. **No personal media at all.** Zero images, zero videos.
6. **The totals are complete.** No permission-denied condition was recorded, so no subtree was silently skipped.

---

## 4. Provisional disposition — NOT a classification

| Field | Value |
| --- | --- |
| Candidate disposition | **`KEEP_ACTIVE_OR_ARCHAEOLOGY`** |
| Migration role | **`NOT_CURRENT_LEGACY_MIGRATION_SOURCE`** |
| Status | **Provisional — pending evidence review** |
| Permanent classification | **NOT assigned** |

The census tool itself assigns nothing: `classification.assigned` remains `null`. This disposition is the Founder's provisional reading, recorded here as evidence, and is explicitly **not** a `LEGACY` / `KEEP_ACTIVE` / `SYSTEM` / `UNKNOWN` decision.

**Supporting evidence:** 88.3% Python by count, ~96.8% database by bytes, zero images, zero videos. That is the profile of an operational tooling and data-processing area, not of accumulated personal legacy content.

**What would change this reading:** evidence that the `.db` files or the 166 unitemised files hold user content rather than operational state. Determining that requires reading contents, which is **not authorized** and is deliberately deferred.

---

## 5. Safety concerns revealed by M001C

These are findings for later planning. **None requires action now, and none authorizes any.**

### SC-1 — 15 database files, ~3.0 GiB — copy hazard

A database is not a safe file to copy naively. If any of these are live SQLite, the `-wal` and `-shm` sidecars carry committed state; copying the `.db` alone, or copying while it is being written, yields **silent corruption** that a byte-count check will not detect.

Any later migration touching these must quiesce the writer or use a snapshot, and must carry sidecar files. They also concentrate ~96.8% of this share's bytes into 15 objects, so they dominate any transfer estimate.

### SC-2 — the excluded bucket may hold evidence, not junk

1,683 excluded files at ~169 KiB average. That average is **too large for thumbnail caches alone** and is consistent with `.git` object stores.

The census excludes `.git` and `node_modules` by design — correct for measuring user content, but it means **the excluded bucket on a tooling share may contain version-control history**. Given M001A established that the Founder's local prior work could not be reached from the remote environment, **`.git` repositories on this share could hold prior work history that M001A never saw.**

> **Do not treat 277.9 MiB of "excluded/system" material as deletable.** Confirm what it actually is first — `excluded_system_material.directory_names_encountered` and `file_names_encountered` in `<OUTPUT_DIR>/nas_census.json` already name it, with no new scan required.

### SC-3 — 4 external symlinks

These resolve outside the scanned root and were recorded but never traversed. A later migration would either break them or silently redirect them somewhere unintended. Their targets are already captured in the `symlink_external` hazard samples in `<OUTPUT_DIR>/nas_census.json` — **review them from the existing output; no new scan is needed.**

### SC-4 — 29 zero-byte files

Zero-byte files are as often truncation damage as they are intentional placeholders. Do not assume they are inert.

### SC-5 — excluded material was visible here

The excluded count is non-zero, which is worth noting because `@eaDir` is normally hidden from SMB clients. Either some Synology system material is visible over this mount, or the excluded files are macOS/developer artifacts (`.DS_Store`, `._*`, `.git`, `node_modules`). The per-name breakdown in the JSON distinguishes these. **This does not change the earlier caution:** on other shares, an excluded count of zero still will not prove `@eaDir` is absent.

---

## 6. What this census does NOT establish

- It says nothing about any **other share**.
- It does not resolve `OD-001` — fifteen intended share names remain unconfirmed.
- It does not identify where the **legacy material** to be consolidated actually lives.
- It reveals nothing about the **contents** of any Python file or database.
- It assigns **no permanent classification**.
