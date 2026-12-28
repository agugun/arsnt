# Declared read-only fluid acceptance preflight transport (#604)

M0A / #446 and #439. Builds on merged #601 (read-only acceptance preflight),
#598 (draft evidence registration), #590 (warning intent binding) and
Studio #256 (local drafts). Independent of the pending receipt CLI #603;
uses already merged registry implementation. No Studio or schema changes.

See [Studio contract](../studio-contract.md#read-only-fluid-acceptance-preflight-604).
Core owns request validation then the existing `read_preflight` captures
registered history, current source rows/artifact registry and legacy guards
in one read-only SQLite snapshot. The stdin request has an exact versioned
structure with the displayed revision/review/inventory and raw warning
intents. Refuse extra/duplicate keys at every nesting level, invalid
UTF-8/Unicode, nonfinite or incorrect data, blank/false/duplicate intent
and oversized input (256 KiB total, 512 intent records); validate before
loading workspace configuration. Limits are transport bounds, not a
change to numerical/engineering policy. No automatic truncation,
caller-supplied actor or acceptance flag. Stdin is used instead of
command-line arguments or a temporary file to avoid their obvious
exposure; caller/host may still log stdin and output, so no promise of
confidentiality. The response never echoes justification text; the
canonical Core intent batch digest binds exact text and evidence and
is sensitive to a changed rationale. It is not an authenticated decision.

Return exact registered receipt and current scope/inventory bindings,
legacy guard state and blockers, selected intent evidence, explicit
source check as of capture, fixed acceptance disabled/not evaluated.
All original blockers persist, including mandatory failures and warnings
with valid draft intent. Missing/orphan/corrupt/stale evidence and invalid
requests refuse the whole command (stderr only). No artifact creation,
file writes, DB upgrades, persistence of draft intent or warning
acknowledgment. Future decision preparation/writer must revalidate the
approved complete rule policy, exact receipt, current sources, legacy
identity and human authorization transactionally; no Studio-side
severity/approval calculation or new user-required step.

## Verification

Base Core `12fa14c0969a804154039164fe6234f664f1556a` (merged #601).
Synthetic Core six-scope review: stored PVT rows and registered lab payload
with exact immutable registered receipt. Actual subprocess CLI and
declared schemas, identity and exact batch bindings, order independence,
changed rationale digest, no text echo, unchanged SQLite/store, strict
request framing/types/size/refusal, empty and partial intent, stale stored
and lab sources, tampered receipt, unregistered orphan and legacy guard
regressions. No real field data, simulator or approval.

Initial focused run: 50 passed, 3 dependency deprecation warnings (before
adding empty-intent and missing-workspace CLI tests). Command:
`python -m pytest -q -n 2 tests/test_fluid_preflight_transport.py
tests/test_fluid_acceptance_preflight.py`.

Final broad regression: **557 passed, 1 skipped, 3 warnings** in 36.12 s.
All `tests/test_fluid*py` except NeqSim-dependent pipeline, plus QC
snapshot/policy, legacy review readiness, contract, Core M5 contract/
provenance/packaging, data server and well file tests (`-n 2`).
The existing `test_review_open_json_line` skips without optional
`opm.io`; warnings are pytest/anyio plugin deprecations. Python 3.12,
pytest 9.2.0, xdist 3.9.0, mcp 2.4.1, Plotly 7.3.0.

Docs impact: User Guide (preflight in later contextual workflow),
Developer Guide (contract/request and currentness), Test Cases and
Troubleshooting (refusals), planned. The protected Command Reference
requires explicit maintainer authorization, original guide edits not
performed. Full paired UAT and independent review remain pending.
