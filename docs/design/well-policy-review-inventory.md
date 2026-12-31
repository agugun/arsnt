# Well consistency source inventory for policy review (#764)

Parent #439. The version-one read-only well QA/QC dataset (#512) already
emits deterministic consistency checks from its captured stored tables.
Inventory those diagnostics before selecting production policy. This
independent package has no database, CLI, contract or production gate change.

The source has eight existing (area, check) pairs, not a versioned policy
catalog. Review-local stable IDs of the form `well.source.<area>.<check>`
and review version 1 identify the mapping only; the underlying diagnostics
are not retroactively versioned or persisted. A source function text SHA-256
pin and source-call identity test require explicit re-audit on evaluator
changes, independently of the supplied dataset schema.

| Area | Existing source check | Emission |
| --- | --- | --- |
| Trajectory | md_monotonic | Per well with stations |
| Trajectory | tvd_le_md | Per well with stations; skips missing or invalid numeric inputs |
| Completions | completion_md_bounds | Per well with any completion MD endpoint |
| Completions | completion_ijk_bounds | Per well with any completion IJK endpoint |
| Completions | completion_diameter_positive | Per well with any numeric diameter |
| Events | event_well_reference | Revision-wide violation only, when there are registered wells |
| Events | event_control_consistency | Per registered well with events |
| Events | event_date_uniqueness | Per registered well with at least one nonblank event date |

The catalog describes exact existing comparisons (including the existing
1e-6 stored-length tolerance where used), conditional emission and known
limitations. No new number, unit conversion, engineering severity or predicate
is introduced. Source pass/warn/fail is preserved, not interpreted as
mandatory, material, or advisory; all eight classifications remain pending
engineering review.

## Review mapping and limitations

Each source record retains its original area, check, well name, status and
detail. The supplied stored well names form an observed population only;
explicitly list names without emitted outcomes, or a missing revision-wide
outcome. Missing outcomes are neither passes nor rule-defined not-applicable
outcomes. In particular there is no emitted positive event-reference record.
A bare pass can coexist with missing input (such as missing TVD, MD endpoints,
grid dimensions, completion diameters or event target values). No completeness
or eligibility is asserted. Numeric source checks may skip nonnumeric values.
The adapter does not fill gaps, add row-level anchors to summarized diagnostic
text, diagnose simulator connections or authenticate the supplied dataset or
fingerprint. Duplicate outcome scopes, source count inconsistency, unknown
metadata/status and schema version mismatch are refused.

Recorded notebook findings are kept separately, without assuming that names
match this inventory or making them policy rules. The production well
validator, notebook predicates, schedule validity, physical well-index
recomputation, exact row/cell evidence and immutable run binding remain
separate inventory/engineering work. Retain existing source scope gaps.

## Verification and next step

Targeted tests exercise the actual pure source dataset build with valid and
violating inputs, missing per-well scopes and missing linked geology, empty
wells, violation-only outcomes, recorded notebook findings, unknown and
duplicate records, schema drift, count mismatch and source preservation.
The source pin is checked in tests; the runtime mapping is not a trusted
source-code integrity verifier.

Next: engineer reviews source completeness, applicability and materiality;
audit the separate legacy well validator/notebook families and geo source
families before a versioned policy adapter can be proposed. No engineering
acceptance is enabled.

Engineering Methods (existing criteria and limitations), Developer Guide
(review mapping and source identity) and Test Cases (targeted evidence)
planned. User Guide and Troubleshooting not affected. No working master edits
or approval.
