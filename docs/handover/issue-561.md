# Handover — Issue #561 (M0A / #446)

- Client: ChatGPT
- Branch: `feat/561-fluid-region-depth-policy`
- Base: `b35cc16a39c552b57fe1f91a6b51b967155f9cbc` (independent of open #560)
- Scope: proposed stored-fluid region/depth policy preview, no production activation.

## Implementation

`arsnt/validators/fluid_region_depth_policy_preview.py` captures the existing
fluid QC source once; maps ten existing rule families without recalculating
their comparisons or changing numerical tolerances.

| Source | Proposed severity |
| --- | --- |
| PVTNUM union contiguous and each of six present tables covers union | Mandatory (7) |
| RSVD/PBVD mutually exclusive within EQLNUM | Mandatory |
| PBVD no greater than global maximum stored PVTO pressure × (1+1e-9) | Mandatory |
| RSVD no greater than global maximum saturated PVTO Rs × (1+1e-9) | Material warning |

The source predicate compares strict greater-than to the specified limit.
RSVD uses saturated rows only; PBVD uses all stored PVTO pressure rows.
Tied limiting rows and violating depth points are retained in the source
evidence in stored units. No local PVTNUM/EQLNUM mapping, initialization
or pressure-dependent local saturation is established by these global checks.

Region union/coverage and exclusivity use their stable source IDs;
depth range rules expand by EQLNUM with source rule ID and canonical scope
digest. Expected instances are independently enumerated from captured
EQLNUM values; unknown grouping uses an explicit whole-table unavailable
instance. Refuse duplicates, missing and stale records. A change to
instance topology changes the expanded preview catalog/profile digest;
a change to actual stored source changes identity and invalidates old
warning acknowledgments. This expanded catalog is not a persistent
production profile or authenticated decision service.

A required/unknown absent PVT table and invalid region union remain
not evaluated; inactive/alternate empty tables may be N/A only with
explicit presence proof. No stored optional RSVD/PBVD rows may be N/A
for the corresponding narrow consistency check (not for initialization).
Populated profiles with missing/invalid reference remain not evaluated:
mandatory unavailable blocks; a material unavailable is visible but
nonblocking in the generic preview evaluator, not a pass. Actual complete
production mandatory coverage and review of proposed materiality remain
required.

The returned snapshot plus canonical bytes retain source fingerprint,
actual rows, source definitions, presence proof, exact instance outcome
and restricted dependency manifest. Evidence is not published, registered,
or bound to an authoritative DB record. No schema/CLI/Studio/approval change,
no DB/file writes and no external dependencies evaluated. Public fluid
eligibility remains `not_evaluated`.

## Verification

`python -m pytest -o addopts='' -q tests/test_fluid_region_depth_policy_preview.py tests/test_fluid_policy_preview.py tests/test_fluid_depth.py tests/test_fluid_curves.py tests/test_fluid_qc_dataset.py tests/test_fluid_qc_contract.py tests/test_fluid_presence.py tests/test_fluid_numeric.py tests/test_qc_policy.py tests/test_qc_snapshot.py tests/test_review_readiness.py`
— **281 passed**, one unrelated anyio pytest deprecation warning.
Full CI, real Flow execution, engineering UAT not run locally.

## Next
Review proposed classifications, map PVTG-specific branch gaps,
plausibility and laboratory evidence, actual regional/local initialization
dependencies and transactional source verification/acceptance.
Developer Guide (policy scope/instance mapping), Engineering Methods and
References (existing global thresholds and exclusions), Test Cases (scoped
source and warning fixtures): blocked pending authorization/review of
protected originals. No edits to the masters.
