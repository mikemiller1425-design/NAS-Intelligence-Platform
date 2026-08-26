# NAS Reusable Scripts and Logic

**What executable logic the prior work left behind, and how much of it helps the Founder's current goal.**

---

## 1. Blunt summary

Six Python files exist, totalling **1,711 lines**. **None of them touches a NAS. None of them inventories files. None of them hashes, copies, or moves anything.**

All six are *repository self-validation* tools — they check that the blueprint's own documents are internally consistent. Verified by inspection:

```
grep -rnE "os\.walk|hashlib|shutil|scandir" scripts/   → 0 matches
```

No hashing library, no copy library, no directory-walk beyond `pathlib.rglob` over this repository's own Markdown and YAML.

**Reusable migration or inventory code recovered: none.**

---

## 2. Script-by-script assessment

Source for all descriptions: `scripts/README.md` plus each file's own docstring.

| Script | Lines | What it does | Reusable for legacy consolidation? |
| --- | --- | --- | --- |
| `check_path_policy.py` | 190 | Enforces `docs/05-governance/path-policy.md`. Reads forbidden patterns *from the policy document at runtime* so the scanner never itself contains a live path. `--self-test` proves five policy tests in both directions. | **No** — repo hygiene only. *Technique* is worth stealing (see §4). |
| `foundation_self_review.py` | 528 | 24 checks over audit-resolution state: finding coverage, schema validity, gate-wording consistency, link resolution, secrets, live-access prohibition. | **No** |
| `generate_negative_rule_fixtures.py` | 265 | Regenerates the 49 negative fixtures from the canonical positive example, each with exactly one mutation. | **No** |
| `validate_build_ladder.py` | 312 | Validates the 79-rung ladder: unique/contiguous IDs, dependency resolution, acyclicity, and the invariant that no G3 rung declares NAS access. | **No** |
| `validate_proposals.py` | 214 | Validates proposal and operator-decision documents. | **No** |
| `validate_rule_config.py` | 202 | Validates the canonical rule schema, every rule set in `config/rules/`, and every negative fixture. Includes loader checks JSON Schema cannot express. | **Only if** rule-driven classification is revived — which the current goal does not need. |

`scripts/README.md` confirms: "All five read files only. None performs NAS access, and none mutates anything outside `tests/fixtures/rules/negative/`." *(The README says five; six scripts are present — `validate_proposals.py` arrived with the later remediation commit `5007cf9` and the count was not updated. Minor doc drift, noted, not corrected — historical artifacts are not to be modified.)*

**Dependencies:** `pyyaml` and `jsonschema`, neither committed. `scripts/README.md`: "install them into a throwaway environment to run these checks."

---

## 3. The one genuinely reusable operational artifact

### `config/exclusions/exclusions.example.yaml`

This is **the most directly valuable recovered file for the Founder's current goal.** It is marked `status: non_production_example`, but its content is hard-won operational knowledge about Synology filesystems that would otherwise have to be rediscovered.

**Synology system folders to skip** (`exclude_synology_system_folders`):

```
@eaDir      #recycle      @tmp      @sharebin
```

**Path patterns to exclude** (`exclude_path_patterns`):

```
**/.DS_Store    **/@eaDir/**    **/#recycle/**    **/.Snapshot/**
**/Thumbs.db    **/.git/**      **/node_modules/**
```

**Behavioral policies — reusable as-is:**

| Policy | Value | Why it matters for a format-grouped sweep |
| --- | --- | --- |
| `symlink_policy` | `skip_and_record` | Prevents infinite recursion and silent duplication |
| `package_bundle_policy` | `treat_as_directory_with_bundle_flag` | macOS `.app`/`.rtfd` bundles are directories that must not be exploded into thousands of loose files |
| `hidden_files_policy` | `inventory_and_flag` | Dotfiles counted, not silently dropped |
| `permission_error_policy` | `record_unresolved_do_not_fail_silently` | A sweep that skips unreadable paths without recording them produces a false "complete" |

**Protected destinations** — `01_PRIVATE_VAULT`, `02_FAMILY_VAULT`, `03_INTEL_VAULT`, each with `allow_overwrite: false` and `require_explicit_opt_in: true`.

> **Why this matters most:** `@eaDir` is Synology's per-directory thumbnail/index sidecar. A naive extension-based sweep would rake thousands of `@eaDir` JPEG thumbnails into `MEDIA/IMAGES/` and present them as photographs. `#recycle` would resurrect deleted files. **This one file prevents both.**

### `config/schemas/classification-rule-set.schema.json`

A canonical JSON Schema with 49 negative fixtures proving what it rejects. High-quality work — but it encodes *semantic* classification, which the format-grouped goal does not use. **Reusable only if the platform is revived.**

---

## 4. Reusable *ideas* rather than code

These are patterns from the prior work worth carrying into any new tool, each cited:

1. **Read the policy at runtime, don't embed it.** `check_path_policy.py` reads forbidden patterns from `path-policy.md` so the enforcer never contains what it forbids. Elegant, and directly applicable to an exclusion list.
2. **Prove rejection, not just acceptance.** 49 negative fixtures each differ from the positive example by exactly one mutation (`generate_negative_rule_fixtures.py`). A consolidation script should likewise prove it *refuses* to write into a protected vault.
3. **Copy-before-delete.** `ADR-002` — never a move where a copy plus a verified compare will do.
4. **Dry-run by default.** `ADR-009` — the default invocation must change nothing.
5. **Quarantine, don't delete.** `ADR-011`, `OD-010`. Directly matches the Founder's `PYTHON_QUARANTINE/` requirement.
6. **Record the unresolved.** `permission_error_policy: record_unresolved_do_not_fail_silently` — a completion claim is only as good as its exception list (`OD-021`).
7. **Identity over `smb`/`sftp`/`synology-api` is advisory at best.** `docs/02-specification/file-identity-model.md:241,248` — the DSM API "exposes no inode; identity is path-only." **Do not build de-duplication on path identity over a network adapter.**
8. **Unicode normalization is a real hazard.** `inventory-model.md:38` requires an `nfc_form` field, "Critical for macOS-to-Synology transfers." macOS produces NFD filenames; a naive comparison against NFC will report false differences.

---

## 5. What would have to be written from scratch

For the Founder's `MIGRATED_LEGACY/` goal, every one of these is new work:

| Component | Prior art | Effort |
| --- | --- | --- |
| Read-only filesystem walker with exclusions | Config only, no code | Small — the exclusion YAML is the hard part and it exists |
| Extension → format-bucket mapping | **None** | Small |
| File-count / size census by format | **None** | Small |
| Collision-safe copy with verification | Spec only (`operation-model.md`) | Medium |
| Duplicate detection | Model only (`duplicate-model.md`), zero results | Medium — needs a hashing decision (`OD-004`, provisionally SHA-256) |
| Manifest / copy journal | Spec only (`ADR-005`, `ADR-016`) | Medium |

**Estimate:** a read-only format census — the actual next step — is a **small** script, on the order of a hundred lines, most of whose value comes from reusing `exclusions.example.yaml`.

The prior work's 79-rung Build Ladder builds a far larger system than the current goal requires. Do not restart it to accomplish this.
