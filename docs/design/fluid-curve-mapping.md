# PVT curve, branch and region mapping (#457)

Parent #439 / #446; Studio #97 / #110. Audited baseline Core main
`3b3e9d17bf6434719d89504f0dc3ec263ccbcb6a` after #454. Independent of
pending #455/#456. This is a partial, internal read-only curve/region
projection plus reuse of existing deterministic comparator and grouping
functions in the legacy validator. It does not change engineering bounds
or enable production policy acceptance.

## Rule sources and criteria

The source is `arsnt/validators/fluid.py:validate` and the zero-tolerance
ordering functions in `validators/_util.py`. New
`validators/fluid_curves.py` shares region/Rs grouping, present region
sets and the same comparator functions with the legacy validator.
The following stable rule IDs are version 1. The classification shown is
the **existing legacy severity**, not a new mandatory/material/advisory
catalog decision.

| Rule ID | Scope | Exact criterion | Legacy key / severity |
|---|---|---|---|
| fluid.curve.pvto.saturated_count | Region, Rs block | Exactly one saturated row | pvto_block / error |
| fluid.curve.pvto.saturated_lowest_pressure | Region, Rs block | Saturated row at lowest pressure | pvto_block / error |
| fluid.curve.pvto.undersaturated_bo | Region, Rs block | Nonincreasing Bo above Pb (equality allowed) | pvto_under_bo / error |
| fluid.curve.pvto.undersaturated_mu | Region, Rs block | Nondecreasing viscosity above Pb (equality allowed) | pvto_under_mu / warning |
| fluid.curve.pvto.saturated_pressure | Region | Strictly increasing saturated pressure as Rs increases | pvto_sat_p / error |
| fluid.curve.pvto.saturated_bo | Region | Nondecreasing saturated Bo as Rs increases | pvto_sat_bo / error |
| fluid.curve.pvto.highest_rs_rows | Region, highest Rs | At least two rows in highest Rs block | pvto_undersat_top / error |
| fluid.curve.pvdo.minimum_rows | Region | At least two rows | table_size / error |
| fluid.curve.pvdo.fvf_decreasing | Region | Strictly decreasing Bo as pressure increases | fvf_decreasing / error |
| fluid.curve.pvdo.viscosity_increasing | Region | Nondecreasing oil viscosity as pressure increases | visc_increasing / warning |
| fluid.curve.pvdg.minimum_rows | Region | At least two rows | table_size / error |
| fluid.curve.pvdg.fvf_decreasing | Region | Strictly decreasing Bg as pressure increases | fvf_decreasing / error |
| fluid.curve.pvdg.viscosity_increasing | Region | Nondecreasing gas viscosity as pressure increases | visc_increasing / warning |
| fluid.region.contiguous | All six present tables | Sorted union is 1..N, N = number of distinct regions | regions / error |
| fluid.region.<table>.coverage | Each of PVTO, PVDO, PVDG, PVTG, PVTW, DENSITY | Present table covers observed union | regions / error |

The coverage template expands to six specific IDs, for 20 stable rule IDs.
Each branch/region is a distinct instance of its rule. The table count
is a row count, not a PVT measurement. Pressure, Rs, Bo, Bg and viscosity
retain the source fluid's stored METRIC/FIELD labels following
`deck/units.py`: pressure bar/psia, Rs sm3/sm3 or Mscf/stb, Bo rm3/sm3
or rb/stb, Bg rm3/sm3 or rb/Mscf, and viscosity cP. No interpolated samples, additional
tolerance or reference-condition transformations are introduced.

The notebook `notebooks/qc_lib.py:table_checks` has separate display
semantics (e.g. strict undersaturated Bo, unconditional presence and PVDG
combined-region trends). This slice deliberately does not harmonize the
notebook or claim equivalent results. Existing legacy validator errors,
warnings, messages, order, import exception and AUTO behavior remain as-is.

## Structured applicability and evidence

`evaluate_curves(version_id, unit_system, tables)` requires all six
explicit populations and full PK fields, same fluid revision, known unit
system, no duplicate composite keys. It sorts regions and Rs, then
pressure within the same branch; no cross-region or cross-branch
pressure comparisons. For valid populations, it evaluates the comparator
on each adjacent pair using the existing exact functions. Under-Bo and
saturated-Bo permit equality; FVF in PVDO/PVDG is strictly decreasing.
The original legacy validator still invokes the equivalent whole-sequence
test; comparisons use the same primitives.

Structured evidence is more conservative about prerequisites than
legacy issue display. It must not infer passes from omitted comparisons:

- Empty table: explicit not_evaluated / unknown, not N/A or pass.
  #453 phase presence separately establishes which table is required.
- Noninteger/nonpositive region, nonfinite/nonnumeric grouping axis,
  invalid saturation flag: refuse grouping/ordering for that table;
  affected rule family not evaluated with exact invalid input refs.
  Region union is computed only from valid region IDs; a malformed union
  prevents coverage findings from passing. Physical sign validity of
  curve properties is separate #455, not new range enforcement here.
- Missing or multiple saturated rows: count fails, dependent checks
  not evaluated. Saturated row not at lowest pressure: position fails,
  undersaturated trends and the incomplete region saturation-line trends
  not evaluated. Never silently filter away a bad branch to claim a pass.
- Highest-Rs row minimum is tested for a valid top saturation block;
  otherwise not evaluated. No monotonic comparison with fewer than
  two points: not_evaluated with insufficient_pairs, even though a
  legacy all-of-empty pair loop emits no error.
- Nonfinite/nonnumeric ordinate: only the affected trend is not
  evaluated with exact invalid-cell references, not a missing-value
  substitution, finite-pair filter or engineering pass.
- Region continuity and coverage are separate outcomes: if present tables
  agree on a gapped region union, coverage can pass while continuity fails.
  Absent tables remain not evaluated; this is not geo-PVTNUM compatibility.
- Missing source population/column, duplicate PK, wrong version or invalid
  unit system raises; failed reads and unknown versions raise. No result
  if acquisition is incomplete. This partial projection does not itself
  determine future policy materiality or eligibility.

Every outcome contains rule ID/version, old key/severity, exact criterion,
scope/region/Rs, status/reason, exact composite PK anchors in schema order
(including version ID), source units/quantities and relevant evidence.
Trend points are ordered by actual source axis, with exact axis/ordinate
values and violating adjacent pairs referencing both source rows. Structural
checks provide observed and expected counts/pressures or region sets; table
coverage includes the union's reference rows. Bad prerequisites include
column and type-tagged raw value; nonfinite values are strings, not invalid
JSON numeric literals. These are internal source references, not verified
immutable evidence identities, not a public Core–Studio contract. The
eventual unified adapter must normalize anchors with #455, bind the exact
source/revision/dependency/run/profile digest, and include a full reviewed
rule catalog. PVT tables are normally small; this projection currently
holds rows and evidence in memory; bounded reads/exports are #438.

`read_curves(con, version_id)` reads header and six source tables in one
consistent deferred SQLite read snapshot; caller-owned transactions are
not committed or rolled back. No data writes, migrations, or new CLI/MCP
entry point. Future Studio can highlight exact curve segments, branch
rows and region tables without duplicate engineering computation after
the verified read contract exists.

## Tests and remaining work

`tests/test_fluid_curves.py` covers both equality conventions, exact
failed adjacent pairs, saturation count and row-position dependencies,
single/absent populations, highest-Rs completeness, invalid flags,
nonfinite/nonnumeric axes/ordinates, region union/gaps and present-only
coverage, stable full source keys, strict JSON, FIELD labels, exact legacy
issue order/messages/severity in SQLite, revision isolation, transaction
ownership, read failure and concurrent SQLite snapshot. This verifies
existing curve and structural predicates, not laboratory accuracy or real
reservoir model engineering acceptance.

Remaining: integrate #453 presence and #455 finite numerical checks, map
RSVD/PBVD and additional PVTG/flag/domain checks with explicitly reviewed
applicability and criterion provenance, lab matching (including branch,
temperature, units/standard conditions and pairing ambiguity), policy
run/profile evidence binding and persistence, full acceptance and native
UI integration. Master guide edits remain planned/not approved; Command
Reference not affected.
