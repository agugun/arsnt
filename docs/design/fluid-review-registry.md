# Register draft fluid review evidence receipts (#597)

M0A / #446 and #439. Builds on merged immutable bundle #585/#588; independent
of warning intents #589/#590. Do not equate registration with engineering
approval, currentness or a complete approved QC catalog.

## Internal lifecycle

`arsnt.fluid.review_registry.register_current(cfg, version_id, review_id,
expected_inventory_sha256)` pins the configured storage locations and checks
the current workspace schema (never creates a DB or silently upgrades it).
It owns a SQLite BEGIN IMMEDIATE transaction. A separate read-only Core
capture under this writer lock verifies the displayed inventory, publishes
the exact immutable draft bundle and verifies its canonical bytes. No
competing database writer can alter captured rows or registry metadata between
capture and receipt registration. File-based dependencies can still change
after capture; decision-time freshness is a separate check.

Use schema 27's existing file registry, not a new migration. The deterministic
bundle path must be canonical and not symlinked; the one allowed record
contains the full file SHA-256, verified size, neutral kind `other_input` and a reserved,
canonical version-1 receipt note binding the exact fluid revision ID, review ID
and inventory digest. Generic file registration refuses that reserved note
prefix and canonical bundle paths (including unregistered orphans). The
legacy QC report gate rejects the neutral kind, so a receipt cannot substitute
for the actual engineering report. An arbitrary file, caller-provided receipt or ambiguous/conflicting/
foreign registration must not be adopted. An existing record is verified before
any retry and is never silently repaired or overwritten. No approval, model
version, report link, rule, warning or baseline changes are made.

`load_registered(cfg, version_id, review_id)` opens a read-only connection,
looks up exactly that path (never scans or adopts unregistered bundles),
validates note/kind/size, file hash and reconstructed inventory/evidence.
Returns the registered receipt with its Core file ID and the historical
typed review. The historical capture remains loadable after inputs have
changed, provided its original stored bytes remain intact.

Atomic file publication and SQLite commit are not a distributed transaction.
If DB insertion/commit fails after publication, an unregistered immutable
file can remain. It is not usable through the registered loader; identical
fresh capture can register it later. Changed content for the same review ID
is refused. No automatic deletion, repair or garbage collection. The
Core-controlled filesystem must support atomic hard links; file/directory
durability limitations from #585 remain.

## Authority and future integration

The file registry is a durable audit binding, not a security boundary against
direct DB editing or older clients that do not know the reserved note. Current
generic register API cannot assert receipt metadata; nevertheless a registered
file is not an authenticated human decision or independently authenticated
source. Future authorized decision transaction must independently revalidate
the current exact source/inventory, verified file receipt, approved catalogs/
profiles, human actor, explicit warnings and existing stricter guards.
No public CLI/MCP operation, engineering acceptance, auto-QC hook, or new
schema in this slice. Dedicated decision records and authenticated human
authorization still remain.

## Verification

Core base `67eeef6360f5aed04c95b50f413d25125e4cbfe6` (merged #588).
Python 3.12, pytest 8.4.2, pytest-xdist 3.9.0, Plotly 7.3.0, mcp 2.4.1.
Disposable Core synthetic fixture from `tests.test_fluid_review_store.capture`
(stored fluid rows and registered lab payload). Tests verify exact registration
and historical read, unchanged approvals/model versions/schema, read-only
reload, changed stored/lab sources, concurrent retry, writer lock during
capture, rollback/orphan recovery, generic reserved-note/path refusal, legacy QC report refusal, foreign and
ambiguous records, digest/size/note/file/symlink tamper refusal, old-schema
refusal and stale initial registration.

Initial focused run:
`python -m pytest -q -n 2 tests/test_fluid_review_registry.py
tests/test_fluid_review_store.py tests/test_qc_snapshot.py
tests/test_fluid_review_transport.py tests/test_fluid_review_inventory.py
tests/test_review_readiness.py tests/test_m5_core_contract_gates.py`:
109 passed (before adding two further lock/stale tests).

Final broad regression: 473 passed (26.22 s), all fluid tests except
NeqSim-dependent `test_fluid_pipeline.py`, plus QC snapshot, QC policy,
review readiness, M5 Core contract gates, data server and well file tests.
The required lasio dependency was installed before the final run.
Neutral receipt kind and reserved path refusal were included in this run.

Docs impact: Developer Guide (transaction and provenance), Test Cases,
Troubleshooting (orphan and conflict recovery), all planned. No original
guide or Command Reference edits. No full release/UAT or field accuracy claim.
