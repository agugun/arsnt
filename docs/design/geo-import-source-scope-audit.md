# Imported geological notebook source-emission scope audit (#779)

Parent #439; follows #767. This is a read-only internal source-identity
audit covering the 22 finding definitions in the imported-grid notebook,
not the 20 built-model finding definitions or 14 ambiguous legacy branch
definitions. Existing source inventory, validators, QC notebook, database,
public CLI/contract and acceptance logic remain unchanged.

## Independent capture and summary

`audit_imported_scopes(capture, summary)` consumes the loader-shaped
independent input to `geo_import_qc_lib.run_all_checks`: captured header,
loaded grid (or explicitly unavailable grid), full loaded array populations,
faults, multipliers, files, well paths and already-computed well placements.
It does not execute a notebook, reconstruct grid geometry, place wells,
authenticate files or write the database. The caller must independently
capture those populations; they are not reconstructed from the summary.

The route check follows the actual grid importer: its geo-modeler profile
normally records origin `built`, while the header spec stores
`grid_import` and the notebook payload stores the same object under
`import`. Both markers must match; the origin column by itself is
insufficient to identify this route. The supported provenance values are
`built` and `imported` with that marker. Captured header revision ID,
version, unit system and grid dimensions must agree with the loader-shaped
input. The summary uses the actual `qc_lib.write_summary` fields:
version ID, version, model name and tables-from-DB marker; identity and
recorded status counts are checked but do not establish immutable
provenance. No version inference from a model name is permitted.

## Expected source identities

Each emitted ordinary finding is a revision-level singleton identity
(`geo.imported.<review-id>`, exact geo version ID). Existing source
labels/statuses and all original evidence/affected cells, wells and
layers are mapped by #767's review inventory. Affected populations are
not separate emitted rule instances. Missing/extra identities are
reported even when counts match. Duplicate identities/refused metadata
are rejected.

| Source family | Emission scope |
| --- | --- |
| Files (1) | One finding including changed/missing registration status |
| Grid (7) | Unavailable-grid finding if grid absent; otherwise active cells, inverted, collapsed, orientation, plus depth and cell sizes only when active cells exist |
| Properties (6) | Two PORO findings if present, PERMX and optional PERMZ ratio, NTG range if present otherwise the source's missing-NTG record |
| Faults (3) | No-fault availability record or the two aggregate fault predicates |
| Wells (3) | No-path availability or intersection; inactive-only placement warning emitted only for placed wells having no active intersection |
| Volumes (2) | Pore volume on readable grid; active-layer warning only for empty layers |

An absent grid causes the source's volume execution warning; zero active
cells with loaded PORO/PERMX/NTG causes an empty-array reduction in the
property helper. The audit expects those diagnostic identities separately
from the ordinary findings. The source runner discards an area's partial
local result list if its function raises. Other execution diagnostics are
reported as unexpected and do not erase expected findings. Missing expected
diagnostics are themselves unresolved. Exact matching of the expected
diagnostic emissions is not evidence of a successful QC run. The source
also falls back to every cell for property checks when the grid is absent
and can report a passing intersection when loaded paths have no placements
on an absent grid; these behaviors are preserved, not elevated to proof
of geological validity.

A missing ordinary emission can be normal for a conditional or missing
source population; it is never interpreted as policy applicability or a
pass. No severity or new scientific thresholds are assigned. This audit
does not compare numerical results, validate affected-population identity
content, verify source bytes, approve mandatory applicability, persist a QC
receipt or authorize an engineering decision. Unexpected source shape is
refused rather than interpreted as an absent population.

## Tests and documentation

Run `python -m unittest -v tests.test_geo_import_scope_audit tests.test_geo_policy_review`.
The new tests exercise the real notebook loader against a minimal SQLite
capture and actual GRDECL, the actual imported notebook helpers and summary
writer, both units, all 22 finding families across synthetic captures,
partial/inactive grids, empty/missing populations/readable and unreadable
grid, no active cells, missing/duplicate diagnostics, same-count identity
substitution, route/revision/count drift and no mutation. Existing review
tests pin the imported source file and check legacy label ambiguity. No
field-model accuracy, live engineering qualification or deployment
validation is claimed.

Docs impact: Engineering Methods and References (source coverage and
limitations), Developer Guide (independent revision scope comparison),
Test Cases (conditional emission and negative identity cases) planned.
No user-visible command, output contract or troubleshooting procedure
changes. No Google Drive master edits or approval.
