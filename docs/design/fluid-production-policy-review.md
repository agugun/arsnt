# Fluid component production acceptance — engineering review proposal (#629)

Parent #446 / #439; companion Studio #110. Based on Core main
`34282a8741a45b7e1a9ffe337a391285687fbdbd`, after automatic capture and retry
(#625), Studio #278; the exact-lock preflight PR #628 is a separate dependency.
**Review pending. Nothing in this document activates a policy or authorizes
an approval.** The owner-approved hybrid workflow dated 2026-12-20 remains
in force; specific production classifications, coverage and authorization
below require approval and implementation.

## 1. Review the current rule population

[Source rule inventory](fluid-policy-rule-inventory.md) enumerates all 68 base
rule definitions with identity/version, exact existing criterion/units,
draft severity, instance granularity and declared N/A codes. Source hashes
are review aids, not approval records. Dynamic region/branch/row instances
are generated from each revision; a count of 68 is not a coverage pass or a
count of findings. Every actual six-scope inventory remains draft.

| Existing scope | Mandatory | Material | Advisory | Principal evidence |
| --- | ---: | ---: | ---: | --- |
| Presence and numeric | 32 | 0 | 0 | Phase/switch/table counts and every stored REAL value |
| PVTO/PVDO/PVDG curves | 10 | 3 | 0 | Branch and regional ordered comparisons |
| Region and depth | 9 | 1 | 0 | PVTNUM union/table coverage; RSVD/PBVD per EQLNUM |
| PVTG structure | 3 | 0 | 0 | Saturated branch and regional pressure-group structure |
| PVTW and density | 0 | 5 | 0 | Each stored property and its indicative range |
| Lab fit diagnostics | 0 | 0 | 5 | Matched CCE, DL and oil-viscosity experiment points |
| Total | 54 | 9 | 5 | Base definitions, not instances |

Recommended initial policy: retain these classifications as a **review
candidate**, with the applicability, provenance and activation conditions
below. No invented engineering tolerance or new numerical method.
The six-scope draft data is not a complete production catalog.

### Explicit applicability and completeness

- A mandatory applicable rule must have completed, current evidence and
  pass. Failure, missing record, unknown applicability or unevaluated
  mandatory result must block. A material failed finding requires exact
  engineer acknowledgment and a nonblank engineering justification; an
  advisory result is visible and never silently treated as passing.
- Accept a rule-defined N/A only from deterministic prerequisite evidence
  (phase, family, supported usage, exact population), not from absence of
  output. Never transform corrupted, incomplete or untrusted evidence into
  N/A; unknown applicability remains explicit. Do not suppress present
  alternate-table populations or numerical errors just because a family is
  not required. Unknown material checks must be surfaced; where applicable
  evaluation is promised, resolve missing coverage, not invent a warning.
- The existing source enumerators derive region/branch/property populations
  from captured rows, so production must preserve independent expected
  instance enumeration and exact scope, catalog, profile and finding binding.
  Do not compare only outcome counts or accept client-provided severities.
- A component acceptance says that exact fluid revision is valid within its
  declared use and source basis. It does not mean the assembled case or
  initialized model is accepted. The latter uses M3's separate authority.

## 2. Five engineering decisions for owner review

| Decision | Recommended production direction | Why / current limitation |
| --- | --- | --- |
| D1: Stored-data baseline | Adopt the 32 schema-backed presence/numeric checks, 10 curve mandatory checks, 9 region/depth mandatory checks and existing material warnings as the initial candidate, subject to D2–D5. | All already have exact source evidence. The older imported-model exception can submit invalid legacy data; production acceptance must not waive mandatory failure. Preserve historical legacy decisions, not retroactive reinterpretation. |
| D2: Valid sparse curves | Add evidence-bound N/A for an otherwise valid non-highest PVTO Rs branch containing exactly its one saturated row (no interval above Pb to compare). Retain highest-Rs undersaturated-row requirement. Treat one-point saturated-line behavior as a separate solver/engineering review case, not a blanket N/A. | Current trend projection emits `insufficient_pairs` for all singletons; mandatory undersaturated Bo then blocks an otherwise legitimate legacy population. Invalid saturation, missing rows, malformed grouping, and failed minimum rows must never get this N/A. |
| D3: PVTG and declared usage | Keep all three structure checks mandatory when PVTG is present/required; initially support the validated black-oil import/component paths only. Require explicit validation of supported phase/model-type/switch combinations and solver/renderer requirements before declaring wet-gas/PVTG production support. | Three new draft PVTG predicates are not full PVTG physical-trend or solver validation. Original source ordering is not recovered from stored sorted rows. This is not a new gas-condensate EOS workstream (#74). |
| D4: Laboratory fit and engineering input | Distinguish lab-based generated fluid from imported deck tables by verified source/workflow, not just a label or missing artifact. Retain descriptive CCE/DL/density/viscosity statistics as advisory; require applicable existing tuning/input checks and verified provenance for a lab-generated revision and bind tolerances. Treat deviations from existing approved configurable tuning tolerances as material only after the owner approves this mapping. A known absence of lab source may be valid for imported tables, but must be displayed and never claimed as a validated lab fit. | Five lab diagnostics currently always say not evaluated for fit acceptance. Existing tuning gate compares a different set of quantities; no blanket AARE/RMSE threshold is approved. |
| D5: Component vs case and historical decisions | Component acceptance requires complete component dependencies and explicit human decision. Case adoption and M3 initialization checks use actual case PVTNUM/EQLNUM, pressure/depth/contacts and grid dependencies in separate explicit steps. Do not request another component approval merely to execute an unchanged accepted initialized case. | Global RSVD/PBVD comparisons are not local case coverage. Already accepted legacy revisions stay historical; a new production decision requires current evidence and no imported mandatory waiver. |

### D2: required applicability correction before activation

`fluid_curves._Projection.trend` / `fluid_curve_policy_preview._project`
currently record fewer than two points as not evaluated. The legacy validator
compares undersaturated rows only when present; it explicitly requires
at least two rows in the **highest** Rs block. Therefore a single valid
saturated row in an earlier block cannot be treated as a missing mandatory
trend without changing the legacy intent. Suggested future implementation:
add a **versioned** declared applicability reason such as
`no_undersaturated_interval_in_valid_nonhighest_branch` only after verifying
valid branch grouping, exact one saturated row, lowest pressure, finite
numeric fields and a separately valid highest branch. Bind an exact
population and saturation proof. Invalid prerequisites, all-table empty,
two-point comparisons, and the highest block remain evaluated/blocked
as appropriate. Same logic for the material viscosity interval; no
automatic waiver. Confirm with SPE1/SPE9 and a minimal regression fixture.
Do not silently change current v1 draft observations in this PR.

### D4: existing tuning values are not new policy thresholds

Core `Config.tolerances` defaults (fractional errors) and the existing
`PVTService.tune` compare `abs(error) <= configured tolerance`.
These are existing settings, not newly recommended universal scientific
limits:

| Existing tuning check | Default | Implemented comparison |
| --- | ---: | --- |
| Saturation pressure (Psat) | 2% | relative saturation-pressure error |
| DL Bo | 2% | maximum absolute relative DL Bo error |
| DL Rs | 3% | maximum absolute relative DL Rs error |
| Oil viscosity | 10% | maximum absolute relative error at provided points |
| Separator GOR (no DL, measured GOR supplied) | configured GOR or Rs fallback (3% default) | relative summary GOR error |
| Bo at bubblepoint in summary path | Bo setting (2% default) | relative summary Bo error |

The actual configuration (not a new default from UI) must be bound with the
measured sources, sample/unit/basis, tuning specification and checks. Presently
the pipeline returns a needs-decision result before writing on tolerance miss
unless explicitly allowed, and records the miss in assumptions when allowed;
that historical string is **not** an authenticated per-finding acceptance.
Keep existing build behavior until an equivalent or stronger policy is tested.
In a future accepted lab path, require the actual applicable input/tuning
evidence, not that every optional experiment has data. Unavailable optional
CCE/DL/viscosity must have a source-defined reason and be visible; zero
relative denominators must not be invented. The five descriptive matching
statistics use METRIC experiment units, bar absolute pressure matching
rounded to 3 decimals, and DL Bo/Rs relative to residual oil; they cannot
be substituted for separator-basis deck PVT values or tuning comparisons.
No fit threshold for CCE relative volume or DL density is approved here.

## 3. Coverage and provenance before production activation

| Gap | Evidence/current boundary | Required before activation |
| --- | --- | --- |
| Header and usage | Unit/model type constrained in schema; stored phase strings and relevant switches checked for applicability; no complete cross-consistency policy. | Enumerate supported input origin/model type/phase/flags, invalid flag combinations, extra present table policy and unsupported usage. |
| Exact source | `FINGERPRINT_HEADER` binds ID, model ID/version, unit/model type, phases, switches and origin plus all typed stored rows. | Bind and verify `source_deck_file_id`, `fluid_version_sources` registrations and exact bytes, applicable spec, assumptions, sample and tuning/configuration provenance. Do not treat identical tables and different source history as identical accepted evidence without policy. |
| Captured artifacts | Registry verifies selected report/payload/bundle; exact writer lock work #628 guards DB changes, not external filesystem writes. | Own immutable/verified artifact inputs and enforce decision-time external dependency consistency; refuse stale/ambiguous/changed bytes. |
| Curve population | Draft per-branch/region instances and numeric predicates; singleton limitation above. | D2 and applicable solver reproduction; test discontinuities, order, duplicate/missing rows, flags and coverage across phases. |
| PVTG | Three structural draft rules; no original order/trend/solver assurance. | D3; explicitly partition supported import vs unsupported new generation; verify rendering and Flow case fixtures for each admitted family. |
| Lab and separator | Payload matches are descriptive, missing raw sample, actual workbook and tuning evidence coverage. | D4, provenance and applicable input/tuning checks, surface modeler assumptions/default separator stages; approved decision semantics. |
| Spatial case use | PVTNUM table coverage and global depth comparisons only. | M3 #441 checks local region/table references, initialized cell values, pressure/saturation and dependency identity; separate initialization acceptance, no duplicated gate. |
| Human authority | Legacy reviewer string and auto-approve options are not human authentication; draft preflight intentionally never enables acceptance. | Explicit trusted engineer decision path with actor provenance, scoped authority, exact selected revision and full decision/acknowledgment transaction; AI never acts as engineer. Resolve treatment of legacy auto-approval and imports before migration. |

A production catalog must enumerate those **applicable component** obligations
and bind the selected policy/version, not merely mark this draft matrix
approved. Reuse existing pure evaluator and registry/transaction structure,
but do not promote `not_evaluated` to eligibility or let callers supply
approved profiles. Preserve historical artifacts and old approvals as
historical; do not silently activate policy based on the merge of a document.
An authenticated final decision must revalidate the exact evidence and
dependencies under the writer transaction, persist real warning
acknowledgments (exact finding identity, actor, justification, timestamp),
and fail atomically. Neither standalone receipt nor UI preflight is a token.

## 4. Approval and implementation sequence

1. Owner reviews D1–D5 and exact inventory in this PR. Record accepted,
   rejected or revised decisions explicitly in the parent issue, including
   any changed severity/applicability. No approvals inferred from PR merge.
2. Implement approved applicability/scope and source/dependency capture
   as focused increments, including existing tuning checks where applicable.
   Establish versioned base catalog + exact expanded policy identity; new
   rule/basis versions when semantics change. Do not relabel old captures.
3. Implement trusted human authorization and atomic per-revision decision
   persistence after #628; preserve legacy paths during controlled migration.
   Validate warning acknowledgments and refusal/rollback, then provide
   equivalent Studio contextual action. No direct Studio database writes.
4. Apply the same principles to other model components; implement equivalent
   atomic consolidated decisions and explicit baseline adoption. Integrate
   separate M3 initialization acceptance/run readiness.
5. Test SPE1 and SPE9 actual cases, imported vs lab-generated admissible
   paths, unsupported/missing source paths, stale changes, no-AI acceptance,
   concurrency, and legacy review/Remaster compatibility. Measure clicks
   and context switches; do not claim productivity improvement until measured.

Review state: **pending owner engineering decisions**. No new runtime code,
scientific threshold, schema, CLI/MCP command, solver change, production
approval, release sign-off or field-data accuracy claim. The developer-only
inventory renderer has no workspace access and cannot perform a decision.
Developer Guide / Engineering Methods review proposal and Test Cases evidence
planned; User Guide, Troubleshooting operational instructions and Command
Reference unaffected by this documentation increment. Master originals not
edited or approved.

## 5. Verification recorded for this review

Source subset from pinned Core main, Python 3.12.16, pytest 9.2.0 and
pytest-xdist 3.9.0. The 19 fingerprinted source modules and inspected
pipeline, Excel reader, PVT service and schema were checked against the
GitHub tree of the pinned main commit. The generated inventory is
deterministic and all 68 base definitions were compared to the real,
synthetic six-scope producer (including versions, severities and N/A codes).
A synthetic two-Rs PVTO fixture (single saturated earlier block, two-row
highest block, valid density) passed the old validator with no errors;
the draft earlier undersaturated Bo found `insufficient_pairs` and
`mandatory_not_evaluated`, while the highest-row requirement passed.
This is a measured source behavior discrepancy, not proof of OPM acceptance.

**116 passed, 5 warnings, 0 skipped** in 9.58 s:
`python -m pytest -q -n 4` with
`tests/test_fluid_policy_review_inventory.py`,
`test_fluid_policy_preview.py`, `test_fluid_curve_policy_preview.py`,
`test_fluid_region_depth_policy_preview.py`,
`test_fluid_pvtg_policy_preview.py`,
`test_fluid_plausibility_policy_preview.py`, `test_fluid_lab_policy_preview.py`,
`test_fluid_review_inventory.py` and `test_qc_policy.py` under `tests/`.
3 new and 113 existing tests; anyio pytest plugin deprecation warnings.
No field data, OPM run, UAT, master-document approval or full-suite claim.

## D2 implementation checkpoint (#631)

Owner explicitly approved D1–D5 directions on 2026-12-28 (recorded on #629,
#630 and #446). The original proposal and original test evidence above are
historical. [D2 applicability implementation](fluid-sparse-branch-applicability.md)
adds curve policy catalog/profile v2 and two interval rule versions 2; raw
source predicates and all other classifications remain unchanged. The
[regenerated rule inventory](fluid-policy-rule-inventory.md) shows current
draft policy versions, still 68 base definitions. Existing v1 historical
receipts are preserved, but current policy evidence now requires refresh.
D2 solver verification, D1/D3/D4/D5 coverage, authority, and all production
activation gates are outstanding.

## D1/D3 header checkpoint (#633)

[Stored fluid header and declared usage](fluid-header-policy.md) adds five
mandatory draft revision-level rules to the stored presence/numeric policy
catalog/profile v2. The regenerated inventory now contains 73 base definitions
(59 mandatory, 9 material, 5 advisory). The earlier counts and evidence are
historical. The bounded black-oil declaration is not yet validated renderer or
solver coverage. Populated alternate families remain captured and numerically
checked; unresolved production semantics block. Provenance, renderer/Flow
fixtures, D4/D5 and activation are outstanding. No legacy approval changes.
