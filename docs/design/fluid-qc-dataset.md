# Consolidated fluid QA/QC source dataset — M0A.3c (#465)

This is the first internal versioned data adapter under #439/#440. It
assembles the already implemented fluid table presence (#453), numerical
validity (#455), curve/branch/region (#457), RSVD/PBVD (#459), PVTW/DENSITY
plausibility (#461) and captured laboratory experiment fit (#463)
projections. It does not add engineering predicates or make a review or
acceptance decision.

## Entry point and read boundary

`arsnt.validators.fluid_qc_dataset.read_fluid_qc_dataset(con, version_id,
lab_payload_bytes=None)` returns a strict-JSON-compatible Python dictionary.
The optional lab input is original bytes selected by the caller, not a
path or arbitrary lab/model curves. This is not yet a public CLI, API,
MCP call or Studio data-access endpoint. There is no database migration,
file or DB write, model regeneration, HTML interpretation, or run
persistence.

Read header and all eight declared table populations exactly once inside a
single existing or owned SQLite read transaction. Materialize the rows,
then release the owned read transaction before performing the pure
projections. Leave caller transactions (including an uncommitted draft)
alone. A concurrent writer cannot cause a mixed table snapshot. Unknown
version, missing table/column, inconsistent required source structure or
a supplied wrong-version/schema/malformed lab artifact raise a source
error. No partial successful dataset is returned. An absent lab payload
is explicitly represented as unavailable; it need not prevent reviewing
the stored table evidence.

## Envelope v1

Top-level fields (all required):

| Field | Meaning |
| --- | --- |
| `schema` | name `arsnt.fluid_qc_dataset`, integer version 1 |
| `revision` | selected ID, model ID, revision number/name, stored unit system, model type/phases/typed phase flags/origin and captured backend status |
| `stored_source_fingerprint` | format, algorithm, SHA-256 of exact scoped source (below) |
| `tables` | all 8 named source populations, even empty, with declared ordered columns, key columns, unit, role, count and rows |
| `rule_catalog` | 60 mapped predicate identities/versions, family, definition and legacy key/severity (null where none) |
| `outcomes` | one entry per projection outcome, including N/A and unknown, not merely failures |
| `counts` | counts by predicate result and applicability, and total outcome instances |
| `laboratory_matching` | separately anchored five descriptive series, coverage, statistics and artifact trust marker |
| `scope_gaps` | explicit unresolved scope / engineering policy and trusted-evidence integration gaps |
| `engineering_eligibility` | always `not_evaluated` for this dataset |

There is no overall pass/fail/warn severity or acceptance status computed
from these outcomes. Captured backend status describes the selected
revision, not trusted proof of current acceptance. Counts are instances,
not counts of distinct rules, groups or legacy findings: some rules yield
one result per region or branch. Do not treat 60 predicates as a complete
engineering catalog or as mandatory rules. A predicate fail is not a
policy decision. Numeric predicates have no direct legacy finding severity.
Applicability is the original per-projection value; no adapter invents N/A
or merges partial results into a favorable outcome.

## Stored tables, references, and units

Table order: PVTO, PVDO, PVDG, PVTG, PVTW, DENSITY, RSVD, PBVD
(lowercase table names in JSON). Each table metadata item has `table`,
`key_columns`, `columns` (name, is_key, unit or null, role), `row_count`,
and `rows`. Declared columns are the original ordered composite key,
remaining 26 mapped numeric fields across tables, and saturation flag
for PVTO/PVTG. No new fields are inferred. Rows are sorted by the numeric
composite key, with an exact typed fallback for invalid key components.

Example source row (abbreviated other columns; real numbers are illustrative):

```json
{"ref":{"table":"pvto","key":[
  {"column":"version_id","kind":"integer","value":"7"},
  {"column":"pvtnum","kind":"integer","value":"1"},
  {"column":"rs","kind":"real","value":"100.0"},
  {"column":"pressure","kind":"real","value":"200.0"}]},
 "values":{"rs":{"kind":"real","value":"100.0","number":100.0},
           "pressure":{"kind":"real","value":"200.0","number":200.0},
           "bo":{"kind":"real","value":"1.25","number":1.25}}}
```

Every cell retains exact SQLite scalar kind and round-trip string; finite
number is provided separately for plotting, including existing numeric
bound violations (a number is not a pass). Invalid text, null, blob or
nonfinite observations remain identifiable and have null plotting number.
Never serialize numeric Infinity/NaN or synthesize replacement values.
Use the declared unit metadata from the existing numeric rules, do not
convert or infer a reference-condition change. PVTNUM and EQLNUM are not
interchangeable. Raw PVTG rows are available despite incomplete branch
rule coverage.

All row anchors in outcomes use the same `{table,key:[{column,kind,value}]}`
identity. The adapter normalizes the older curve typed string keys and
invalid-value strings (split once at ":"), numeric cell issues and
plausibility row keys without changing their meaning. The source rows,
depth violations/limiting references, curve points/pairs and numeric
cell issues resolve to the same population and exact composite keys.

Each outcome has `family`, `rule_id`, `rule_version`, `legacy_key`,
`legacy_severity`, `scope` (table, property column where defined, PVTNUM
and Rs branch or EQLNUM where appropriate), `applicability`, `result`,
`reason` and family-specific `evidence`. Evidence contains original
comparisons, bounds/counts/units, row references, adjacent curve
violation pairs, invalid cell values, depth profile limit and tied
reference rows, or plausibility direction. Presence retains the exact
legacy message when issued. No cross-family engineering recomputation.

## Stored-source fingerprint

Format `arsnt.fluid_qc_source.v1`, algorithm SHA-256 over UTF-8 bytes of
Python JSON with `ensure_ascii=True, sort_keys=True, separators=(",",":"),
allow_nan=False`. The canonical object is:
- format: the exact format string above;
- header: **only** id, fluid_model_id, version, unit_system, model_type,
  phases, has_disgas, has_vapoil, origin, each encoded as a typed
  `{kind,value}` scalar;
- tables: declared table order, each `{table,rows}`, with rows in the
  same deterministic key order and every declared column encoded as
  `{kind,value}` only.

Exclude plotting-number convenience fields, model name, backend review
status, report files, assumptions/spec JSON, lab payload bytes, findings,
rules/policy versions and other dependency data. This is a **scoped
content fingerprint**, not full model identity, registered artifact
authenticity, current-state proof, immutable run identity, cross-workspace
identity, or authorization. Reverify exact required dependencies and data
at publication/acceptance in the future. Changing data or selected
header inputs changes the fingerprint; metadata-only rename or separate
lab bytes do not.

## Laboratory experiment evidence

Keep the captured schema-1 lab artifact digest/expected revision, sample,
normalized METRIC absolute-bar basis, each original lab and model
observation's typed values and JSON pointers, paired/excluded rows,
residuals and per-property absolute/relative fit metrics. The permitted
model series now also includes all captured model observations (including
unmatched plotting-grid points) for native overlays. The three DL
properties use only the dedicated lab-step model series, **not** dense
DL display-only curves or separator-basis PVTO rows. Dense DL display
curves are not supplied by this first dataset adapter. No new
interpolation or EOS evaluations. Preserve the descriptive projection's
coverage and reason codes; no pass/warn/fail for lab statistics. Missing
captured payload yields explicit unavailable series.

The captured source is caller-supplied and unverified as a registered
artifact, explicitly labeled `caller_supplied_unverified`. It may have
a different unit basis from stored FIELD tables and has no inferred
PVTNUM binding, freshness or trusted relationship to current table
content. Do not overlay values across incompatible physical bases or
label it proof of accepted table accuracy. Preserve the original
lab-matching design and the legacy notebook/tuning behavior.

## Consumers and remaining work

Studio can later display the declared source rows as native plots/tables,
select by region/branch, overlay actual error points from rule evidence,
and link findings to exact source rows. The lab result remains a
separate experiment workspace. No Studio engineering calculation or
HTML-based data transport. Persisted QC run and rule-set identities,
trusted file selection, dependency freshness, additional rule mapping,
automatic QC, policy severity/acknowledgment and acceptance are separate
future integration. The currently authoritative approval behavior has
not changed. No direct Studio DB writes.

## Verification and documentation

Test parity with every existing predicate evaluator, all 60 identities,
all table rows including PVTG, reference resolution, strict JSON on
malformed SQLite values/flags, fingerprint recomputation and change
scope, source order, FIELD vs captured METRIC units, actual model
observation retention and explicit unavailable/invalid lab data, caller
transaction ownership and WAL concurrency. Existing regression tests
remain unchanged. Source-level verification is not field UAT or full
engineering QA/QC proof.

Developer Guide / data adapter and versioning, Engineering Methods and
References / source and evidence boundaries, and Test Cases / verification
records are planned. User Guide/Troubleshooting deferred to UI integration.
Original master Google Docs not edited or approved; generated Wiki and
Command Reference unchanged.
