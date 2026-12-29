# Minimum Core operation boundary (M0A #685)

Status: candidate inventory and non-authorizing draft split rehearsal, not
an enabled dispatcher, public API, permission policy or security certification.
Owner requested both the minimum safe operations and compute/persistence split
within Step 1, in parallel with #679/#681 and #682/#683. Source baseline
`e0f8d1e523c808342dd416061a17c0e622af82bc` (merged #677).
#680 owns adopted-baseline changes; #684 owns SPE1/SPE9 OPM verification.

## Minimum operation families for the normal no-AI SPE1 workflow

These are *capabilities* to preserve behind checked Core operations, not
new endpoints, command names, grants or a claim that current sources are
already isolated. Default deny outside this inventory; retain existing
public CLI/Studio contract. Core selects workspace and writes authoritative
state; user/agent supplies only bounded engineering intent or data.

| Family / existing source | Untrusted computation or presentation | Core-owned operation and constraints |
| --- | --- | --- |
| Study/data setup: `cli.cmd_study`, `core/studies.py` (`init_study`, `start_task`, `complete_task`, requests/checks), DataService load/check methods | Input parsing, import inspection and candidate data preparation | Create study, scoped task transitions, admit checked data into study, record provenance and dependency state. Do not accept arbitrary task result JSON as a trusted transition; existing result checks apply. |
| Input admission: `core/files.py`, DataService `register_file`, model pipelines, deck import/capture | Files (including deck root/INCLUDEs, workbook, logs, grid arrays) in untrusted staging | Admit bounded bytes from scoped ingress, reject unsafe paths/links/races, immutable Core-owned copy and digest, allocate file IDs. Do not turn arbitrary registering paths or worker-supplied hash into trusted provenance. |
| Model draft: `core/models.py` (`create_version`, `write_tables`, `update_draft`), fluid/geo/res/well pipelines | Fluid EOS/table generation, geo grid/property calculations, SCAL/rock arrays, well trajectory/schedule calculations | Bind exact input and expected model/revision, allow only kind-specific typed header/table/asset fields, create new draft or edit eligible draft, validate constraints. No caller-selected SQL, version/status fields, arbitrary file IDs or roles. Commit/rollback and idempotency contract still to be designed for complete drafts. |
| QC and submission: `models.run_validator`, `models.submit_for_review`, DataService `run_qc_notebook`, `submit_for_review` / capture, `notebooks/runner.py` | Produce plots/reports in a separate compute context from immutable snapshot/export; free-form investigation is untrusted | Recompute mandatory deterministic checks from actual stored exact revision, bind admitted QC bytes and lifecycle to that submission, reject unverified/stale results. Return to draft only via existing guard. No automatic trusted approval, caller waiver, or assignment of QC pass. Notebook kernels must not have protected DB access. |
| Review/readiness: `cli.cmd_review_readiness`, `cmd_fluid_preflight`, `cmd_fluid_review_receipt`, `cmd_*_qc_data`, `core/studies.status`, DataService read methods | Display plots, warnings, evidence and proposals; AI explains/suggests | Scoped bounded read-only projections/export with exact IDs and digest, no arbitrary SQL or direct writer file path; read-side migration/audit must not silently cause unrestricted writes. Trusted review/display and actual policy checks are a later step. |
| Component decision: `models.decide`, reviewer DataService `approve`/`reject`, legacy auto-approval | Prepare exact targets and warning intents; no approval from compute/AI | Separate explicit engineer-only purpose, current policy/authority/replay checks and atomic writer. Existing legacy status never implies trusted engineering acceptance. #651, #673, #675; no live changes here. |
| Adoption: study task results and #680 | Select/recommend working revision | Explicit owner-approved replacement, preserve existing baseline and runs; first-adoption exception only as defined by reviewed #680. Actor and scope checked in future trusted route; no coupling to compute. |
| Assembly: `cli.cmd_deck_build`, `deck/build.py`, DataService `create_deck`/`add_deck_file`/`set_deck_status` | Render deck and run checks on immutable component snapshot in compute context | Core resolves exact eligible/adopted versions and immutable artifact bindings, creates candidate deck, validates source/results, records status. No caller-selected validated status or arbitrary executable. |
| Initialization: `cli.cmd_deck_init`, `deck/init_view.py`, `deck/init_review.py` | OPM time-zero calculation, native visualization over scoped immutable export | Admit exact-result output and re-evaluate mandatory QC, record current view; initialization acceptance is a separate explicit engineer decision bound to case/view. No component proof reuse. |
| Run/results: `cli.cmd_run`, `cmd_runs`, `sim/runner.py`, `servers/sim_server.py`, `cmd_results_qc_data` | Flow execution outside writer context, bounded job folder, plot and view results | Validate exact accepted initialized case and run authorization, reserve run ID and bounds, control lifecycle/ingest/verify immutable outputs and failure/cancellation. No redundant engineering approval for unchanged accepted initialized case; execution control distinct. |

For a first vertical slice, only **bounded fluid draft row admission, new
draft version creation, deterministic legacy validator, and draft readback**
are exercised. The larger inventory is source-derived, not a proof that
these operations are safe to expose as currently implemented. Source audit:
`fluid/pipeline.build_fluid_model` stages characterize/tune, simulate,
generate tables, register/create/write/validate, run QC and submit; it
passes the configured DB path into notebook execution. Geo, rock and well
pipelines similarly mix compute, file registration and Core writes. In
`servers/data_server.py`, the service owns a writable connection and
supports free-form investigation notebooks. This is exactly why allowing the
whole DataService/CLI under a protected writer role is not viable.

## Explicit exclusions from a routine writer invocation

No arbitrary Python/notebook/shell, caller-selected executable/config, direct
SQL, arbitrary table/columns, raw file-system operations, study status
override, legacy auto-approval promotion, decision/adoption/init review,
unbounded export, restore/migration/clean, credential management or permissions.
Protected maintenance and authority enrollment/recovery require their own
reviewed owner-only operations. Existing commands outside this minimum
must remain available in their ordinary context; do not silently disable
legacy functionality or elevate it to trusted eligibility. Extend the
allowlist only after source review and negative tests.

## Concrete fluid draft split rehearsal

`tests/test_fluid_compute_persistence_split.py` extends #683 independently.
A separate non-root fixture subprocess computes synthetic PVT rows and uses
the **real Core legacy fluid validator** in its own disposable scratch DB.
It has no candidate writer DB path/connection supplied (fixed script,
minimal environment, closed inherited FDs). It sends only bounded typed
row data, with fixed four-table METRIC black-oil fixture profile. The
parent checks schema, finite types, row/byte bounds and duplicate keys,
and independently writes and validates the exact proposal in a second
scratch DB before any writer side effects. It then invokes existing
`models.create_version` and `models.write_tables` on a separate temporary
writer DB and reruns the real validator after persistence.

Seven tests verify: candidate writer bytes untouched by normal compute;
exact draft rows and status; refusal of caller authority/config/path/IDs
and wrong schema/table/column/nonfinite/duplicate/oversized input; actual
physical curve validation and DB constraint failures refuse before writer
writes; and a real injected later write failure. No approval, deck,
initialization or study state is created. No QC report, source authority,
approval policy, versioned public proposal or EOS/OPM validation claimed.

**Important gap:** `core/models.create_version` and `write_tables` own
separate transactions today. A failure after creation or an earlier table
write leaves an incomplete draft; test deliberately proves this, not
atomic publication. The next implementation needs an owner-approved,
transaction-aware complete draft admission operation (or explicit staged
draft identity with cleanup/retry contract), retaining existing per-call
semantics and no implicit adoption. Coordinate #680 before shared model
changes. Protect accepted historical artifacts throughout.

The subprocess remains same UID, so this is capability/flow separation,
**not OS isolation**. The fixture's stdout capture is not a production
resource supervisor; shape checking after capture does not establish a
bounded peer-output channel. Native Ubuntu separate identities, restricted
process launch, immutable source/compute output snapshots, result provenance,
real memory/time limits and protected SQLite/file-store boundaries are
unverified. No real vendor computation/engineering UAT or production
route. Full proof requires #679 lab and protected launcher work.

Local partial-source checkout, non-root Debian / Python 3.12.16:
`python -m unittest -v tests.test_fluid_compute_persistence_split tests.test_transaction_cleanup tests.test_linked_decision_persistence_rehearsal`
— 22 passed (7 new + 15 earlier); compileall passed. CI pending.

## Next bounded implementation sequence

1. Review operation inventory with maintainer; start with draft-only fluid
   data admission, not all engineering domains at once.
2. Define complete draft transaction ownership, failure/stale/retry semantics
   and immutable artifact capture. Prove real rollback and preserve
   old drafts and historical approvals before exposing any invocation.
3. Refactor actual computation/output transfer, keeping solver and notebook
   outside protected Core context; assess native Ubuntu fixed-operation
   launcher feasibility with distinct non-admin UIDs and no service.
4. Only after Step 1 passes, select/qualify protected confirmation and
   production decision writer. Keep production acceptance locked.

Documentation impact: Developer Guide operation/privilege boundaries and
Test Cases split/rollback coverage, Troubleshooting incomplete builds planned.
User Guide and Engineering Methods unaffected. No master edits.
