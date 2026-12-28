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
