# NAS Current Known vs Unknown

**The decision document.** What is established, what is not, and what the smallest next action is.

---

## 1. KNOWN — established and trustworthy

| # | Fact | Source |
| --- | --- | --- |
| K1 | The target is a Synology NAS; `/volume1` is the volume root | `docs/05-governance/path-policy.md:63` |
| K2 | 16 share names are **intended** structure | `docs/02-specification/taxonomy-model.md:78` |
| K3 | Five shares are marked sensitive: `01_PRIVATE_VAULT`, `02_FAMILY_VAULT`, `03_INTEL_VAULT`, `60_BUSINESS`, `70_PERSONAL` | `taxonomy-model.md` |
| K4 | Operating model: Synology = storage authority, Mac mini = primary worker, Raspberry Pi = monitor only | `ADR-007`, `ADR-008`, `docs/00-intent/role-charter.md` |
| K5 | Synology system folders to exclude: `@eaDir`, `#recycle`, `@tmp`, `@sharebin` | `config/exclusions/exclusions.example.yaml` |
| K6 | Network adapters cannot establish authoritative file identity — advisory at best | `docs/02-specification/file-identity-model.md:241,248` |
| K7 | macOS↔Synology Unicode normalization (`nfc_form`) is a live hazard | `docs/02-specification/inventory-model.md:38` |
| K8 | Only gates G1 and G2 have ever been granted | `docs/05-governance/authorization-ledger.md` |
| K9 | **No NAS file has been read, copied, moved, or deleted by any prior session** | `authorization-ledger.md`, `README.md:28` |
| K10 | Safety doctrine: read-only first, copy-before-delete, dry-run default, human approval, quarantine-not-delete | `ADR-001`, `-002`, `-009`, `-003`, `-011` |
| K11 | 24 operator decisions and 30 planning findings remain open | `open-decisions.md`, `docs/proposals/planning-findings/INVENTORY.md` |
| K12 | The Founder's format-grouped structure has **zero precedent** in prior work | Repo-wide grep: 0 matches for `MIGRATED_LEGACY`, `PYTHON_QUARANTINE`, `OTHER_REVIEW` |

---

## 2. UNKNOWN — never established

Everything about the actual contents of the NAS.

| # | Unknown | Why it matters now |
| --- | --- | --- |
| U1 | **Which shares actually exist** — the 16 names are intent, never confirmed | `OD-001`, BLOCKER. Cannot target what is unconfirmed |
| U2 | **How many files exist** — no count of any kind, anywhere | Cannot scope, schedule, or size the job |
| U3 | **Total bytes / free space** | Cannot know whether a copy-based consolidation even fits |
| U4 | **File-format distribution** | **This is precisely what the current goal needs and it does not exist** |
| U5 | **How many Python files exist, and where** | `PYTHON_QUARANTINE/` cannot be sized |
| U6 | **Duplicate volume** | `duplicate-model.md` is design only, zero results |
| U7 | **What "legacy" means in path terms** — which roots are legacy vs current | Undefined in all recovered material |
| U8 | **Directory depth, path lengths, illegal characters** | Copy failures cluster here |
| U9 | **Symlinks and hard links present** | `OD-024` unresolved; sweeps loop or duplicate |
| U10 | **Access method actually available** (SMB / NFS / SSH / local) | `OD-016`, unresolved. Determines identity confidence (K6) |
| U11 | **Snapshot / recovery coverage** | `OD-006`. Determines whether a mistake is recoverable |
| U12 | **Whether local `Development` holds a prior inventory** | **Unsearched — the requested path is unreachable from this container** |

---

## 3. STALE or CONTRADICTORY — do not rely on

| # | Item | Problem |
| --- | --- | --- |
| S1 | The 16 intended shares (K2) | Marked "not confirmed live structure." May be renamed, absent, or incomplete. **Treat as a hypothesis to test.** |
| S2 | Migration-control layout | Two competing layouts, unresolved — `OD-014` |
| S3 | Provisional Dogs/drone/CSV/identity rules | "Handwritten transcriptions missing; examples are provisional" — `OD-012` |
| S4 | The 79-rung Build Ladder | 8 unresolved BLOCKERs, incl. 7 cited acceptance IDs that do not exist — `build-ladder-stress-test.md` |
| S5 | `path-policy.md` as applied to inventory output | **Structurally forbids committing an inventory manifest** — BLT-B03, unresolved |
| S6 | `SAF-006` vs rung FBL-073 | Acceptance row prohibits a planned rung — BLT-B04, unresolved |
| S7 | `scripts/README.md` "All five read files only" | Six scripts present; count not updated at `5007cf9`. Harmless drift, left uncorrected |

---

## 4. Is a new live NAS inventory required?

### Answer: **YES — unavoidably.**

The assignment said not to run a fresh scan "unless the recovered prior evidence proves that one is necessary." **The recovered evidence proves it directly, three ways:**

1. **No inventory has ever existed.** Not stale — *absent*. `docs/migration/source-inventory.md` records `SRC-MISS-003` "Synology share inventories confirming live `/volume1`" as **Missing**. The blueprint effort requested one and never received it.
2. **The governance record proves no scan ever ran.** G4 — "the first gate that touches the real NAS, and only to read" — has no ledger entry, and "absence of an entry in this ledger is a prohibition, not a gap" (`authorization-ledger.md`).
3. **The current goal is inventory-shaped.** Grouping by file format requires knowing which formats exist and in what volume (U4). Zero of that data exists.

**There is nothing to reuse and nothing to refresh.** `REUSE_EXISTING_INVENTORY` and `REFRESH_PARTIAL_INVENTORY` are both impossible — they presuppose an artifact that was never created.

### Two qualifications that materially change the shape of the work

**(a) The inventory should be a *census*, not the platform's forensic inventory.**
`docs/02-specification/inventory-model.md` specifies a heavyweight per-file record (cryptographic hashes, `nfc_form`, identity confidence, preservation descriptors) sized for a full migration platform. **The current goal does not need it.** What it needs is: which roots exist, how many files, what extensions, how many bytes, how many Python files. That is a read-only census — hours, not the 79-rung ladder.

**(b) One cheap pre-check should run first.**
The requested search root `/Users/macmini/Desktop/Development` was **unreachable from this container** and is genuinely unsearched (U12). Before scanning the NAS, run a five-minute local `find` on the Mac mini for prior inventory output. Evidence suggests it will come back empty — `SRC-MISS-003` shows the blueprint effort already asked for this and got nothing — but it is cheap, and it is the one recovery avenue this session could not close.

---

## 5. The governance question the Founder must answer

**This is the decision that actually gates progress, and it is not technical.**

Under the prior work's own rules, reading the NAS requires gate G4, which requires G3, which requires clearing 8 blocking decisions and 30 open planning findings. A read-only census is *prohibited* by the framework the Founder's own project built.

There are two legitimate routes. They must not be blurred:

| | **Route A — through the platform** | **Route B — alongside it** |
| --- | --- | --- |
| Action | Grant G3, resolve 8 dry-run blockers, grant G4 | Declare the legacy consolidation a **separate, read-only operation** outside the platform's gate model |
| Cost | Weeks. Inherits 30 open findings and 8 stress-test blockers | Hours to a first census |
| Risk | Stalls again on the same circular blockers that stopped it before (§2–4 of `NAS_PRIOR_FAILURES_AND_LESSONS.md`) | Must not silently import the platform's authority — needs its own explicit, written read-only scope |
| Fits the goal? | Over-engineered for format-grouping | Yes |

**Recommendation: Route B**, with three conditions:
1. The census is **read-only**. No writes, no moves, no deletes. Carry `ADR-001` forward.
2. Census output goes **outside this repository**, or with an explicit written `path-policy.md` exemption — otherwise BLT-B03 blocks the commit (S5).
3. The platform is **paused, not deleted**. It remains the ancestor of record and the source of the hazards in K5–K7.

This is the Founder's call, not mine — the two routes have genuinely different costs and neither is wrong.

---

## 6. Smallest next action

**One read-only format census of a single confirmed share, run locally on the NAS or Mac mini, writing nothing.**

Concretely, in order:

1. **Confirm the shares.** `ls /volume1` on the NAS. Compare against the 16 intended names (K2). This alone closes `OD-001`, a BLOCKER that has been open since 2026-07-31.
2. **Define "legacy".** Name the specific roots that are legacy sources. **This is currently undefined (U7) and no scan can be scoped without it.** Operator input required — nothing in the recovered evidence answers it.
3. **Census one share** — smallest plausible legacy root first. Emit counts and bytes by extension. Reuse `config/exclusions/exclusions.example.yaml` verbatim for exclusions (§3 of `NAS_REUSABLE_SCRIPTS_AND_LOGIC.md`) so `@eaDir` thumbnails and `#recycle` contents never enter the count.
4. **Review the census with the Founder** before extending to remaining shares.

Step 2 is the true blocker, and it is a question, not a task. Steps 1 and 3 are each well under an hour.

**Do not**, at this stage: restart the Build Ladder, write copy logic, create `MIGRATED_LEGACY/` on the NAS, or resolve OD-002/OD-012. All are premature until U4 and U7 are answered.

---

## 7. Recommendation

> # FULL_NEW_INVENTORY_REQUIRED

**Because no NAS inventory has ever existed** — not stale, not partial, **absent**. The prior work is a complete and well-audited blueprint that never read a byte from the Synology (K9), and its own records name the missing share inventory as `SRC-MISS-003`.

`REUSE_EXISTING_INVENTORY` — impossible; no inventory exists.
`REFRESH_PARTIAL_INVENTORY` — impossible; nothing partial exists to refresh.

**Scoped, and this scoping is the substance of the recommendation:**
a **read-only format census**, not the platform's full forensic inventory model — preceded by a five-minute local `find` on the Mac mini to close the one search avenue this container could not reach (U12), and gated on the Founder defining which roots are "legacy" (U7).
