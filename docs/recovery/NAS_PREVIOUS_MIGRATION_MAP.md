# NAS Previous Migration Map

**Every source and destination structure the prior work ever proposed.**

> **Authority warning, carried from the source.** Nothing in this document is confirmed live structure.
> `docs/02-specification/taxonomy-model.md:78`: "These names are **known intended structure** from operator context. They are **not** confirmed live structure until OD-001/OD-013 are resolved. They must not be hardcoded as unsafe mutation defaults."
>
> Treat every path below as a **hypothesis to verify**, never as a target to write to.

---

## 1. Intended `/volume1` share roots

Source: `docs/02-specification/taxonomy-model.md`, section "Known Synology `/volume1` share intent". Reproduced verbatim including the authority column.

| Share | Authority | Notes (from source) |
| --- | --- | --- |
| `00_MIGRATION_CONTROL` | intended | Control plane for manifests, reports, unresolved, configs, database, logs |
| `01_PRIVATE_VAULT` | intended + **sensitive** | Contains real material; never overwrite or destructively normalize by default |
| `02_FAMILY_VAULT` | intended + **sensitive** | Protected from overwrite by default |
| `03_INTEL_VAULT` | intended + **sensitive** | Protected from overwrite by default |
| `04_DATA_VAULT` | intended | Structured/semi-structured data |
| `05_BACKUPS` | intended | **Not a classification dump target** |
| `10_CORE` | intended | Core durable library content |
| `30_DRONE` | intended | Drone media |
| `40_MAKERLAB` | intended | Maker / fabrication projects |
| `50_MEDIA` | intended | General media library |
| `60_BUSINESS` | intended + **sensitive** | Business materials |
| `70_PERSONAL` | intended + **sensitive** | Personal non-vault materials |
| `80_ARCHIVE` | intended | Cold archive |
| `CHATGPT_EXPORTS` | intended | Export holdings; classify carefully |
| `homes` | intended | User home shares; treat with care |
| `photo` | intended | Synology Photos-related; confirm interaction policy |

Also recorded: intended project location `90_Project/nas-intelligence-platform` (OD-020, MINOR, blocks `live` — because "Creating this path on the NAS is itself a live write").

**Five shares are marked sensitive.** Any consolidation sweep that walks `01_`, `02_`, `03_`, `60_`, or `70_` is touching material the prior work flagged for overwrite protection.

**Note:** a GitHub repository named `CHATGPT_EXPORTS` also exists on the Founder's account, matching a share name. Relationship unverified.

---

## 2. Intended migration-control tree

Source: `docs/02-specification/taxonomy-model.md`, "Migration-control intended children (assignment)". **This tree has never been created on any filesystem** — it exists only as a fenced block in a Markdown file.

```text
00_MIGRATION_CONTROL/
├── 00_Consolidation_Source/
│   ├── From_Downloads/
│   ├── External_Drives/
│   ├── iPhone/
│   ├── Mac/
│   ├── Manual_Drops/
│   ├── Original_Folder_Structure/
│   └── Unknown_Source/
├── 01_Migration_Manifests/
├── 02_Analysis_Reports/
├── 03_Copy_Logs/
├── 04_Comparison_Reports/
├── 05_Unresolved/
│   ├── Unknown-Data/
│   ├── Unknown-Documents/
│   ├── Unknown-Media/
│   └── Needs-Manual-Review/
├── configs/
├── database/
└── logs/
```

### Unresolved conflict — two competing control layouts

`docs/02-specification/taxonomy-model.md` states: "The operations manual proposes an alternate control layout (`01_Inventory`…`08_Checkpoints`). See OD-014 — merge before implementation."

`OD-014` (MAJOR, blocks `implementation`, re-confirm at `dry_run`) records that the assignment layout above is the **canonical default** and the manual's `01_Inventory`…`08_Checkpoints` layout is a **recorded alternate**. The blueprint is internally consistent; "what remains is the operator's confirmation of the final names before control directories are created."

**Actionable:** if the Founder proceeds with `MIGRATED_LEGACY/`, this conflict becomes moot — a third, simpler layout supersedes both.

---

## 3. Canonical logical zones

Source: `docs/02-specification/taxonomy-model.md`, "Canonical top-level zones". The prior work treats these as "logical categories first and filesystem paths second."

| Zone | Purpose (verbatim) |
| --- | --- |
| Migration control | manifests, plans, journals, checkpoints, reports, and reconciliation evidence |
| Incoming | newly ingested items awaiting inventory or classification |
| Organized | approved durable destination library |
| Review | ambiguous, conflicting, low-confidence, or policy-sensitive items |

The Founder's `OTHER_REVIEW/` and `PYTHON_QUARANTINE/` map cleanly onto the **Review** zone concept.

---

## 4. Source → destination mappings

**None exist in populated form.**

- `docs/02-specification/operation-model.md` defines the *shape* of an operation entry. Entry types are: **copy, move, rename, quarantine, skip**.
- No manifest, plan, or mapping file with real paths exists anywhere in the repository.
- `docs/migration/traceability-matrix.md` traces requirements to specifications — not files to destinations.

### Gap the prior work flagged in its own operation vocabulary

`OD-024` (MAJOR): the five entry types cannot express symlink recreation or hard-link set completion. "Decide whether V1 reproduces links faithfully or declares link reproduction out of scope." — `docs/05-governance/open-decisions.md`

**Relevant to the Founder's goal:** a format-grouped consolidation that walks symlinks can silently duplicate or lose data. This is an unresolved design hole, not a solved problem.

---

## 5. Provisional classification rules

Source: `docs/migration/source-reconciliation.md` and `OD-012`. Four provisional rule families were sketched:

| Rule family | Status |
| --- | --- |
| Dogs | REFINE — provisional; signals/destinations/privacy unconfirmed |
| Drone | REFINE — provisional |
| CSV | REFINE — provisional |
| Sensitive identity candidate | **REFINE and disabled** — stays disabled until OD-003 resolves |

`OD-012` (MAJOR, blocks `dry_run`): "Handwritten transcriptions missing; examples are provisional." The handwritten rule transcriptions were **never provided** (`SRC-MISS-001`).

**None of these rules is usable.** They are examples in a schema, not a working rule set.

---

## 6. What was never mapped

Recorded as missing in `docs/migration/source-inventory.md`:

| ID | Missing artifact | Recorded impact |
| --- | --- | --- |
| `SRC-MISS-001` | Handwritten / transcribed classification rules | Provisional rules only; OD-012 |
| `SRC-MISS-002` | Folder diagrams / exported folder trees | Taxonomy remains provisional; OD-002 |
| `SRC-MISS-003` | **Synology share inventories confirming live `/volume1`** | Intended vs live structure unresolved; OD-001, OD-013 |
| `SRC-MISS-004` | Prior migration notes beyond the operations manual | Consolidation history may be incomplete |
| `SRC-MISS-005` | Screenshots of current shares | Visual confirmation deferred |

`SRC-MISS-003` is the decisive one: **the blueprint effort asked for a share inventory and never received one.** That materially lowers the odds that a usable inventory is sitting in the unsearched local `Development` folder.

---

## 7. Mapping the prior taxonomy onto the Founder's target structure

The Founder's intended structure has **no counterpart in the prior work**. Best-effort conceptual bridge, offered as orientation only:

| Founder target | Nearest prior concept | Fit |
| --- | --- | --- |
| `MIGRATED_LEGACY/` | `00_MIGRATION_CONTROL/00_Consolidation_Source/` | Partial — prior groups by *source*, Founder groups by *format* |
| `MEDIA/IMAGES/`, `MEDIA/VIDEOS/` | `50_MEDIA`, `30_DRONE` | Weak — prior splits by subject, not media type |
| `MARKDOWN/`, `CSV/`, `JSON/` | `04_DATA_VAULT` | Weak — prior is semantic |
| `PYTHON_QUARANTINE/` | Review zone / quarantine entry type | **Good** — quarantine-not-delete is an established prior principle (`ADR-002`, OD-010) |
| `OTHER_REVIEW/` | `05_Unresolved/Needs-Manual-Review/` | **Good** — direct conceptual match |

**Conclusion:** the two structures share a *safety philosophy* (quarantine over delete, route the ambiguous to review) but **no destination mapping is reusable**. The Founder's structure must be defined fresh.
