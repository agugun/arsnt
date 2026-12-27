# Handover — Issue #559 (M0A / #446)

- Client: ChatGPT
- Branch: `feat/559-fluid-curve-policy-preview`
- Base: `b35cc16a39c552b57fe1f91a6b51b967155f9cbc`
- Scope: proposed PVT curve policy preview, no production activation.

## Implementation and engineering limits

`arsnt/validators/fluid_curve_policy_preview.py` provides internal
`read_curve_preview(con, version_id, run_id)`. It uses one existing
fluid QC source capture, no DB or file writes, no new numerical comparisons.

| Existing source rules | Proposed policy severity |
| --- | --- |
| PVTO saturated count/position, Bo above Pb, saturated pressure and Bo, highest Rs branch size (6) | Mandatory |
| PVDO/PVDG minimum rows and strictly decreasing FVF with pressure (4) | Mandatory |
| PVTO/PVDO/PVDG viscosity trends (3) | Material warning |

No new tolerance or changed legacy severity. Non-configurable proposed
materiality requires engineering review before activation. A complete
projection may include explicit unavailable checks; mandatory unavailable
blocks in the preview evaluator. Inactive/alternate empty tables are N/A
only with corresponding presence evidence; populated alternate tables
remain evaluated. No vacuous trend pass.

The generic policy supports one observation per rule ID; this scoped preview
expands the 13 stable source rules into one instance per source
region/branch. ID = source rule ID + SHA-256 of canonical scope, with the
base rule/version and scope retained in the evidence. Instance identities
are stable for the same scope; expanded catalog/profile digest changes
when the instance set changes. This is a run-specific preview catalog,
not an approved persistent production profile. Expected instances are
independently enumerated from the captured grouping fields; missing,
duplicate and stale records fail closed. Each finding points to one raw
source outcome (and presence proof if applicable); full SHA-256 binds
the exact canonical evidence document including rows, definitions, and
ordered violating pairs. Acknowledgments tested in the generic evaluator
are exact-finding only, not authenticated or persisted here. A change to
the source fingerprint invalidates old acknowledgments.

The dependency digest includes a deliberately restricted manifest and
does not establish actual case/external dependency verification. Region
coverage, depth, PVTG-specific branches, plausibility, laboratory matches,
and case dependencies are excluded. No production publishing or approval
changes; public fluid eligibility remains `not_evaluated`.

## Verification
`python -m pytest -o addopts='' -q tests/test_fluid_curve_policy_preview.py tests/test_fluid_policy_preview.py tests/test_fluid_curves.py tests/test_fluid_qc_dataset.py tests/test_fluid_qc_contract.py tests/test_fluid_presence.py tests/test_fluid_numeric.py tests/test_qc_policy.py tests/test_qc_snapshot.py tests/test_review_readiness.py`
— **258 passed**, one unrelated anyio pytest deprecation warning.
Full GitHub CI, real Flow execution and engineering UAT not run locally.

## Next
Map regional and depth consistency, address PVTG-specific rule gap,
review materiality and lab applicability, verify actual source artifact
and dependency identity in a Core transaction before approving anything.
Design a persistent instance-aware production catalog/profile and
authenticated per-warning acknowledgment. No automatic acceptance.

Docs: Developer Guide (instance-aware policy), Engineering Methods and
References (existing criteria and exclusions), Test Cases (source and
warning identity fixtures) blocked pending approval of protected originals.
