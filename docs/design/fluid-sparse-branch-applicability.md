# D2: evidence-defined PVTO sparse branch applicability (#631)

Owner approved D1–D5 engineering implementation directions on 2026-12-28
(recorded on #446/#629 and policy PR #630); solver verification and production
authority remain conditions. This change is a **draft policy mapping** of D2,
not an activated production catalog or an acceptance gate.

## Versioning and boundaries

The existing raw `fluid qc-data` v1 source predicates remain intact, including
`insufficient_pairs` when no adjacent comparison exists. The legacy
`fluid.validate` behavior and curve numerical comparators are unchanged.
In the consolidated review policy layer, only
`fluid.curve.pvto.undersaturated_bo` (mandatory) and
`fluid.curve.pvto.undersaturated_mu` (material) have policy rule version 2;
their source predicates remain version 1. Curve catalog/profile version 2
and dependency manifest `policy_version: 2` distinguish the policy from
prior captures. The existing v1 transport/evidence envelope is structurally
compatible; additive proof records are carried inside canonical scope
evidence, not a new public command/schema or database migration.

## Applicability

A specific sparse branch can be N/A for its **interval** checks only when
all of the following are proven from the captured stored PVTO table, not an
engineer assertion, outcome count, or the absence of a finding:

- PVTO table presence is applicable and passes. All stored PVTO grouping
  keys and flags are valid (positive integer PVTNUM, finite nonnegative Rs,
  positive finite pressure and binary saturation flag); keys are unique.
- Within the candidate's PVTNUM, all stored Bo/viscosity values are finite
  and positive; each branch has exactly one saturated row at its lowest
  pressure.
- Candidate is not the highest Rs branch and contains exactly its single
  saturated row. There is no actual above-Pb comparison interval.
- The highest Rs branch in that same region contains at least two rows;
  its mandatory Bo trend is non-increasing using the unchanged comparator.
  Its material viscosity outcome remains an independent warning if failed;
  it cannot be waived by this N/A.
- The exact original v1 interval outcome is unknown/not evaluated with
  `insufficient_pairs` and its source row refs match the independently
  enumerated sparse branch.

Then the policy observation is completed `not_applicable` /
`not_evaluated` with
`no_undersaturated_interval_in_valid_nonhighest_branch`. It is **not a
pass** and has no blocker for that interval alone. The policy finding
references the original outcome, exact candidate branch proof, shared
region/highest proof, full source table and phase applicability proof. The
region proof is recorded once, avoiding repeated full region references for
each sparse branch. Other explicit findings are unaffected.

Invalid or unknown grouping, numeric values, saturation flags/count/position,
missing PVTO, required highest-row failure or highest mandatory Bo failure
never acquire this N/A. A singleton highest branch and single-point saturated
line remain blocked/unknown under the existing rules. No special treatment
for PVDO/PVDG/PVTG, lab, depth, or other predicates. No tolerance changes.

## Historical and current review

Registered v1 bundles load/rebuild against their original immutable policy
snapshots without reinterpreting them. Current recomputation uses version 2;
old curve policy evidence will no longer match a current review digest even
when stored tables are identical. Automatic status therefore treats older
receipts as stale, not failed or eligible for destructive retry. Use the
existing explicit fresh manual review identity (or next submitted revision),
not an overwrite of an automatic receipt. Accepting old historical
decisions is not implied. Future approval must bind current reviewed
evidence under the authority/transaction policy. Studio's v1 parser already
validates positive rule versions and additive canonical proof pointers;
no direct Studio write or acceptance control is added.

The owner-approved engineering direction is not confirmation of original
solver validity. In the local environment Flow and OPM bindings are
unavailable; SPE1/SPE9 paired solver verification and engineering UAT remain
release gates. No production approval state is enabled.

## Verification

The pinned parent is the policy review PR #630 commit
`bc6b17035e1a5a632650ed61272930b6b7561880` (Core main
`34282a8741a45b7e1a9ffe337a391285687fbdbd`). Source subset, not a
whole release checkout. Historical fixture
`tests/fixtures/fluid-sparse-review-v1.json.gz` contains the exact compressed
draft bundle generated using the parent source and a disposable synthetic
OIL/METRIC revision (density, singleton Rs=10 at 100 bar, Rs=20 at 200/230
bar). No lab or field input. Decompressed SHA-256
`289a9869616cd20add800dde57d9d294f7cb5beb001ca2d9d0ef610667ea5d77`,
original inventory
`df85a204d1975d39440f36c3c270a369cfc2ee68bebc9e4736fc874fa8126af1`.
Tests load old bytes, refuse stale preflight against version 2, register a
fresh manual review, and verify original bytes still exact.

Developer Guide and Engineering Methods: planned D2 rule version, exact
applicability, proof and historical/current boundary. Test Cases: planned
synthetic verification and solver acceptance pending. Troubleshooting:
planned refresh for old review identities. User Guide/Command Reference
unchanged in this increment; original masters not edited or approved.

Final selected regression **229 passed, 5 warnings, zero skips** in 26.47 s
(Python 3.12.16, pytest 9.2.0, xdist 3.9.0, MCP 2.4.1).
15 new parameterized tests plus 214 existing, including the updated policy
inventory applicability regression. Run `python -m pytest -q -n 4` with
`tests/test_fluid_sparse_branch_policy.py`,
`test_fluid_policy_review_inventory.py`, `test_fluid_curve_policy_preview.py`,
`test_fluid_qc_dataset.py`, `test_fluid_review_store.py`,
`test_fluid_review_registry.py`, `test_fluid_acceptance_preflight.py`,
`test_fluid_auto_qc.py`, `test_fluid_auto_qc_lifecycle.py`,
`test_fluid_review_transport.py`, `test_fluid_preflight_transport.py`,
`test_fluid_warning_intents.py`, `test_fluid_review_inventory.py`,
`test_fluid_review_receipt_transport.py` and `test_qc_policy.py` under
`tests/`. Warnings: pytest/anyio plugin deprecation. Earlier applicability
baseline and generated inventory tests needed deliberate updating for v2;
the final selected suite is green. Compile, regenerated inventory and
changed-file whitespace checks passed.

A separate direct paired synthetic parsing probe used Studio #278 source
(`600ce41974b5234e8228e34c30d3d80e34665a2c`): actual Core summary and
digest-bound scope evidence passed Studio's existing v1 validators,
including policy v2 N/A findings and final shared region/branch proof
pointers. No full desktop/CLI integration, OPM run or field UAT claim.
