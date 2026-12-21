# Fluid table-presence rule mapping (#453)

Parent #439 / #446; Studio #97 / #110. Audited baseline Core
`013205ee9ebb7d41dfedfdce863fd0b643c42cbe`. This is the first **partial**
mapping of existing deterministic structural rules, independently reviewable
while the versioned policy foundation (#451 / #452) is in review. It is not a
complete fluid QC catalog, release approval, or new engineering gate.

## Mapped requirements

Source: `arsnt/validators/fluid.py:validate` (the existing required-table section).
The applicable condition uses the stored `fluid_model_versions.phases`
(case/space normalized), `has_disgas` and `has_vapoil` fields. The criterion
for every applicable rule is **row count >= 1** in that table for the exact
fluid version. Count is unitless (rows), not a PVT physical measurement or
numerical tolerance. All six are existing structural error checks, candidate
mandatory constraints in the future reviewed catalog; the prior import
exception remains as-is, not adopted as a new policy waiver.

| Stable rule ID (version 1) | Applicability | Legacy `required` error |
|---|---|---|
| `fluid.table_presence.pvto` | OIL and DISGAS on | DISGAS is on but PVTO is empty |
| `fluid.table_presence.pvdo` | OIL and DISGAS off | dead oil needs PVDO |
| `fluid.table_presence.pvtg` | GAS and VAPOIL on | gas phase needs PVTG |
| `fluid.table_presence.pvdg` | GAS and VAPOIL off | gas phase needs PVDG |
| `fluid.table_presence.pvtw` | WATER | water phase needs PVTW |
| `fluid.table_presence.density` | Always for a fluid version | DENSITY is empty |

For each rule, the header anchor is `fluid_model_versions.id = version_id`
and the count anchor is `<table>.version_id = version_id`, using the table in
the rule. An empty required table is a *measured zero row count* against that
anchor, not missing evidence and not a missing physical value. This records
the population as all rows for the version, with no region, pressure,
finite-value or active mask filter. No row samples, inferred laboratory data,
unit conversions, interpolation or PVT properties are produced by this check.

## Implementation and evidence

`arsnt/validators/fluid_presence.py:evaluate_presence` returns a tuple of
six frozen outcome records, including rule metadata, version ID, original
phase declaration and switches, observed count, applicability, outcome and
reason code. All six counts are required and must be nonnegative integers.
A count of 1 passes presence only; another rule can require multiple rows,
finite positive quantities, region coverage, valid pressure ordering, etc.

| Condition | Applicability | Result | Reason |
|---|---|---|---|
| Required and nonempty | applicable | pass | table_present |
| Required and empty | applicable | fail | required_table_empty |
| Phase absent | not_applicable | not_evaluated | phase_absent |
| Other PVT family selected | not_applicable | not_evaluated | alternate_pvt_family |
| Unknown/empty phase declaration (e.g. OIL,STEAM or OIL,) | unknown | not_evaluated | unsupported_phase_declaration |
| Nonbinary switch where applicable | unknown | not_evaluated | invalid_phase_switch |

DENSITY is always applicable; its count alone can pass, but does not imply
that an unsupported phase declaration or any other rule passes. The phase
set must be a nonempty subset of OIL/GAS/WATER for phase-dependent outcomes.
A switch is only needed when its phase is present. Missing counts and
invalid count types raise an error instead of generating results.

`read_presence(con, version_id)` is an internal read-only SQLite projection:
a single SELECT returns the stored header and six correlated COUNT queries
for one consistent statement snapshot. Missing version raises LookupError;
a failed query propagates the database error. The normal legacy validator
already loads all six tables, so it constructs counts from those existing
reads and projects only the original error key/severity/message/order
through the same evaluator. No second database read is added to that path.
Legacy flag truthiness and phase-token behavior remain intact in its
compatibility projection; malformed flags/declarations are NOT promoted to
a valid applicability determination for future policy. No schema change,
production approval change, new CLI/MCP or Studio contract.

The current fluid notebook `notebooks/qc_lib.py:table_checks` has unconditional
PVTO/PVDG/PVTW/DENSITY display checks. These differ from the phase-dependent
validator predicates. Notebook behavior is deliberately unchanged; it must
not be treated as an equivalent catalog or completeness claim. Likewise,
`core/models.py:submit_for_review` and `servers/data_server.py:submit_for_review`
retain their existing import-only exception and AUTO behavior; this slice
does not make those permissible under the new policy.

## Tests and integration

`tests/test_fluid_presence.py` exercises live/dead oil, wet/dry gas, water,
combined phases, 0/1/2 rows, explicit N/A, malformed applicability, missing
counts/header, exact stable IDs and existing validator issue compatibility.
Real SQLite fixtures verify isolation of two revisions, read-only execution,
missing versions, unavailable database reads, presence versus other failing
rules, built-model submission refusal and the existing explicit imported
exception. These are structural/policy-preparation tests, not actual reservoir
fluid accuracy or human UAT.

Do not select these six checks as a complete engineering catalog. After the
policy foundation is reviewed, map the structured outcomes to versioned
RuleSpec / RuleObservation records within a full reviewed catalog, with
exact verified Core source/revision/dependency and header/count evidence
identities. This temporary projection has no immutable run identity, content
digest, persistence, rule-profile selection, or atomic acceptance. It cannot
authenticate actor identity or demonstrate current evidence. Follow #439/#438
for full rule inventory, finite numeric values, region coverage, references
and units, warning materiality and provenance, manifest persistence, and
native UI read contract. Keep approval changes on #446, initialization on
#441 and real result QA/QC on #442. Master guide edits remain planned, not
applied or approved; Command Reference not affected.
