# PVTW and surface DENSITY plausibility — M0A.3b.4 (#461)

This internal, read-only projection maps the five existing fluid plausibility
warnings from `arsnt/validators/fluid.py` under #439. It complements fluid
presence (#453), numeric validity (#455), curves/regions (#457), and initial
property depth profiles (#459). It neither introduces nor enforces new
engineering acceptance limits.

## Audited legacy predicates

The original predicate is outside the **inclusive** interval; equality at
either endpoint passes. All findings retain their legacy warning severity.
Version 1 rule identities and the exact existing stored-system bounds are:

| Rule ID | Legacy finding | METRIC | FIELD |
| --- | --- | --- | --- |
| `fluid.plausibility.pvtw.bw` | `pvtw_bw` | 0.9–1.2 rm3/sm3 | 0.9–1.2 rb/stb |
| `fluid.plausibility.pvtw.mu_w` | `pvtw_mu` | 0.1–2.0 cP | 0.1–2.0 cP |
| `fluid.plausibility.density.oil` | `density_range` | 600–1100 kg/m3 | 37–69 lb/ft3 |
| `fluid.plausibility.density.water` | `density_range` | 950–1250 kg/m3 | 59–78 lb/ft3 |
| `fluid.plausibility.density.gas` | `density_range` | 0.5–5.0 kg/m3 | 0.03–0.31 lb/ft3 |

The ranges are indicative screening heuristics inherited from the existing
validator, not universal fluid validity limits, calibrated field limits or
new engineering defaults. FIELD density endpoints are the original rounded
numbers, **not** exact conversions of the METRIC endpoints. Do not compute
one set from the other or promise classification invariance near their
boundaries after unit conversion. No comparison tolerance is added. The
three surface density columns are checked regardless of the fluid phase
header, matching legacy behavior. This is not a density-at-reservoir-pressure
calculation. No new bounds for PVTW reference pressure, compressibility or
viscosibility. The original messages, iteration order, severity and
malformed-input comparator behavior remain unchanged in the validator.

## Structured source evidence

`arsnt.validators.fluid_plausibility.read_plausibility(con, version_id)`
reads the fluid revision's unit header and PVTW and DENSITY populations in
one coherent SQLite read snapshot. Leave caller-owned transactions open.
No database writes, migration, persisted QA/QC run, public API, notebook
report, or approval change.

Each property has an independent outcome for every stored row, ordered by
rule, then numeric PVTNUM (invalid region anchors follow in typed key order).
Include rule identity and version, legacy key and severity, stored-system
unit, inclusive lower and upper values, actual source region and typed full
`(version_id, pvtnum)` key, typed observed value, valid numeric observation,
and below/above direction if violated.

An invalid scalar or a value violating the existing numeric sign constraint
is `not_evaluated` in this range projection, not a passing or mandatory
policy result; the numeric mapping covers its failure separately.
Invalid region anchors are retained with an explicit unknown result.
Unrelated property failures do not suppress independently evaluable
properties. Empty tables emit one explicit not-evaluated outcome per
property, without a fictitious region or observed value. Table presence,
phase applicability, region coverage and numerical validity remain separate
rules. Unknown revision, incomplete relevant columns, duplicate composite
keys and cross-revision rows are source errors.

A predicate `fail` retains the original warning severity; the versioned
engineering policy and acknowledgment binding must determine materiality
later. Do not introduce a new approval action or mark the fluid accepted
from these checks. Legacy malformed numeric values can still cause the
legacy validator to raise; the internal projection supplies safe typed
evidence and does not change that behavior.

## Future Studio native evidence view (#97)

- Plot separate Bw, water viscosity, surface oil, water and gas density
  property panels versus PVTNUM (categorical regions), with a horizontal
  shaded inclusive screening band and actual stored property values.
  Keep different properties/units in separate axes, use a common selected
  region and highlight below/above warnings without implying a fluid
  physical law. For one region the same band and point can be shown.
- Provide a linked table: property, PVTNUM, value, unit, lower/upper limit,
  direction, legacy severity, evaluation state, and exact source row.
  Make unavailable/invalid evidence explicit; do not invent a plotted value.
- Label bands as existing indicative plausibility ranges, not acceptance
  criteria; never assume the input basis is lab-measured. No HTML dependency
  or extra engineering sign-off. The public versioned contract, persistence,
  interactive plot and workflow integration remain separate work.

## Verification and documentation

Tests exercise all ten property/system pairs, inclusive bounds and adjacent
floating-point outliers, original rounded FIELD ranges, independent
properties, typed invalid evidence, deterministic region ordering, source
population errors, exact SQLite legacy finding strings/order/severity,
malformed inputs, revision isolation and snapshot consistency. This is
source-level verification, not field-model validation or engineering UAT.

Developer Guide (internal source projection), Engineering Methods and
References (inherited ranges and rounding), and Test Cases (exact regression
coverage) master updates are planned. User Guide and Troubleshooting are
unchanged in this internal-only slice; review when the evidence is actually
surfaced. No original Google Docs edited or approved, and no generated
release/wiki snapshot or command reference change.
