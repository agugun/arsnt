# Atomic validated fluid draft unit of work (#689)

This follows #685/#686's finding that standalone model creation and table
writes commit one operation at a time. It delivers an internal Core draft
operation, not a public protected invocation, source admission, policy
acceptance, automatic approval or adoption. #680 remains responsible for
adopted baseline semantics.

## Contract

`models.create_validated_fluid_draft(con, model_name, header, tables,
expected_latest_version_id=...)` accepts already-admitted numerical rows
for a narrow explicit live-oil/dry-gas black-oil profile (METRIC or FIELD,
OIL/WATER/GAS). Only explicit physical header fields and PVTO, PVDG, PVTW,
DENSITY, RSVD/PBVD tables are accepted; no caller source links, identities,
status, description/spec/tuning claim, QC report, or actor. It refuses
nonfinite/nonnumeric row values, noninteger region/saturation markers,
unknown columns, database constraint failures and legacy validator errors.
This is not the production approved policy or general evidence-admission
parser; source/profile coverage, input provenance, resource limits, trusted
workspace and output binding remain independent prerequisites.

One owned `db.transaction` obtains BEGIN IMMEDIATE. The caller supplies the
exact expected latest revision ID (None for no existing revision). Core
reads the latest version of the named model under the writer transaction and
refuses a stale expectation; it inserts a new version and rows through the
same locked implementations used by the existing standalone functions,
validates the actual stored data, and commits or rolls back all rows. The
response contains a draft identity and legacy validator result only after
successful COMMIT. Warning observations are not acknowledgments. No update
to earlier versions, approval table, deck, study, initialization or
adoption. Earlier calls `create_version` and `write_tables` still own their
individual transactions; a failed nested BEGIN leaves the caller's
transaction alone. Validation/row state reads now occur inside their
transaction, not before it. No existing caller is redirected to the new
function, and #686's standalone failure observation is retained.

Two concurrent requests with the same expected latest revision cannot
both create a draft. If the caller loses the response after commit, repeating
the same expectation is refused as stale, not treated as successful. This
prevents blind duplicate creation; it is **not** a durable request-ID receipt
or authenticated retry lookup, nor does it bind same-ID edits to a prior
draft, study, source or policy snapshot. Explicitly refresh and reconcile
current data; do not automatically change the expectation and retry. A
protected invocation needs exact source/target and request identity, bounded
input/admission, retained outcome and cancellation semantics. No security,
provider or platform qualification from this change.

## Regression

`tests/test_atomic_fluid_draft.py` exercises actual temp SQLite Core
databases: successful complete commit and stale retry refusal, mandatory
legacy validation, missing required table, invalid/untrusted header/status
and numerical rows, injected late table failure, deferred COMMIT failure,
unchanged historic legacy-approved version/approval, concurrent same
expectation, failed nested BEGIN. No approved policy or engineering claim.

Local partial source checkout: 9 new tests plus 15 transaction/linked
persistence regressions on main, and 7 supplemental #686 standalone
rehearsal tests — 31 passed, compileall passed. #686 is independent and
need not merge before this change. Full repository CI pending, no actual
NeqSim/OPM or native Ubuntu isolation test. The new operation has no CLI,
MCP, Studio, model-build integration or permission changes; production
acceptance remains locked.

Docs: Developer Guide (atomic draft ownership/retry), Test Cases (rollback
and stale/concurrent regression) and Troubleshooting (refresh after unknown
outcome) planned; user workflow and engineering methods unaffected. No
master edits.
