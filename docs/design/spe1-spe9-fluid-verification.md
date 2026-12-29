# End-to-end SPE1 and SPE9 fluid verification (#684)

Parent #446 / #439; follows [#650](fluid-production-policy-release-criteria.md)
(Section 5 Step 4), `#657`, `#658`, `#667`, and `#670`.

Automated test suite:
[`tests/test_spe1_spe9_fluid_verification.py`](../../tests/test_spe1_spe9_fluid_verification.py).

## 1. End-to-end pipeline verified

For both bundled OPM benchmark decks (`tests/data/spe1/SPE1CASE1.DATA` and
`tests/data/spe9/SPE9.DATA` with `TOPSVALUES.DATA` and `PERMVALUES.DATA`), the
automated test executes:

1. **Direct import & immutable source closure (`#657`):**
   `import_pipeline.import_to_drafts` captures the exact parser-consumed root
   and nested `INCLUDE` files into a read-only Core snapshot, verifies the
   snapshot on disk (`verify_immutable_closure`), and confirms zero external
   drift (`compare_external_drift`).
2. **Direct-import black-oil profile assessment (`#658` / `#650` P1):**
   `assess_direct_import_profile` verifies `origin="imported"`, `FIELD`,
   `OIL,WATER,GAS`, `DISGAS=1`, `VAPOIL=0`, `NTPVT=1`, `RSVD`, and zero
   out-of-profile blockers.
3. **Locked approved-policy preflight (`#667` / `#670`):**
   `acceptance_preflight.read_locked_policy_batch` binds the exact registered
   review receipt and stored SQLite fluid rows to the Core-pinned approved
   policy (`fluid.direct_import_blackoil.approved` v1, canonical SHA-256
   `50ab20ede72cf2b281020881e86f1856075567701ef2c0f70c823336de71ae8a`) while
   preserving `acceptance_enabled=False` and `engineering_acceptance="not_evaluated"`.
4. **Renderer + OPM Flow comparison (`#658`):**
   Renders the deck from stored SQLite rows via `arsnt.deck.render.render` and
   compares step-0 cell-level initial state (`INIT_PRESSURE_MEAN`,
   `INIT_RS_MEAN`, `INIT_SWAT_MEAN`, `INIT_SGAS_MEAN` from `.UNRST`) against
   the original source deck in **OPM Flow (`flow 2026.04`)** (`rel_tol=1e-4`,
   `abs_tol=1e-6`).

## 2. Measured results (`flow 2026.04`)

| Benchmark | Immutable closure (files / INCLUDEs) | Profile (`#650` P1) | Approved policy (`#667`/`#670`) | `INIT_PRESSURE_MEAN` (src / ren) | `INIT_RS_MEAN` (src / ren) | `INIT_SWAT_MEAN` (src / ren) | `INIT_SGAS_MEAN` (src / ren) | Max rel delta |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: |
| **SPE1** (`SPE1CASE1.DATA`) | `captured` & `verified` (1 / 0) | `in_profile=True` (`FIELD`, 3-phase, `NTPVT=1`, `RSVD`) | `policy_satisfied=True` (105 instances, 0 blockers) | `4790.4756` / `4790.4756` | `1.2700` / `1.2700` | `0.1200` / `0.1200` | `0.0000` / `0.0000` | `0.00e+00` |
| **SPE9** (`SPE9.DATA` + 2 INCLUDEs) | `captured` & `verified` (3 / 2) | `in_profile=True` (`FIELD`, 3-phase, `NTPVT=1`, `RSVD`) | `policy_satisfied=True` (113 instances, 0 blockers) | `3876.5315` / `3876.5315` | `1.3899` / `1.3899` | `0.4407` / `0.4407` | `0.0000` / `0.0000` | `0.00e+00` |

## 3. Non-claims and locked gates

- These results verify end-to-end numerical and provenance fidelity for bundled
  OPM SPE1 and SPE9 benchmark decks under the narrow direct-import black-oil
  profile. They do **not** claim general field-model accuracy or production
  authorization.
- `acceptance_enabled=False`, `engineering_acceptance="not_evaluated"`, and all
  unconditional draft blockers remain unchanged.

## 4. Documentation impact

- **Test Cases:** SPE1/SPE9 end-to-end verification matrix and measured results — planned.
- **Developer Guide, User Guide, Troubleshooting, Engineering Methods and References, Protected Command Reference:** Not affected.
- No Google Drive working masters were edited.
