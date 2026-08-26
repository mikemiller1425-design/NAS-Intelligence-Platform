# NAS Census Tooling — 4O NAS-M001B

Read-only census tooling for the Synology NAS. Produced under mission **NAS-M001B**, after the Founder approved `ROUTE_B`.

## M001A vs M001B

| | **M001A — historical recovery** | **M001B — census tooling preparation** |
| --- | --- | --- |
| Location | `docs/recovery/` | `tools/nas-census/` (this directory) |
| Question | "What prior NAS work already exists?" | "What is actually on the NAS, and roughly where?" |
| Output | Six recovery documents | A runnable read-only census package |
| NAS contact | None | **None yet** — the script is prepared here and executed by the Founder on the Mac mini |
| Status | Complete | Prepared and self-tested; awaiting local execution |

M001A is evidence about the past. M001B is a tool for measuring the present. Neither modifies the NAS.

## Relationship to the historical platform

The NAS Intelligence Platform in this repository is a **`PAUSED_ANCESTOR`**. It does not govern this mission. It is used here only as a source of proven exclusions and hazards — chiefly `config/exclusions/exclusions.example.yaml`, recovered in PR #1.

This tooling does **not** reopen the G3/G4 build ladder, and it is not governed by that gate model.

## Contents

| File | Purpose |
| --- | --- |
| `NAS_READONLY_CENSUS.py` | The census. Standard library only, read-only by construction |
| `nas_census_selftest.py` | Filesystem-aware self-test against a synthetic fixture (33 required assertions) |
| `NAS_CENSUS_RUNBOOK.md` | Exact Mac mini execution instructions |
| `NAS_CENSUS_OUTPUT_SCHEMA.json` | JSON Schema for `<OUTPUT_DIR>/nas_census.json` |
| `NAS_CENSUS_SAFETY.md` | Exclusions, symlink and permission behaviour, and the read-only proof |

## Quick start

```bash
python3 nas_census_selftest.py      # gate: SELFTEST = FULL_PASS
```

On macOS expect `REQUIRED : 32 passed, 0 failed` with one platform skip and one optional skip. On Linux, `33 passed`. The gate is `SELFTEST = FULL_PASS` — zero *required* failures.

Then follow `NAS_CENSUS_RUNBOOK.md`. Do not run as root.

## Scope boundary

This tooling counts and measures. It does **not** classify shares, create `MIGRATED_LEGACY`, hash, de-duplicate, read file contents, or move anything. `LEGACY` / `KEEP_ACTIVE` / `SYSTEM` / `UNKNOWN` is the Founder's decision, made after reading the census.
