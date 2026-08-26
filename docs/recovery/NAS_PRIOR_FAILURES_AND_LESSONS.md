# NAS Prior Failures and Lessons

**What went wrong in the prior work, what was deliberately rejected, and what the Founder should not repeat.**

An important distinction up front: **nothing failed operationally, because nothing operational ever ran.** Every failure below is a *design* failure caught by review before it could touch data. That is a credit to the prior process — and it is also the reason there is no migration progress.

---

## 1. Formal review history

Three independent review passes were run. All three found blockers.

| Pass | Document | Findings |
| --- | --- | --- |
| Foundation audit | `docs/audits/foundation-v1-audit.md` | 12 — 3 BLOCKER, 5 MAJOR, 4 MINOR |
| Resolution verification | `docs/audits/foundation-resolution-verification.md` | 1 — VER-B001 (BLOCKER) |
| Build Ladder stress test | `docs/audits/build-ladder-stress-test.md` | 8 BLOCKER + MAJOR/MINOR/NOTE tiers |

Foundation audit outcome (`foundation-v1-audit.md`, Summary): **11 of 12 resolved, 1 requiring an operator decision, 0 waived.**

---

## 2. Failure 1 — the circular acceptance gate (FND-B001)

**The single most instructive failure in the record.**

From `docs/audits/foundation-v1-audit.md`:

> "Foundation approval currently requires all BLOCKER V1 acceptance requirements to pass, but many require implemented software, browser/backend checks, restart testing, execution fixtures, or pilot evidence. **Implementation is simultaneously blocked until Foundation approval.**"

The project had defined itself into a deadlock: approval required evidence that only implementation could produce, and implementation required approval.

**Fix:** split acceptance into *documentary* (Foundation) and *executable* (V1), and create eight independently-authorized gates — `docs/05-governance/gate-model.md`, `docs/04-acceptance/foundation-acceptance.md`.

**Lesson for the Founder:** *A safety process can be so thorough that it becomes structurally incapable of ever starting.* This failure was fixed once and, as §4 shows, promptly recurred in a new form.

---

## 3. Failure 2 — the path policy that forbade its own evidence (BLT-B03)

The most important recurring defect. From `docs/audits/build-ladder-stress-test.md`:

> "**An inventory manifest of a live NAS root is a literal live path in a committed generated artifact, with no exemption available.** ... As written, the path-policy check fails the first G4 commit and there is no legal fix. **This is the same defect class as the FBL-001 baseline problem the previous review caught, recurring at every live gate.**"

`docs/05-governance/path-policy.md` bans literal live paths in runtime artifacts. But an inventory manifest *is* a runtime artifact and *must* contain live paths. **The rule makes the deliverable illegal.**

The policy document itself already records an earlier round of exactly this problem:

> "It exists because the previous rule — 'no NAS path, mount, hostname, share name, or credential anywhere' — was unsatisfiable. ... A scanner enforcing the old rule would have failed its own baseline, or forced an implementer to delete authoritative evidence." — `docs/05-governance/path-policy.md:5`

**Status: UNRESOLVED.** The stress test's own resolution line reads: "requires a new operator decision."

> **Direct consequence for the current goal:** any inventory the Founder now commissions will produce a manifest full of `/volume1/...` paths. Under the prior work's own governance, **committing that manifest to this repository is prohibited.** Decide where inventory output lives *before* generating it — outside the repo, or with an explicit policy exemption.

---

## 4. Failure 3 — a safety rule contradicting the plan (BLT-B04)

> "`SAF-006` (BLOCKER) states: *No live NAS mutation is authorized at any gate before G6.* FBL-073 is gate **G5**, `NAS access: bounded-write` ... **SAF-006 is stricter, so the ladder's assumed resolution of PF-25 is currently prohibited by a BLOCKER acceptance row.**" — `docs/audits/build-ladder-stress-test.md`

The 79-rung ladder contains a rung that the acceptance criteria forbid. Unresolved.

Related, `OD-023`: a G4 dry-run plan "is therefore structurally incapable of carrying a valid destination descriptor," because validating a destination requires writing to it, and G4 authorizes no NAS write. **Another self-blocking loop.**

---

## 5. Failure 4 — audit documents delivered out-of-band and nearly lost

From `docs/audits/foundation-resolution-verification.md`:

> "At the time this correction began, **this file did not exist in the repository, on disk, or anywhere in Git history.** As with the original audit, the verifier's findings were delivered to the resolution engineer out-of-band rather than committed."

**Findings from a formal review pass existed only in a chat transcript.** They were reconstructed after the fact, and the document records that only VER-B001 could be recovered — **other findings from that pass may be permanently lost.**

**Lesson, and it is the reason this recovery task exists:** *work that lives only in a conversation is work that will have to be recovered later, incompletely.* This recovery package is committed to the repository for exactly that reason.

---

## 6. Other unresolved structural findings

From `docs/audits/build-ladder-stress-test.md`:

| ID | Finding |
| --- | --- |
| BLT-B01 | Two rungs are blocked by a finding only their own deliverable can close (another circular block) |
| BLT-B02 | Six entity-changing findings do not block the only rung that can implement them |
| BLT-B05 | No rung ever measures the authoritative destination descriptor |
| BLT-B06 | **Seven acceptance IDs are cited by the ladder but do not exist** |
| BLT-B07 | Independent inspection is mandatory only at G3 and **disappears at every gate that touches the NAS** |
| BLT-B08 | The two newest operator decisions gate nothing |

BLT-B07 deserves emphasis: **the review requirement is strictest where the risk is lowest, and vanishes where the risk is highest.**

---

## 7. Deliberately rejected approaches

Do not re-propose these. Source: `docs/migration/source-reconciliation.md`.

| Approach | Verdict | Rationale (verbatim) |
| --- | --- | --- |
| Near-duplicate deletion | **REJECT** | Explicitly excluded in V1 |
| Permanent deletion in V1 | **REJECT** | Excluded |
| Unreviewed face identification | **REJECT / FUTURE** | Rejected as auto behavior; FR-003 after policy |
| Broad live reorganization from first run | **REJECT** | Gated rollout only |
| Cloud upload / broad external sharing | **REJECT in V1** | FR-017 |
| Raspberry Pi as primary processing engine | **REJECT** | ADR-007/008 |
| Synology as compute host | **Reject for V1** | "Keep Synology as storage authority; avoid turning it into the analysis bottleneck" (`technology-decision.md:22`) |

**`PYTHON_QUARANTINE/` is consistent with this record** — quarantine-not-delete is settled prior doctrine (`ADR-011`, `OD-010`), and permanent deletion is rejected in V1 regardless.

---

## 8. Technical hazards identified (trust these — they are real)

These are the prior work's most valuable technical conclusions. Each will bite a naive consolidation script.

1. **Network adapters cannot establish file identity.** "Over `smb`, `nfs`, `sftp`, and `synology-api`, the platform **cannot** obtain authoritative object identity. Every identity assertion under these adapters is at best `advisory`." — `file-identity-model.md:241`. "The Synology DSM API exposes no inode; identity is path-only." — `:248`
   → **Do not de-duplicate over SMB using path or stat identity.** Hash content, or run the sweep locally on the NAS.
2. **macOS ↔ Synology Unicode normalization.** `nfc_form` is a required inventory field, "Critical for macOS-to-Synology transfers." — `inventory-model.md:38`
   → Filenames with accents will appear to differ when they are identical.
3. **Synology sidecar directories survive no adapter.** "Synology sidecar directories and recycle areas — N / N / N / N / N" across all five adapters. — `preservation-model.md:65`
   → `@eaDir` and `#recycle` must be excluded, not migrated.
4. **Link reproduction is unspecified.** `OD-024` — the five operation types (copy, move, rename, quarantine, skip) cannot express symlink recreation or hard-link set completion.
   → A sweep that follows symlinks will duplicate data or loop.
5. **Hash equality alone is not preservation evidence.** "Hash equality alone must not be described as complete preservation evidence." — `foundation-v1-audit.md:258` (FND-M002)

---

## 9. The meta-lesson

The prior work produced **262 files, three formal audits, 79 planned rungs, 24 open decisions, and 30 open planning findings — and read zero bytes from the NAS.**

Every blocker above is a *governance* blocker, not a technical one. The platform was designed to make an unsafe migration impossible, and it succeeded so completely that it also made a safe one unreachable within the available effort.

> **The Founder's instinct to radically simplify the goal is well-founded, and this evidence supports it.**
> A format-grouped legacy consolidation does not need eight gates, a rule engine, an approval-binding model, or a review console. Attempting it *through* the prior architecture would re-inherit all 30 open findings.
