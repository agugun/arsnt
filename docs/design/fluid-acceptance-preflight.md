# Read-only fluid engineering acceptance preflight (#600)

M0A / #446 and #439. Builds on merged #588 (immutable six-scope evidence),
#590 (draft warning intent binding) and #598 (registered receipt). This is
an internal diagnostic before the future authorized decision transaction,
not a public eligibility, workflow or approval operation.

## Workflow

`arsnt.fluid.acceptance_preflight.read_preflight(cfg, version_id, review_id,
expected_inventory_sha256, intents=())` takes the exact displayed inventory
identity and raw confirmed warning intents. It does not accept a caller
assertion of a registered receipt, approved profile, actor or eligibility.

Pin the existing configured storage, open without creation/upgrades in
read-only/query-only mode and start one SQLite read transaction. Verify
schema, exact canonical registered bundle/receipt, capture the current
stored tables plus notebook artifact registration, and read the unchanged
legacy review readiness guards in that same snapshot. No separate live
source/legacy DB reads, orphan adoption or registry updates. Reuse detached
fluid source projection outside the transaction, verify associated lab
file bytes, rebuild all six scopes, compare inventory hash and entire typed
capture to the historical registered bundle. Refuse a different current
capture, missing/ambiguous/corrupt registration, wrong displayed digest or
invalid warning intent batch; do not repair or fall back.

Return immutable receipt, full draft inventory (including scope/run/snapshot,
catalog/profile and source identities), validated intent batch, current
legacy status/submission/report identity/guard and open change comment IDs,
and draft blockers with exact scope/rule/finding IDs. Every original
mandatory and material warning blocker remains present; a matching
justification is simply flagged as a draft intent, never a real
acknowledgment. Legacy approval guards are reused, not replaced. A legacy
guard pass does not imply engineering eligibility or authenticated review.

Always return `engineering_acceptance: not_evaluated` and
`acceptance_enabled: False`: the approved production catalog, verified
complete engineering coverage, and authenticated human authorization are
still absent. Do not reinterpret a draft scope pass or lack of mapped
blockers as acceptance. No rule changes, numerical tolerance changes,
decision records, direct Studio database writes, CLI/MCP contract additions,
schema migration, or automatic QC/acceptance hooks.

## Consistency boundary

The SQLite snapshot identifies the captured database state, not the latest
state at response time. The Core-controlled filesystem is not part of a
SQLite transaction: receipt, lab payload and legacy report bytes are
verified at their respective reads, not under a global filesystem lock.
Changes afterwards can invalidate the result; this read must never become
a token trusted by a future writer. The authorized decision transaction
must revalidate source, rule/profile authority, exact human review and
legacy submission identities, warnings and all gates atomically before
committing. No user-supplied actor or fabricated acknowledgment is created
here. Full decision persistence, baseline adoption and integrated
initialization remain separate work.

## Verification

Base: Core `9ea657ef7362636b393a4d500596dcc65e971c92` (merged #598).
Synthetic Core six-scope capture, no field data, no simulator run.
Focused tests verify exact current receipt, all warning intents preserved
without clearing blockers, partial/invalid/duplicate intents, stale stored
or laboratory source, tampered bundle/registry, incorrect digest, old schema,
unregistered orphan refusal, exact unchanged DB/file content, one shared
query-only transaction, legacy guard pass, tampered legacy report and
open change comment failure. Initial focused run: 11 passed (before adding
the report tamper assertion); pytest 9.2.0 produced an anyio plugin
deprecation warning.

Final regression: **498 passed, 3 warnings** in 25.39 s (pytest/anyio
plugin deprecation, no failures). Python 3.12, pytest 9.2.0, xdist 3.9.0,
Plotly 7.3.0, mcp 2.4.1. Run all `tests/test_fluid*py` except the
NeqSim-dependent `test_fluid_pipeline.py`, plus QC snapshot, policy, review
readiness, M5 Core contract/provenance gates, data server and file/well
tests with `-n 2`. No full release suite or field accuracy claim.

Docs impact: Developer Guide (preflight and consistency boundary), Test
Cases (the synthetic and regression tests), Troubleshooting (refresh/refusal
and policy blockers), all planned. No original guide or Command Reference
edits; independent review, CI and full paired SPE1/SPE9 UAT remain pending.

## Exact locked decision-target revalidation (#627)

The read-only public preflight and its declared v1 transport are unchanged.
Split source capture and projection into shared internal operations.
`ReviewedDecisionTarget` contains only the displayed revision/review ID,
inventory digest, registered receipt file ID/digest, and legacy QC report
ID/digest and exact submission timestamp. None is a credential, actor,
authorization, eligibility assertion or reusable preflight result.

`_locked_decision_preflight(cfg, target, intents)` is an internal transaction
building block, not a CLI/MCP command or production decision entry point.
Open the existing current-schema DB without creation or upgrade, acquire
`BEGIN IMMEDIATE`, then recapture and verify the actual registered bundle,
current sources and legacy review guard on the same connection. Match the
complete reviewed receipt and submission identities; even manual review IDs
cannot let an old submission be reused after resubmission with the same
report. Reproject all scopes and bind warning intents under the writer lock.
Refuse stale, corrupt or non-reviewable submissions and legacy guard failures.
The context retains the lock through subsequent caller checks and rolls back
on an exception. No production caller, mutation or decision is added.
The result still contains every draft mandatory/material blocker and the
three production-authority blockers, even with valid warning intents.

A future authorized decision service must use the same transaction for
authorization, approved catalog/profile and completeness verification,
real acknowledgment construction and decision persistence. It must address
Core-controlled file consistency: SQLite's writer lock does not lock
external report, lab or bundle bytes against a filesystem writer.
Do not expose or use this helper as an approval action until those outstanding
requirements are satisfied. No schema, numerical rule, legacy approval,
Studio or Command Reference change. Developer Guide (transaction boundary),
Test Cases (exact identity, contention and rollback), Troubleshooting
(refresh behavior) planned; originals not edited or approved. User Guide and
Engineering Methods not affected.

Verification base: Core main `34282a8741a45b7e1a9ffe337a391285687fbdbd`,
merged #625 and M3 #626 changes outside this slice. Tests exercise actual
synthetic manual and automatic six-scope receipts, legacy same-report
resubmission, receipt/report ID and digest mismatches, invalid target and
warning intent inputs, tampered evidence, open change comment and rollback.
The test uses a separate SQLite connection with timeout zero to confirm that
a second writer cannot begin during projection or the yielded transaction,
and can acquire the lock after release. No field data, simulation or UAT.

Final focused regression: **199 passed, 5 warnings, zero skips** in 41.00 s,
Python 3.12.16, pytest 9.2.0, xdist 3.9.0, MCP 2.4.1 and Plotly 7.3.0.
38 new parameterized tests and 161 existing tests:
`tests/test_fluid_locked_preflight.py`, `test_fluid_acceptance_preflight.py`,
`test_fluid_preflight_transport.py`, `test_fluid_auto_qc.py`,
`test_fluid_auto_qc_lifecycle.py`, `test_fluid_review_registry.py`,
`test_fluid_review_receipt_transport.py`, `test_review_readiness.py`,
`test_qc_policy.py` and `test_data_server.py`, under `tests/`,
with `python -m pytest -q -n 4`. Warnings were anyio pytest plugin
deprecations. The initial test fixture selected an unrelated report; the
corrected fixture links the exact lab payload. The initial broad run also
encountered an installed MCP 1.x dependency; installed the declared 2.x
dependency, then ran the complete selected suite successfully. Compile and
changed-file whitespace checks passed. Source subset from GitHub, not the
whole release suite. CI, review and UAT remain outstanding.

## #793 hardening — supersedes the yielding single-target helper

The former private context manager exposed a writable transaction to its
caller despite non-authorizing results. Source search at the pinned main
identified test and documentation consumers only. It is removed; use
`read_locked_decision_preflight(cfg, target, intents)` for the same exact
single-target diagnostic. It obtains the writer lock, sets SQLite
query_only, revalidates capture and legacy guard within the lock, and returns
only detached data after transaction/connection cleanup. No callback or
connection escapes, including on refusal. The complete-warning batch
diagnostics retain their existing behavior.

The updated tests attempt the real legacy models.decide against the
diagnostic's read-only connection and check that the DB/registered files,
approval rows, closed connection and released writer lock remain unchanged.
All unconditional authority and coverage blockers remain. This closes an
accidental internal write route, not a security boundary against a same-UID
process able to open its own database or disable SQLite protections. Existing
legacy operational approval routes are unchanged, not promoted to trusted
engineering acceptance. Future protected writer needs a separately reviewed
authority boundary, policy, immutable current evidence and atomic proof.

Local #793 verification: 50 selected test bodies passed using a stdlib direct
runner against pinned partial source, real SQLite, actual manual/automatic
review receipts, the legacy decision writer and unchanged batch diagnostics.
The local interpreter lacks pytest/Notebook packages: the runner supplied
fixture/decorator/raises helpers and import-only notebook placeholders; no
selected test executes those notebook functions. This is not a full pytest
run. Compilation of changed Python files passed; full CI pending. The legacy
separate decision regression checks recorded reviewer provenance remains
historical and engineering acceptance stays not_evaluated. Developer Guide
and Test Cases updates planned; no master edits.
