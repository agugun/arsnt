# Fluid depth-profile QA/QC — M0A.3b.3 (#459)

This is a read-only Core source projection, not an approval gate, a new
engineering screening threshold, a persisted QC run or a Studio contract.
It complements the table presence (#453), numeric validity (#455) and
curve/branch/region (#457) mappings under #439.

## Audited legacy rules

The rule version is 1. The source is the stored fluid model revision,
not an exported deck, an HTML report or an interpolated curve.

| Rule ID | Legacy finding / severity | Scope and comparison |
| --- | --- | --- |
| `fluid.depth.rsvd_pbvd_exclusive` | `rsvd_pbvd` / error | RSVD and PBVD cannot coexist in the same EQLNUM, even at different depths. Different EQLNUMs are not a conflict under this rule. |
| `fluid.depth.rsvd_range` | `rsvd_range` / warning | For each RSVD EQLNUM, compare each stored Rs to the highest saturated PVTO Rs across **all** stored PVTNUMs. The legacy finding aggregates violations per EQLNUM. |
| `fluid.depth.pbvd_range` | `pbvd_range` / error | For each PBVD EQLNUM, compare each stored Pb to the highest pressure of **all** stored PVTO rows (saturated and undersaturated). The legacy validator reports each violation individually. |

The latter two comparisons are strictly greater than the reference multiplied
by `1 + 1e-9`; equality is not a violation. Zero saturated Rs is valid.
The global maxima are the existing validator's comparisons, **not** an
engineering judgment that an initialization profile is locally physically
consistent. PVTNUM and EQLNUM need not have the same numbering or spatial extent.
There is no inferred region mapping or interpolation. The existing warning
about Flow capping Rs at saturation is preserved verbatim; this projection does
not calculate or verify the capped cell Rs. The separate notebook report has
its own predicates and is not silently reconciled by this change.

## Evidence for future native QA/QC

`arsnt.validators.fluid_depth.read_depth_profiles(con, version_id)` reads
the authoritative stored units and three table populations within one SQLite
read snapshot. If the caller already owns a transaction, it is left open.
Unknown revisions, unavailable tables, incomplete rows and cross-revision
or duplicate keys are source errors, not passing checks. No DB writes,
migration, CLI/API endpoint, approval state transition or HTML change.

- Exclusivity: both EQLNUM sets, their intersection, all source row keys
  and the exact conflicting RSVD/PBVD keys.
- Range: one outcome per profile/EQLNUM; complete ordered valid depth
  points, violating points, global reference maximum, effective comparison
  limit, relative tolerance, reference population count, and the full
  composite keys of **every** tied limiting PVTO row.
- Source coordinates are stored units: METRIC m, sm3/sm3 and bar;
  FIELD ft, Mscf/stb and psia. No conversion before comparison. Type-tagged
  keys keep the version, region and depth or PVTO branch coordinates.
- Existing numeric field checks are reused: finite depth (no invented
  positive-depth constraint), nonnegative Rs and strictly positive pressure.
  An invalid relevant input is explicit `not_evaluated`, with source key,
  observed typed scalar and reason; it cannot produce a passing result.
  An invalid EQLNUM/PVTNUM or nonbinary saturated flag where relevant is
  unknown evidence, not an invented engineering rule. Empty profiles
  and absent references are not silently declared inapplicable or passed.
- PVTO pressure evidence does not depend on the saturation flag. Saturated
  Rs evidence depends on valid flags and the saturated population. An
  empty saturated population cannot establish an Rs bound, whereas an
  independently valid pressure bound can be evaluated. The legacy
  validator's behavior on malformed inputs is not changed. Unrelated
  invalid columns, branch or region failures are covered by other rules,
  so a passing projection is **not** overall fluid validity.
- A `fail` is a predicate violation, not automatically a mandatory policy
  failure. The legacy severity remains attached. Policy binding, configured
  warning severity, acknowledgment, and material-change acceptance are
  outside this slice.

For Studio #97 and #99, a future native depth-axis plot can show Rs or Pb
against depth by EQLNUM, highlight violating points, and show a clearly
labeled global comparison limit. Show the source limits and tied PVTO
reference keys in the linked evidence table. Missing evidence must be
visible instead of displaying a green pass or inventing a limit. The
structured data here is internal and not a commitment to a public
versioned API payload.

## Verification and remaining work

Tests cover existing legacy findings, per-EQLNUM scope, exact floating-point
boundaries, zero Rs, ties, irrelevant versus required fields, invalid/missing
evidence, METRIC/FIELD units, deterministic typed row keys, isolated SQLite
revisions, transaction ownership and coherent read snapshots. This is
source-level verification, not Flow field-model validation or engineering
UAT. The existing validator and initialization acceptance remain authoritative
until the agreed versioned eligibility integration is implemented.

Remaining work includes PVTW/DENSITY plausibility, report-specific and lab
matching checks, regional/spatial initialization dependencies, persisted QC
runs and evidence identity, public Core–Studio contract, native plots and
engineering UAT. Developer Guide, Engineering Methods and References, and
Test Cases master guide updates are planned; User Guide workflow and
Troubleshooting updates belong to the later integration where user-facing
behavior changes. No master guide is edited or approved by this PR.
