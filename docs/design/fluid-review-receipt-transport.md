# Declared draft fluid review receipt transport (#602)

M0A / #446 and #439. Builds on merged #598 (registered draft receipts);
independent of #601 (preflight). Studio #256 can collect exact draft warning
intents; it must not write the engineering DB or submit them as decisions.
This slice exposes the receipt operation only (not acceptance or warning
intent submission). No Studio changes.

See [Studio contract](../studio-contract.md#draft-fluid-review-receipt-registration-and-historical-lookup-602).
The transport reuses the existing registry's explicit Core-owned registration
and verified historical load rather than creating new storage or a second
write path. Both commands require the exact displayed inventory SHA-256,
positive revision ID and nonblank review ID; no input file path, file ID,
reviewer or caller-supplied receipt. The same v1 response carries the exact
registered receipt and distinguishes whether source matched as of registration
capture or was not checked for a historical read. Contract revision 1 and
schema 27 are unchanged; callers must capability-detect the additive commands.
Existing `review-data` / `review-evidence` reads remain read-only. Registration
requires explicit user-authorized workflow action, not automatic on viewing.

The neutral file kind and registry note/path guards from #598 remain intact.
Nothing updates approvals, model versions, report links, review feedback,
rules or warning disposition. A failed DB registration may leave an immutable
unregistered file; verified receipt lookup refuses it. The exact same fresh
retry can register it. No automatic repair, cleanup, implicit upgrade or
arbitrary lookup. No human role asserted; a verified receipt is not an
authenticated decision, approved rule catalog, or freshness guarantee after
capture. Future Core decision preparation should use the approved policy and
preflight and recheck exact identities in the final authorized transaction.

## Verification

Core base `6d92ef094fd2de2348b86777d59e5d70c807d38c` (merged #599, #598).
Synthetic six-scope Core review with stored PVT tables and registered lab
payload; no field data or simulator execution. CLI subprocess round trip
from summary to registration and receipt with actual `python -m arsnt.cli`,
contract/schema checks, exact registry digest, neutral QC-report refusal,
unchanged model/approval/feedback rows and unchanged bytes on lookup/retry.
Parametrized stale stored/lab, foreign/ambiguous/corrupt/missing receipt,
wrong digest, old/missing workspace and invalid input refusal. Inject a
transaction failure then verify only exact fresh retry may recover the orphan.
Initial focused run: 12 passed, 1 dependency deprecation warning.

Final broad regression: **517 passed, 1 skipped, 3 warnings** in 25.21 s.
All `tests/test_fluid*py` except NeqSim-dependent pipeline, plus QC
snapshot/policy, review readiness, contract, M5 Core contract/provenance/
packaging, data server and well file tests (`-n 2`). The existing
`test_review_open_json_line` skips without optional `opm.io` (verified
separately with `-rs`); warnings are pytest/anyio plugin deprecations.
Python 3.12, pytest 9.2.0, xdist 3.9.0, mcp 2.4.1, Plotly 7.3.0.

Docs impact: User Guide (future integrated receipt lifecycle), Developer
Guide (declared capability and registry boundary), Test Cases and
Troubleshooting (refusals/retry), all planned. Command Reference addendum
requires explicit maintainer authorization; original guides unchanged.
No full release CI or engineering UAT claimed.
