# Geological QA/QC source inventory (#767)

Parent #439. The legacy deterministic validator and the two existing geo
notebooks are different sources, with different populations, criteria and
recorded evidence. This review-only inventory identifies these sources
separately; it does not run checks, replace their calculations or change the
contract, schema, gates or UI.

## Inventory

| Source | Reviewed entries | Meaning |
| --- | ---: | --- |
| Legacy geo validator | 14 | Violation-emitting code branches; reused legacy issue key/severity pairs |
| Built-model notebook | 20 | 18 predicate label families (including conditional n/a), 2 availability labels |
| Imported-grid notebook | 22 | 16 predicate labels, 4 availability labels, 2 descriptive labels |

The 56 entries are **not 56 production rules**. Built-model predicates cover
surface fit/pinch, upscaled logs and LOO porosity, property consistency and
build clip limits, volumes and registered files. Imported-grid predicates
cover active/geometry checks, property diagnostics, fault bounds and
references, well-grid placement, pore volume and registered files.
Orientation and cell sizes are descriptive observations with source pass
labels, not a threshold-based engineering acceptance decision. Missing data,
e.g. no log values/no grid/no wells, is represented by the source's emitted
availability label where present.

The inventory documents existing code criteria and conditional emission;
numeric constants are existing values, not proposed thresholds. For example,
the built model uses 2/10 m top misfit limits and separate upscaled log
tolerances, while imported-grid high PORO (0.40) and PERMX (20,000 mD)
diagnostics are warnings about unusual values, not physical-range policy.
Imported kv/kh comparison uses a 1e-9 relative allowance although the emitted
limit says 1; keep both documented code behavior and source finding intact.
Legacy fault bounds only test upper endpoints, unlike the imported notebook.
The source may skip missing inputs, emit a pass without full coverage, or
emit only violations. Do not correct or broaden these comparators in review.

## Observation mapping

Legacy issue records are grouped by original rule key/severity and linked to
candidate review branch IDs. Reused keys (such as required, array_read, range)
cannot reliably distinguish predicates; preserve ambiguity instead of parsing
human-readable messages as authoritative rules. No absence implies a pass.

Built/imported notebook records are grouped by exact family, area and label
(including parameterized zone and property labels), preserving source status
and detail plus optional observed, limits, affects and evidence as supplied.
The generic "check could run" warning is kept separately as execution
diagnostic, never a successful test. Source n/a is retained, not converted
into rule-defined applicability. For each inventory entry, missing observation
groups are explicit, not inferred coverage. Distinguish not-supplied source
data from supplied empty results. Unknown labels/statuses are refused for
this pinned inventory instead of silently assigning policy. No immutable run
identity, artifact authentication, current revision binding or completeness
is asserted. Duplicate and multiple zone labels remain source observations;
they are not assumed to prove a unique expected scope.

Review-local IDs distinguish source branches and families; they are not
production rule identifiers or versioned rule outcomes. All predicate
classifications (including legacy branches) remain pending engineering
review; availability and descriptive labels are not policy predicates.
A conservative source-file SHA-256 test requires re-audit of the three source
modules when they change (including unrelated edits). This is development
drift detection, not runtime integrity verification.

## Test and documentation impact

Targeted tests use the actual legacy validator against synthetic SQLite
records and the actual notebook helpers against built/imported source inputs
with missing data and violations. Source pin tests verify legacy call
signatures, notebook literal labels and current dynamic label families.
Tests cover exact observation preservation, ambiguity, absent sources,
execution errors and mismatched labels/statuses. This is source mapping
evidence, not validation against field-model data.

Next: review actual completeness and applicable scopes for each source,
engineer-approved classification and outstanding geological coverage, then
design versioned QC mapping and immutable binding. Retain original grid/
property sampling and engineering plots; do not introduce another manual
engineer workflow.

Engineering Methods (source criteria and limitations), Developer Guide
(mapping and audit pins) and Test Cases (targeted evidence) planned. User
Guide and Troubleshooting not affected. No working master edits or approval.
