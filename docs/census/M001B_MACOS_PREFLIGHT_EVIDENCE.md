# M001B — macOS Preflight Evidence

Durable record of the successful Mac mini preflight of the NAS census tooling.

**Documentary record only.** This file changes no tooling and authorizes nothing. Authorization for the first real census is recorded separately in `M001C_FIRST_SHARE_CENSUS_AUTHORIZATION.md`.

---

## 1. Result

| Field | Value |
| --- | --- |
| Outcome | **`M001B_MACOS_PREFLIGHT = PASS`** |
| Required assertions | **32 passed, 0 failed** |
| Platform skips | **1** |
| Optional skips | **1** |
| Gate line | **`SELFTEST = FULL_PASS`** |
| Non-mutation proof | **`50 entries hashed before/after; changed=[]`** |
| Executed on | Mac mini, unprivileged (not `root`, no `sudo`) |
| Command | `python3 nas_census_selftest.py` |
| Accepted by | Founder / Jarvis |

`SELFTEST = FULL_PASS` is defined as **zero required failures**. Skips are typed and neither type is a safety failure.

### The two skips

| Skip | Kind | Reason | Invariant still covered by |
| --- | --- | --- | --- |
| `case collision detected on disk` | platform | macOS is case-insensitive, so `Photo.JPG` and `photo.jpg` cannot coexist. The fixture omits the pair rather than letting it collapse | Two pure-function assertions over `find_case_collisions`, which run on every platform |
| `output conforms to NAS_CENSUS_OUTPUT_SCHEMA.json` | optional | `jsonschema` is not installed on the Mac mini | Not a safety property. The census itself never imports `jsonschema` |

**Neither skip leaves an invariant untested.** The platform skip has explicit alternative coverage; the optional skip is a documentation conformance check.

---

## 2. Binding

This result is bound to the exact artifacts that produced it. Any change to these invalidates this record.

| Field | Value |
| --- | --- |
| Commit | **`691dd5a047ea2ed7e284cf3c82cacb09beaa5154`** |
| Short | `691dd5a` |
| Branch | `claude/nas-prior-work-recovery-iel5vm` |
| Census tool version | `1.1.0` |
| Census schema version | `1.1.0` |

### Artifact hashes at `691dd5a`

| Artifact | SHA-256 |
| --- | --- |
| `NAS_READONLY_CENSUS.py` | `1823748add9270cbae26313843f0e58827cb0d89a26a2dae7dbc77febd3f2cdb` |
| `nas_census_selftest.py` | `6bc31303f2f264d2ca19142bce69e23527f861bedc66be00b754685e83e6c0dd` |
| `NAS_CENSUS_OUTPUT_SCHEMA.json` | `e672eee11284172ee1fbe8f21359f87d278a9deacd5d931dc0bb523dfa23a67a` |

Verify before any run:

```bash
shasum -a 256 NAS_READONLY_CENSUS.py nas_census_selftest.py NAS_CENSUS_OUTPUT_SCHEMA.json
```

**If any hash differs from the table above, this preflight record does not apply to the file you are holding.** Re-run the self-test before proceeding.

---

## 3. What this evidences

1. **The tooling runs correctly on the real target platform.** The prior v1.0.0 failure was a fixture defect on case-insensitive filesystems, not a census defect; see `NAS_CENSUS_SAFETY.md` §12.1.
2. **The census modified nothing.** 50 fixture entries were hashed with SHA-256 before and after the run, alongside mode, size and `mtime_ns`, with an empty diff. This is behavioural proof, complementing the static analysis in `NAS_CENSUS_SAFETY.md` §2–3.
3. **The read-only guarantees hold on macOS**, including the refusal to write inside a scanned root, the absence of mutation calls, the single write site, and non-traversal of symlinks.

## 4. What this does NOT evidence

- It says nothing about the **contents of the NAS** — no census has been run against any share.
- It does not confirm any share name, structure, or capacity.
- It does not resolve `OD-001` or any other open decision.
- It authorizes nothing on its own.

---

## 5. Cross-platform results for comparison

Recorded from the remote Linux environment at the same commit:

| Environment | Filesystem | Required | Platform skips | Optional skips | Gate |
| --- | --- | --- | --- | --- | --- |
| Mac mini (actual) | case-insensitive | 32 passed, 0 failed | 1 | 1 | `FULL_PASS` |
| Linux, normal | case-sensitive | 33 passed, 0 failed | 0 | 0 | `FULL_PASS` |
| Linux, `--assume-case-insensitive` | forced | 33 passed, 0 failed | 1 | 0 | `FULL_PASS` |
| Linux, forced + no `jsonschema` | forced | 32 passed, 0 failed | 1 | 1 | `FULL_PASS` |

The last row is the deliberate simulation of Mac mini conditions and reproduces the Mac's counts exactly, including the 50 hashed entries.
