# Fluid production policy — conditional release criteria (#650)

Parent #446 / #439, companion Studio #110. Source baseline: Core main
`9e326cc73b59f601d8dd3389771bdcd881e7f25e` (merged #648). This is a
design for engineering owner review, **not** a production policy or a
permission to accept. The owner approved D1–D5 implementation directions
on #629; the remaining exact coverage/classification choices below have
not been approved. Merging this document must not unlock the runtime.

## 1. Scope to authorize, not scope inferred from available data

Propose an initial, deliberately narrow direct-import production profile:
stored `origin=imported`, METRIC or FIELD, black_oil, OIL and GAS declared,
DISGAS=1, VAPOIL=0, WATER optional subject to coverage validation. Required
families are PVTO, PVDG, DENSITY and PVTW when WATER is declared. Required
populations must be finite, valid, complete and consistent by region. All
populated alternate or undeclared-phase tables block this profile rather
than being dropped. Optional RSVD/PBVD use only the documented supported
case semantics; local EQLNUM/PVTNUM compatibility is checked at assembly
and initialization, not inferred from global curve bounds.

| Proven workflow | Proposed initial treatment | Prerequisite to change treatment |
| --- | --- | --- |
| Direct deck import from parser-consumed immutable sources | Candidate, currently blocked | Source route, phase flags, table families, units, region coverage and renderer/Flow evidence below |
| Workbook/lab-generated built model | Separate later profile, currently blocked | All stored-data checks, authenticated input/sample/workflow and actual configured tuning comparison evidence, approved D4 mapping, reproducible generated deck validation |
| Study/package/legacy/external import or unknown route | Out of initial scope; retain existing workflows/historical decisions | Individually prove source/dependency coverage and authorize profile extension; never relabel as direct import |
| Dry/dead oil, wet gas/PVTG, VAPOIL, other flags/phase combinations or unsupported renderer semantics | Out of initial scope | Separately approved profile and actual supported-family solver/renderer fixtures |

The current header candidate is wider (built/imported), and
`fluid.header.candidate_usage` explicitly says solver validation is false.
A green header, old legacy import approval, or all six recorded scopes
does not establish membership in the proposed production profile. A
route must be proved by Core workflow/evidence, not by a caller setting
an origin string. No optional experiment is required for a verified
deck-only route; it must show “No lab fit claimed” rather than a fit pass.
Owner decision P1: approve this phased boundary, or provide explicitly
supported alternatives. Until then all routes remain draft.

## 2. Exact stored-policy review candidate

The complete per-rule version, criteria, units, instance identity and
declared applicability codes are in the [generated source inventory](fluid-policy-rule-inventory.md).
Keep its exact existing classifications as the proposed baseline; no new
numerical tolerance or scientific method is introduced here.

| Draft catalog/profile ID | Catalog/profile version | Mandatory | Material | Advisory |
| --- | ---: | ---: | ---: | ---: |
| fluid.stored_presence_numeric.preview | 2 / 2 | 37 | 0 | 0 |
| fluid.stored_curves.preview | 2 / 2 | 10 | 3 | 0 |
| fluid.stored_region_depth.preview | 1 / 1 | 9 | 1 | 0 |
| fluid.stored_pvtg_structure.preview | 1 / 1 | 3 | 0 | 0 |
| fluid.stored_plausibility.preview | 1 / 1 | 0 | 5 | 0 |
| fluid.captured_lab_fit_diagnostic.preview | 1 / 1 | 0 | 0 | 5 |
| Total | | 59 | 9 | 5 |

73 base definitions, not 73 findings. Curve interval Bo and viscosity
have policy-rule version 2; all other base rule versions are 1. PVTG
structure is not evidence of PVTG production support. Scope versions are
not interchangeable with rule or raw evidence schema versions.

Owner decision P2: approve or revise the exact 73-rule baseline plus
applicability rules. Explicitly confirm the nine material IDs:
`fluid.curve.pvto.undersaturated_mu`,
`fluid.curve.pvdo.viscosity_increasing`,
`fluid.curve.pvdg.viscosity_increasing`,
`fluid.depth.rsvd_range`,
`fluid.plausibility.pvtw.bw`,
`fluid.plausibility.pvtw.mu_w`,
`fluid.plausibility.density.oil`,
`fluid.plausibility.density.water`,
`fluid.plausibility.density.gas`.
Out-of-range plausibility and monotonicity warnings are screening
observations, not guarantees; a separate failed mandatory check cannot be
overridden by acknowledging them.

In a future approved catalog:

- Mandatory applicable rules must pass, with exact current evidence.
  Missing, fail, malformed, unknown applicability, or not evaluated
  blocks. There is no engineer or AI waiver.
- Material failures with verified applicability and completed evidence need
  explicit finding-bound human acknowledgment plus nonblank engineering
  justification. Unavailable applicable observations or unknown
  applicability are coverage blockers, not acknowledgment candidates.
- Advisory diagnostics remain descriptive. Do not promote advisory gaps to
  passing measurements or use an advisory metric to waive a failed rule.
- N/A is allowed only as independently validated deterministic proof of an
  approved rule's applicability code. Required-but-absent data, invalid
  grouping or a missing observation cannot become N/A. D2's narrowly
  defined non-highest singleton PVTO interval rule needs valid saturation
  and separately valid highest-Rs population; the highest branch cannot
  receive the exemption. One-point saturated line is separately unresolved
  if required trend evaluation cannot run.
- Independently enumerate all applicable scope/region/branch/row/property
  instances from authoritative captured data, including required table
  populations when empty; compare exact identities, not counts. Fail on a
  missing, extra or duplicate instance, version mismatch or evidence
  mismatch. Capture all six draft scopes from one source snapshot; a missing
  entire scope cannot be silently exempted. Future explicit production
  route applicability must distinguish non-required, absent optional lab
  diagnostic data from invalid or missing required route evidence.

## 3. D4 — engineer decision sheet, no implicit tolerance changes

Existing tuning evidence v2 (`arsnt/pvt/tuning_evidence.py`) captures actual
comparisons, configuration and pairing coverage; the manifest's
`reconciled` result is only positive-target comparison replay, not fit
approval, independent EOS reproduction or sample authentication. D4
classification for an authenticated, later lab-generated profile needs
an explicit engineering owner decision **per check**:

| Check | Existing applicability / error basis | Existing default fraction | Proposed discussion classification when actual completed comparison fails |
| --- | --- | ---: | --- |
| psat | required positive lab saturation pressure; relative error | 0.02 | Mandatory (confirm) |
| bo | DL supplied; maximum absolute relative DL Bo error, residual oil | 0.02 | Material (confirm) |
| rs | DL supplied; maximum absolute relative DL Rs error, residual oil | 0.03 | Material (confirm) |
| gor | no DL and measured summary separator GOR supplied; relative error | configured gor else rs (0.03 default) | Material (confirm) |
| bo_fb | no DL and measured summary Bo supplied; relative error at Pb, separator basis | configured bo (0.02 default) | Material (confirm) |
| mu_o | supplied viscosity experiment, maximum absolute relative error | 0.10 | Material (confirm) |

The signed error comparison is `abs(error) <= effective_tolerance`; the
default is not the policy value or a universal scientific threshold.
Recommend P3 owner confirmation of this proposed fail disposition or
a replacement for each row. Until then no failing comparator is
acknowledgeable under a production policy and no lab-generated acceptance
is possible. Distinguish non-applicable (DL route selected, optional
experiment truly not supplied) from invalid, unpaired, incompatible,
missing required comparable target, zero denominator or unavailable
observation. Require verified raw sample/workbook provenance and exact
applicable comparator operands/configuration, valid units/bases, intended
use, valid configuration and pairing coverage. Unexpected/excluded
measured points require explicit evidence and approved semantics; all
such gaps block the lab route. Neither legacy allow-on-miss nor an
assumptions string is a human acceptance. Existing build behavior stays
unchanged. No new CCE relative-volume or DL density threshold is proposed.

## 4. Required evidence and closure tests before authorization

| Condition (all applicable must close) | Current evidence at pinned commit | Required implementation and reproducible check |
| --- | --- | --- |
| Approved catalog/profile | Six draft scopes, 73 definitions; no approved registry | Versioned owner-reviewed policy artifact with base definitions and expansion algorithm, route and applicability, expected versions and approved classifications; canonical digest pinned in Core, not caller-provided. Missing, unrecognized, stale or unapproved policy refuses; tampering/prior version cannot activate. |
| Source route and exact dependencies | Component manifest v2 binds spec/assumptions/description, registered source bytes, nested literal INCLUDE comparison and tuning replay | Core-owned parse from selected immutable bytes with parser-consumed dependency manifest (file identity, SHA-256/size, parser options/version, graph/path resolution and source role); verify actual read closure not inferred lexical scan. Bound paths, missing, cyclic, ambiguous, unsupported/external/binary syntax or undeclared reads fail closed. Reject changed/missing bytes, same root with nested drift, transient mutation and path substitution. No eligible route until its parse/evidence mechanism is proved. |
| Decision-time artifact integrity | Detached DB capture and as-of external reads; SQLite writer lock does not lock file bytes | Freeze or copy verified immutable consumed inputs and receipt/report artifacts into Core-controlled storage inaccessible to untrusted writes, bind them by identity and digest and use the same verified objects throughout decision. Test concurrent file and SQL mutation, delete/replace, rollback/retry; no hash-only claim of atomic external reads. No credential or filesystem-security claim until trusted authority boundary is established. |
| Rendering and solver support | Header declaration and registered renderer text fixtures; #635 documented co-emission/NTPVT limits | Exact supported flag/table/region/units scenarios with actual renderer and OPM Flow version pinned. Import → store → render → actual parser comparison of phases, units, switches, all supported table/region values and depth-profile handling; Flow use validated by minimum supported case fixtures and SPE1/SPE9 where within candidate scope. Record discrepancy/unsupported path as blocker, not normalization or solver-only pass. Real fixtures demonstrate each admitted matrix cell; omit unsupported cells. |
| Lab route (later) | D4 v1/v2 capture, semantic replay, no authenticated raw source | Compare workbook/sample bytes and identifiers, units/reference conditions, lab/DL/viscosity/summary interpretation and configuration, separation assumptions, exact pairing, reproducible model build/result/deck. Verify bad denominator, omitted comparator, mismatched config/source, v1 historical, incomplete v2, and actual NeqSim runs. No inference from no lab evidence. |
| Human decision and legacy migration | Draft intents, receipt, exact locked preflight; legacy gates/actor strings | Independently approved trusted engineer authority design and implementation; actor identity/scope and current exact target verified by Core. Prove all production routes including legacy auto-approve/import/CLI/MCP cannot reach new acceptance without authority. Preserve historical decisions and existing gate integrity; no grandfathered waiver for a new production acceptance. |
| Component vs case | Global region and depth checks only | Link approved fluid decision to exact component; case readiness checks actual chosen version, region mappings, depth/pressure/contacts and dependencies. M3 separate initialization acceptance; run consumes exact accepted initialized case, no extra engineering approval. |

Owner decision P4: approve the evidence/validation closure matrix and
assign unsupported coverage as separate planned work. These are proposed
exit gates, not an assertion that current draft tests satisfied them.

## 5. Engineer-facing operation and release sequence

Automatic QC and contextual Input → Build → Review → Accept activities
are unchanged; surface PVT, saturation/undersaturated curves and
region/typed-property tables; show exact warnings and blockers beside
evidence, label no-lab-fit and unsupported usage clearly, distinguish
working draft and selected baseline. Use existing Core review transport;
Studio only presents the evidence and collects explicit engineer intent.

A future Core decision must independently authenticate and scope the
engineer, revalidate approved policy/current dependencies and exact receipt,
legacy report, submission and revision under the existing writer
transaction, verify exact material warning acknowledgment identities and
justifications, persist per-revision decision and audit atomically. A
group of selected components must use equivalent per-revision evaluation,
all-or-none commit, no partial successes and no implicit baseline change.
Retries must not create duplicate approval; stale requests refresh review.
No receipt, preflight, version ID, UI confirmation, actor string or AI
message serves as authority. The separate authority design must resolve
the real local trust boundary. Reject/missing/stale/unauthorized requests
must not alter decisions or baseline. Explicit adoption separately affects
only dependent current readiness, preserving historical evidence and runs.

Implementation/activation sequence (all future, tracked via #446):

1. Record owner responses to P1–P4 against exact reviewed revision; keep
   unsupported paths draft. Implement immutable parser-consumed source
   capture and validated render/Flow coverage for the approved direct
   route. Finish lab provenance for separately authorized generated route.
2. Define approved-policy artifact and pure evaluator with versioned tests;
   no draft profile can be marked approved by caller. Reproduce exact
   mandatory, material and advisory behavior with missing/extra instance,
   N/A prerequisites, failure and evidence tampering regression fixtures.
3. Review trusted authority and legacy migration; implement one
   Core-owned final decision path over exact transaction/evidence, with
   unauthorized, replay, stale, concurrency, rollback and warning tests.
   Layer Studio actions on matching versioned contract. No new service
   or direct Studio database writer.
4. Demonstrate non-AI SPE1 workflow in supported matrix and SPE9 where
   supported; compare measured engineer clicks/context switches against
   baseline. Demonstrate batch failure atomicity, baseline preservation,
   historical readback, existing CLI/Remaster regression and unchanged M3
   initialization gate. Report actual solver, test and UAT evidence and
   missing coverage; no field-data correctness claim.
5. Explicitly review production activation and paired release in a
   separate owner decision after all admitted scope closure, implementation,
   tests, authority and documentation reviews. Until then
   `acceptance_enabled=False` and the unconditional blockers
   `approved_policy_unavailable`, `complete_engineering_coverage_unverified`
   and `human_authorization_required` remain.

Documentation impact: Developer Guide (architecture/decision contract),
Engineering Methods and References (scope/criteria/units), Test Cases
(evidence matrix), User Guide and Troubleshooting (future contextual
acceptance/status) planned; Command Reference not affected. Original
working masters not edited or approved. This increment changes no
runtime or commands. Source evidence: existing
[policy review](fluid-production-policy-review.md),
[header declaration](fluid-header-policy.md),
[inventory](fluid-policy-rule-inventory.md),
`arsnt/fluid/acceptance_preflight.py`,
`arsnt/validators/fluid_component_dependencies.py`,
`arsnt/deck/import_source_observation.py`, and
`arsnt/pvt/tuning_evidence.py` at the pinned commit.
