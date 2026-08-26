# M001D — Second-Share Census Authorization

**Authorizes exactly one thing:** a read-only census of `80_ARCHIVE`, executed locally on the Mac mini by the Founder.

**Documentary record only.** Nothing here executes. The remote environment has no NAS access and will not run this.

---

## 1. Authorization

| Field | Value |
| --- | --- |
| ID | **M001D** |
| Granted by | Founder — "authorize M001D for 80_ARCHIVE", 2026-08-21 |
| Predicate | `NAS_M001D = NEXT_SHARE_AUTHORIZATION_READY` (WAVE-002 terminal result) |
| Share | **`80_ARCHIVE`** |
| Mount path | `/Volumes/80_ARCHIVE` |
| Tooling | `NAS_READONLY_CENSUS.py` v1.1.0 at commit `691dd5a`, unmodified |
| Executed by | Founder, locally on the Mac mini, **unprivileged** |
| Existence | **Unconfirmed** — *intended* structure only; the pre-check confirms the mount |

### Scope — permitted

**One read-only metadata census of `/Volumes/80_ARCHIVE` and its subtree.** Nothing else.

### Scope — NOT authorized

Any other share · reading the contents of any file · migration · copying · moving · renaming · deletion · deduplication · classification as `LEGACY` / `KEEP_ACTIVE` / `SYSTEM` / `UNKNOWN` · hashing ordinary NAS files · NAS configuration changes, including quotas.

Most are structurally impossible in the tooling rather than merely forbidden: it never opens a scanned file, holds no copy/move/rename/delete call, performs no duplicate analysis, and always emits `classification.assigned: null`.

**Scope is bounded by `--root`.** The command names one share and deliberately does not use `--scan-children-of`, which would enumerate every mounted share.

---

## 2. Pre-run checks

All read-only.

```bash
cd ~/Desktop/Development/nas-foundation/nas-census-tooling/tools/nas-census

# 1. Tooling identity must match the qualified candidate.
shasum -a 256 NAS_READONLY_CENSUS.py
# expect: 1823748add9270cbae26313843f0e58827cb0d89a26a2dae7dbc77febd3f2cdb

# 2. Confirm 80_ARCHIVE is actually mounted (existence unconfirmed).
ls -la /Volumes/

# 3. Confirm you are NOT root.
id -u          # expect a non-zero value
```

**Do not use `sudo`.** Unprivileged execution is deliberate: the OS then guarantees the process cannot write to the NAS, and real permission-denied areas get recorded rather than silently bypassed.

Stop if the hash differs — the M001B preflight evidence would not apply to that file.

---

## 3. The authorized command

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

| Argument | Why |
| --- | --- |
| `--root /Volumes/80_ARCHIVE` | Scopes the run to **exactly one share** |
| `--output-dir …/census/80_ARCHIVE` | Outside the NAS; **per-share subdirectory** so it cannot overwrite the M001C output — the census always writes the same two filenames |
| `--top-extensions 0` | Every extension, not the top 40 |
| `--measure-excluded` | Also size `@eaDir` / `#recycle`; read-only, and excluded material stays in its own bucket |
| `caffeinate -i` | A cold archive may be orders of magnitude larger than the 2,239-file control share; the Mac must not sleep mid-scan |

**Runtime is unknown and may be long** — one `lstat` per file over SMB, roughly 500–3,000 files/second. Ctrl-C is safe at any point: it leaves the NAS untouched and simply produces no report.

---

## 4. Expected output

Written to `~/Desktop/Development/nas-foundation/census/80_ARCHIVE/`:

| File | Purpose |
| --- | --- |
| `<OUTPUT_DIR>/nas_census.json` | Machine-readable, conforming to `NAS_CENSUS_OUTPUT_SCHEMA.json` |
| `<OUTPUT_DIR>/nas_census_summary.md` | Human-readable — read this first |

Output is **outside the NAS**. The script refuses to start if `--output-dir` resolves inside a scanned root, so it cannot write into the share even by mistake.

**Send back:** `<OUTPUT_DIR>/nas_census_summary.md`, and `<OUTPUT_DIR>/nas_census.json` if convenient.

---

## 5. Interpretation cautions

Carried forward and reconfirmed by M001C.

1. **`@eaDir` is hidden over SMB** — the excluded bucket may read low or zero. Absence in the report is **not** proof of absence on disk.
2. **Hard links are unreliable over SMB** — `st_nlink` often reports 1, so `hard_link_member` undercounts.
3. **Apparent bytes, not disk usage** — totals are `st_size` sums.
4. **Check `hazards.permission_denied` first.** M001C reported none; an archive share with tighter permissions may not be so clean, and a total is only as complete as that count.
5. **`case_collision` matters here.** A cold archive is a likely home for near-duplicate names differing only in case, which cannot both survive a copy to macOS.
6. **Expect `large_file` hits.** The 1 GiB default threshold will fire often on an archive; that is informational, not a fault.

---

## 6. Boundaries this authorization does not move

- `LEGACY_SCOPE` remains **`UNBOUND_PENDING_CENSUS`**. Authorizing this census does not define which roots are legacy.
- `00_MIGRATION_CONTROL` keeps its **provisional** disposition (`KEEP_ACTIVE_OR_ARCHAEOLOGY`, `NOT_CURRENT_LEGACY_MIGRATION_SOURCE`). Unchanged.
- `OBS-001` (`50_MEDIA`) remains **observation-only**, out of scope here.
- `OBS-002` remains open and is settleable from the **existing** M001C JSON with no new scan.
- The historical NAS Intelligence Platform remains a **`PAUSED_ANCESTOR`**.

---

## 7. State

```
4O_STATE = WAITING_SECOND_SHARE_CENSUS_EXECUTION
```
