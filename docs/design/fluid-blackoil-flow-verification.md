# Black-oil renderer and OPM Flow verification (#658)

Parent #446 / #439; follows [#635](fluid-source-integrity.md) and
[#650](fluid-production-policy-release-criteria.md).

This note records direct-import black-oil renderer verification against
**OPM Flow (`flow 2026.04`)** implemented in
[`arsnt/fluid/blackoil_profile_verification.py`](../../arsnt/fluid/blackoil_profile_verification.py)
and tested in
[`tests/test_fluid_blackoil_flow_validation.py`](../../tests/test_fluid_blackoil_flow_validation.py).

## 1. Verified narrow direct-import profile

Per #650 Section 1, the evaluated direct-import black-oil profile requires:

- `origin == "imported"`, `model_type == "black_oil"`
- `unit_system` in `{"METRIC", "FIELD"}`
- `OIL` and `GAS` declared, `DISGAS = 1`, `VAPOIL = 0`, `WATER` optional
- Required tables populated across every PVT region `1..NTPVT`: `PVTO`, `PVDG`,
  `DENSITY`, and `PVTW` if and only if `WATER` is declared
- Alternate or undeclared-phase tables (`PVDO`, `PVTG`, or `PVTW` when `WATER`
  is undeclared) empty — any populated row blocks rather than being dropped
- Optional `RSVD` or `PBVD` (mutually exclusive)

## 2. Measured OPM Flow initialization comparison

Each synthetic fixture was imported via `import_deck`, stored into SQLite model
tables (`fluid`, `geo`, `res`, `well`), rendered via `arsnt.deck.render.render`,
and executed in `flow 2026.04` alongside the original source deck (`rel_tol = 1e-4`,
`abs_tol = 1e-6` on initial summary metrics `FOIP`, `FGIP`, `FWIP`, `FOIPL`,
`FGIPG`, `FGIPL`, `FPR`):

| Fixture | Unit | Phases | NTPVT | Init curve | Flow version | Measured `FOIP` (src / ren) | Measured `FGIP` (src / ren) | Measured `FWIP` (src / ren) | Measured `FPR` (src / ren) | Max rel delta |
| --- | --- | --- | ---: | --- | --- | --- | --- | --- | --- | ---: |
| `metric_3phase_rsvd` | `METRIC` | `OIL,WATER,GAS` | 1 | `RSVD` | `flow 2026.04` | `52016.9141` / `52016.9141` | `4941607.0` / `4941607.0` | `15713.9219` / `15713.9219` | `220.7173` / `220.7173` | `0.00e+00` |
| `field_3phase_rsvd` | `FIELD` | `OIL,WATER,GAS` | 1 | `RSVD` | `flow 2026.04` | `249956.8125` / `249956.8125` | `149974.0781` / `149974.0781` | `75528.7266` / `75528.7266` | `3209.5808` / `3209.5808` | `0.00e+00` |
| `metric_2phase_pbvd` | `METRIC` | `OIL,GAS` | 1 | `PBVD` | `flow 2026.04` | `64215.8008` / `64215.8008` | `6538336.0` / `6538336.0` | n/a | `220.7130` / `220.7130` | `0.00e+00` |
| `metric_3phase_ntpvt2` | `METRIC` | `OIL,WATER,GAS` | 2 | `RSVD` | `flow 2026.04` | `51946.9102` / `51946.9102` | `4934956.5` / `4934956.5` | `15791.2207` / `15791.2207` | `220.7173` / `220.7173` | `0.00e+00` |

When OPM Flow is unavailable in an environment, `run_flow_init_comparison`
explicitly returns `status="skipped"` with `reason="opm_flow_unavailable"` rather
than reporting a false pass.

## 3. Out-of-profile negative coverage

`assess_direct_import_profile` explicitly blocks (`in_profile=False`):

- Non-imported origin (`origin_not_imported`)
- Populated alternate tables (`alternate_table_populated:pvdo`, `alternate_table_populated:pvtg`)
- `VAPOIL = 1` (`vapoil_not_supported`) or `DISGAS = 0` (`disgas_not_enabled`)
- Undeclared `WATER` with populated `PVTW` (`undeclared_phase_table_populated:pvtw`) or declared `WATER` missing `PVTW` (`missing_required_table:pvtw`)
- Incomplete multi-region coverage (`incomplete_region_coverage:<table_name>`)
- Simultaneous `RSVD` and `PBVD` (`conflicting_rsvd_and_pbvd`)

## 4. Non-claims and locked gates

- These synthetic fixtures verify numerical round-trip fidelity between direct
  import, stored SQLite fluid rows, rendered Eclipse/OPM syntax, and OPM Flow
  initialization for the narrow direct-import black-oil profile. They do **not**
  prove field-model accuracy, laboratory PVT fit quality, or general solver
  coverage outside this profile.
- `FluidAcceptancePreflight.acceptance_enabled` remains `False`,
  `engineering_acceptance` remains `"not_evaluated"`, and all draft blockers
  remain unchanged.

## 5. Documentation impact

- **Test Cases:** Black-oil renderer and OPM Flow verification matrix/results — planned.
- **Engineering Methods and References:** Verified direct-import black-oil profile and renderer coverage bounds — planned.
- **Developer Guide, User Guide, Troubleshooting, Protected Command Reference:** Not affected.
- No Google Drive working masters were edited.
