# Handover — Issue #564 (M0A / #446)

- Client: ChatGPT
- Branch: `feat/564-pvtg-branch-preview`
- Base: `e1ec0ef3e47b20b216a5b8ca1d4af71213437ae1`
- Scope: proposed stored PVTG branch structure only, no production activation.

## Source and implementation

OPM Flow Reference Manual 2023-04 Rev-0, §8.3.230, Table 8.117, printed
pp. 1062–1064 ([manual](https://opm-project.org/wp-content/uploads/2023/06/OPM_Flow_Reference_Manual_2023-04_Rev-0_Reduced.pdf#page=1069)).
In ARSNT `deck/importer.py`, the first row of each pressure record is
marked saturated. `deck/render.py` groups by PVTNUM and pressure, emits
the saturated row first and orders the balance by decreasing Rv.
The SQLite primary key binds (revision, PVTNUM, pressure, Rv).

`arsnt/validators/fluid_pvtg_policy_preview.py` adds three proposed
structural mandatory rules in a separate internal scope:

| Check | Scope |
| --- | --- |
| Exactly one saturated flag | PVTNUM and pressure |
| Saturated row has greatest stored Rv | PVTNUM and pressure |
| At least two distinct pressure groups | PVTNUM |

Single-row pressure branches are allowed; zero Rv remains consistent with
the existing schema and reference examples. No assumption that saturated
Rv must increase/decrease with pressure. No Bg/viscosity trend thresholds:
the reference examples vary, and a universal criterion needs separate
engineering review. No maximum TABDIMS or last-branch extrapolation claim.
Stored rows cannot establish original file ordering or solver acceptance.

Uses one existing consistent capture and retains the full typed source
tables, exact branch row refs, flags and higher-Rv rows, units, proposed
rule definitions, presence proof and restrictive dependency manifest.
Canonical evidence SHA-256 binds exact data. Each branch/region scope
expands to a distinct policy rule ID; catalog digest changes with scope
topology, not merely changed values. Invalid/ambiguous grouping results
in explicit whole-table unavailable; bad flags, missing saturated
prerequisite or malformed Rv produce explicit unavailable or failure.
Empty PVTG only N/A with known inactive/alternate phase proof. Populated
alternate tables are still checked. No false pass from required empty
tables; no data repair or reordering of original deck records.

This is not publication, authorization, verified external dependency
binding, or complete PVTG/engineering eligibility. No DB/file writes,
schema/CLI/Studio/legacy gate changes. The existing public
`pvtg_branch_consistency_not_mapped` scope gap remains until integration;
public full-fluid eligibility still `not_evaluated`.

## Verification

`python -m pytest -o addopts='' -q tests/test_fluid_pvtg_policy_preview.py tests/test_fluid_curve_policy_preview.py tests/test_fluid_policy_preview.py tests/test_fluid_depth.py tests/test_fluid_curves.py tests/test_fluid_qc_dataset.py tests/test_fluid_qc_contract.py tests/test_fluid_presence.py tests/test_fluid_numeric.py tests/test_qc_policy.py tests/test_qc_snapshot.py tests/test_review_readiness.py`
— **286 passed**, one unrelated anyio pytest deprecation warning.
Full CI, actual PVTG Flow simulation and engineering UAT not run locally.

## Next

Review proposed structure classification against supported Flow versions,
actual wet-gas datasets and complete solver-specific validation; map
plausibility and lab evidence; bind verified source artifacts and real
dependencies in authoritative acceptance transaction before changing
approval behavior. Developer Guide (branch mapping), Engineering Methods
and References (pinned reference and exclusions), Test Cases: blocked
pending owner authorization/review of protected originals; no edits to
the masters.
