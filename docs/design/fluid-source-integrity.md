# D3 — registered source integrity and renderer evidence (#635)

This is an independent M0A increment, not an acceptance gate. The source
integrity diagnostic is a backend building block; it is not yet included in
the current fluid review receipt, automatic capture, CLI, MCP or Studio.

## Registered inputs

The existing import pipeline first parses the source deck, then registers the
top-level deck and assigns its file ID to the imported model revisions. Thus
the registered digest is not an authenticated snapshot of everything the
importer consumed at parse time. Other source files may be linked through
`fluid_version_sources`.

`arsnt.validators.fluid_source_integrity.read_source_integrity(con, version_id)`
reads exact revision identity and the registered file relations in a single
SQLite read transaction, preserving a caller-owned transaction. It compares
each distinct local file's registered kind, size and SHA-256 with a streaming
read of actual bytes. A file linked in both roles is inspected once. Evidence
includes IDs and registered/observed hashes and sizes, not file paths or
contents. It never repairs, registers, writes or approves a model.

| Observation | Result |
| --- | --- |
| All registered ordinary files match the captured hashes and sizes | Pass for registered bytes only |
| Imported model lacks its source-deck reference, file missing, registry entry absent, wrong kind or bytes changed | Fail |
| Missing valid digest/size, unreadable or nonordinary file, relative registry path, changed during read | Not evaluated |
| Built model has no registered sources, or demo origin | Not evaluated unless an explicit failure exists |

Only ordinary files are read; a final symlink, directory or FIFO is refused.
Opened file metadata and path metadata are checked before/after hashing to
detect ordinary concurrent changes. This is a point-in-time observation, not a
filesystem snapshot or a guarantee against malicious concurrent IO. No
cross-transaction freshness or authority is asserted. Missing registered
source-deck reference is distinct from the presence of unrelated linked files.

Always out of scope: transitive INCLUDE closure (even if the root hash
matches), import-time snapshot, derivation of PVT values, lab/case dependency
completeness, simulator acceptance, and engineering acceptance. A passing
registered-source result does not prove any of these. Before production use,
bind exact source and dependency evidence to the review identity, revalidate
it in the authoritative decision path, and record how imported data was
derived from the exact captured inputs. Existing locked preflight is unchanged.

## Renderer observations

Synthetic SQLite fluid revisions with built and imported origin labels,
OIL/GAS with and without WATER, two PVT regions, live oil and dry gas tables
are passed to the actual `arsnt.deck.render.render` function. This exercises
stored model shapes, not the component generation or import parser pipeline.
Assertions check exact RUNSPEC families/switches and NTPVT, PVTO branches,
PVDG record counts and WATER table presence; repeat render is deterministic
and the stored fluid object is unchanged. Cross-unit checks cover pressure,
Rs, Bg, compressibility and density in both directions with independent
conversion constants (renderer numeric formatting accounted for).

One negative observation explicitly establishes current behavior: the renderer
emits nonempty PVDO/PVTG alongside PVTO/PVDG even when DISGAS is on and VAPOIL
is off. This is not evidence of valid solver behavior and must not be accepted
as a supported family. In addition, `pvt_regions` derives NTPVT from PVTO,
PVDG and PVTW only, so PVDO/PVTG/DENSITY-only region expansion is not
established. No renderer changes or expanded support are made under this PR.
These limitations are reasons to keep wet gas and alternate-family
configurations outside the currently proposed candidate boundary.

The fixtures only exercise fluid text emission; they are not complete runnable
reservoir cases. OPM Flow executable unavailable locally. The next solver
checkpoint requires actual SPE1/SPE9 (or approved synthetic complete case)
input, root and INCLUDE snapshot, built/imported case paths, exact input/run
identity, parser/Flow result and numerical comparison. Do not infer these
from a text test.

## Local tests and documentation

The new focused suite (`test_fluid_source_integrity.py`,
`test_fluid_renderer_evidence.py`) passed 30 tests. A broader regression
of all available fluid test modules except the NeqSim-dependent pipeline,
plus `test_qc_policy.py`, passed 596 tests; one additional focused rerun
verified expanded cross-unit assertions. Pytest plugin deprecation warnings
only. PR is independent of #634, so this regression is against its base,
not the new header-policy candidate. No solver, full-suite or field-model
validation claim.

Developer Guide (registry diagnostics and later integration), Engineering
Methods (renderer and provenance boundary), Test Cases (actual fixtures),
Troubleshooting (missing/changed input) and User Guide (future source
revalidation) are planned for verified master review. No master edits or
production policy approval.
