# NAS Observed Anomalies

Observations about the live NAS recorded during 4O NAS-M001 work, preserved for later investigation.

**Nothing here has been verified, acted on, or changed.** These are operator observations noted in passing, not census findings — no census has been run against the NAS. No quota, share, or NAS configuration has been modified.

---

## OBS-001 — `50_MEDIA` reports full at ~10 GiB while other shares expose the ~14 TiB pool

| Field | Value |
| --- | --- |
| Observed | 2026-08-20, during M001B preflight |
| Observed by | Founder, via mounted SMB shares on the Mac mini |
| Status | **Unverified — recorded only** |
| Action taken | **None.** No quota or NAS configuration was modified |

### Observation

`50_MEDIA` reports approximately:

- **~10 GiB total**
- **~10 GiB used**
- **~20 MiB available**
- **100% full**

Most other NAS shares expose the common **~14 TiB** pool.

### Why it is worth keeping

A share reporting a small private capacity while its siblings report the volume pool is the signature of a **per-share quota**, though several other explanations fit equally well and none has been checked:

- a DSM shared-folder quota set on that share;
- a separate volume or storage pool backing that share;
- an SMB client reporting a quota-derived figure rather than pool free space;
- an encrypted or specially-configured share reporting differently.

**Which of these is true is unknown.** Determining it requires looking at DSM, which is outside M001B's read-only census scope.

### Why it matters later, not now

For the **census** it is close to irrelevant: the census only reads, and a full share is still fully readable. Counts and byte totals from `50_MEDIA` will be valid.

For any **later migration** it matters a great deal:

- a share at ~20 MiB free **cannot be a copy destination**;
- if the cap is a quota, apparent-byte totals for that share may not reflect what can be moved into or out of it;
- if it is a separate volume, cross-volume copies behave differently from same-volume moves.

### Follow-up when the time comes

1. Confirm in DSM whether a shared-folder quota exists on `50_MEDIA`, and whether it sits on a different volume or pool.
2. Compare the census's apparent-byte total for `50_MEDIA` against what DSM reports as used.
3. Record the answer here before `50_MEDIA` is used as a source or destination in any migration plan.

**Do not modify the quota or any NAS configuration to investigate this.** Reading DSM's own reporting is sufficient.


---

## OBS-002 — The census "excluded/system" bucket may contain evidence, not junk

| Field | Value |
| --- | --- |
| Observed | 2026-08-20, during the M001C census of `00_MIGRATION_CONTROL` |
| Status | **Unverified — recorded only** |
| Action taken | **None.** Nothing was read, moved, or deleted |

### Observation

The M001C census reported **1,683 excluded/system files totalling 277.9 MiB** — an average of ~169 KiB per file. That average is **too large for thumbnail caches alone** and is consistent with `.git` object stores.

The census excludes `.git` and `node_modules` alongside `@eaDir`, `#recycle`, `@tmp` and `@sharebin`. That is correct for measuring *user content*, but it means the excluded bucket on a **tooling** share can contain version-control history rather than disposable cache.

### Why it matters

M001A established that the Founder's local `Development` folder could not be reached from the remote environment, so prior NAS work was recovered only from the Git-hosted ancestor. **If `.git` repositories exist on NAS shares, they may hold prior work history that M001A never saw** — which is evidence, not junk.

### Follow-up

1. Read `excluded_system_material.directory_names_encountered` and `file_names_encountered` in the existing M001C census JSON. **This requires no new scan** — the census already recorded it.
2. If `.git` appears, treat that material as a potential M001A evidence source rather than as cache.
3. Carry this caution into every future share census.

**Do not delete or quarantine anything in the excluded bucket on the strength of its label.**
