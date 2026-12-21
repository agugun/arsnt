# Stored fluid numerical validity mapping (#455)

Parent #439 / #446; Studio #97 / #110. Audited Core main
`a8c9e85ddd8df63dbb91d551b7f167f1bf3ee1b1` (merged #450 and #452).
Independent of pending #453/#454. This is a read-only Core projection and
partial rule inventory, not a complete fluid QC policy, acceptance command,
database migration, wire contract or release validation.

## Source and numerical criteria

The REAL NOT NULL columns and sign constraints in
`arsnt/core/schema.sql` and `arsnt/core/schema_base.sql` are the source for
the mapped existing bounds. The owner-confirmed #439 rule design requires
finite numeric data in mandatory checks. SQLite column affinity and
one-sided comparisons are insufficient: a direct SQLite probe of
REAL NOT NULL CHECK(x>0) accepted positive infinity and nonnumeric text;
the actual schema fixtures also demonstrate infinity, text and BLOB values.
NaN normally binds as SQL NULL, which NOT NULL rejects. A missing/null,
nonnumeric or nonfinite sample cannot prove a numeric check passed.

Each field below has one version-1 stable ID
`fluid.numeric.<table>.<column>`, combining finite numeric validity and its
existing range predicate. The bounds are zero and its strict or inclusive
comparison, not calibrated tolerances. No new materiality, profile,
plausibility-range or warning thresholds were chosen.

| Table | Strictly positive (finite) | Nonnegative (finite) | Finite only |
|---|---|---|---|
| PVTO | pressure, bo, mu_o | rs | — |
| PVDO | pressure, bo, mu_o | — | — |
| PVDG | pressure, bg, mu_g | — | — |
| PVTG | pressure, bg, mu_g | rv | — |
| PVTW | p_ref, bw, mu_w | cw | viscosibility |
| DENSITY | oil, water, gas | — | — |
| RSVD | — | rs | depth |
| PBVD | pb | — | depth |

The 26 checks cover every current REAL column across these eight tables.
Depth (including negative depth as stored) and PVTW viscosibility have no
schema sign constraint: do not assert a new sign restriction. Region IDs,
saturation flags, table presence, region completeness, monotonicity, branch
row counts, matching and comparisons are separate checks. In particular,
the previous density/water plausibility warnings in
`validators/fluid.py` and the notebook's report checks are not replaced
by these predicates. The existing production validator and SQLite schema
are unchanged, and no legacy import/AUTO path is altered.

Quantity and unit labels follow `arsnt/deck/units.py:COLUMNS`,
`SYSTEMS`, and its unchanged-column definitions. Check values in the unit
system of the stored fluid revision; no conversion or pressure-reference
offset is introduced by this mapping.

| Quantity | METRIC | FIELD |
|---|---|---|
| Pressure (pressure, p_ref, pb) | bar | psia |
| Bo/Bw | rm3/sm3 | rb/stb |
| Bg | rm3/sm3 | rb/Mscf |
| Rs | sm3/sm3 | Mscf/stb |
| Rv | sm3/sm3 | stb/Mscf |
| Viscosity | cP | cP |
| Compressibility and viscosibility | 1/bar | 1/psi |
| Surface density | kg/m3 | lb/ft3 |
| Depth | m | ft |

Actual laboratory reference conditions, temperature and conversion validity
must be checked in the later domain-specific catalog; a positive value in
stored deck units does not establish their correctness.

## Evidence and execution

`arsnt/validators/fluid_numeric.py:evaluate_numeric` consumes the explicit
eight source populations and known revision ID and unit system. It returns
a fixed, deterministic tuple of field-level records. For each field the
population is all stored rows for that version, including any alternate PVT
family rows; never infer N/A or required presence from numerical validity.
An empty table returns unknown applicability / not_evaluated with
`table_empty`. An omitted table, missing column, duplicate row key,
wrong version or unsupported units raises, never creates a pass. The
separate #453 mapping handles phase-family presence/application.

For nonempty populations:

- valid: finite SQLite number meeting the existing bound;
- missing: NULL (distinct from a column missing from the source);
- nonnumeric: nonnumeric storage type, no numeric-string coercion;
- nonfinite: IEEE NaN or positive/negative infinity;
- bound_violation: finite value outside the existing predicate.

The result fails for any invalid cell. Counts are mutually exclusive:
row count = valid + missing + nonnumeric + nonfinite + bound violations.
Finite count includes valid values and finite bound violations; finite min
and max include **all finite** values, including finite bound violations,
and are NULL/None when none exist. These extrema are neither filtered
successful-only statistics nor engineering acceptance criteria. A physical
zero is retained and evaluated at its bound; it is never a missing value.

Each offending cell includes the field and table from the rule, full
composite primary key in schema order (including version ID), reason and
type-tagged observed value. Numeric representations round-trip; nonfinite
numbers are strings rather than invalid JSON literals. Blob values use hex.
Ordering is deterministic by the type-tagged primary key, not display row
number or transient SQLite rowid. These are source anchors, **not**
verified content digests or authorization evidence. Failed cells can be
highlighted in the eventual native table and plot using the verified
persisted Core contract; no new UI or API is introduced here. The initial
projection holds the PVT rows and invalid-cell evidence in memory, suitable
for the small usual tables; bounded reads/exports and persistence remain
part of #438.

`read_numeric(con, version_id)` opens one deferred SQLite read snapshot
when it owns the transaction. If the caller already has a transaction, it
uses that snapshot without committing or rolling back the caller's work.
The header and eight tables are all read in that snapshot; failed reads
or an unknown version propagate errors and never return partial results.
No write, migration or approval is performed. A future trusted publisher
must calculate and verify exact revision/dependency/source digests and
publish the complete immutable run and expected rule coverage before
these results may contribute to engineering eligibility.

## Tests and future work

`tests/test_fluid_numeric.py` checks both schema inventories, all 26 field
criteria at positive/zero/negative boundaries, invalid/null/nonfinite
storage, strict JSON representation, finite-count/invalid counts and
extrema, stable full keys, duplicate/foreign/missing sources, FIELD/METRIC
labels and independent conversion anchors. Real SQLite tests cover actual
invalid storage, read-only version isolation, transaction ownership,
missing table/read failure and a concurrent writer while a snapshot is
being read. These structural and numerical validity fixtures do not
certify measured PVT accuracy, real-model QC or human productivity.

Next: integrate #453 phase presence, map region/flag/branch and monotonic
checks with existing comparators, review warning/threshold provenance and
lab matching, select a complete versioned catalog, persist exact evidence
and bind to #451 identities. Only then integrate production acceptance.
See #439/#438/#446. Master guides remain planned (not edited or approved);
Command Reference not affected.
