# Issue #580 — Summary-first fluid review CLI

## Scope

Base: Core main `838fd43f1e988a0143edcc1a17ad7ddfce4e3d07` (#575). Independent of #577's internal full envelope. The two additive commands and schema declarations are described in `docs/studio-contract.md`. No Studio changes, schema migration, acceptance, policy activation, persistence, or existing compatibility change.

- `fluid review-data <version_id> --review-id ID --json` returns six-scope draft inventory and exact digest without transmitting the six evidence bodies.
- `fluid review-evidence <version_id> --review-id ID --scope SCOPE --inventory-sha256 SHA256 --json` recaptures once and returns one canonical evidence document only if the whole inventory digest matches. Stored-source, lab artifact selection or byte changes and review identity mismatches refuse on stderr. Caller must refresh summary and discard late responses. No evidence-less pass or approval.
- Each call still constructs all six scopes in memory; scope size, time, and field scalability not measured. Do not claim bounded capture or constant memory. No freshness guarantee after capture. Studio integration should use background requests and retain exact source pointers. No new direct DB access.

## Test evidence

```sh
python -m pytest -o addopts='' -q tests/test_fluid_review_transport.py tests/test_fluid_workspace_review.py tests/test_fluid_review_inventory.py tests/test_fluid_qc_contract.py tests/test_contract.py tests/test_review_readiness.py
```

91 passed, 1 skipped (existing review-open test requires opm.io), one anyio pytest plugin deprecation warning. Initial run had one unrelated contract test import error due to missing required MCP 2.x; installed project-required mcp 2.4.1 and reran successfully. Also installed pytest/plotly. Actual six-scope summary and independent scope retrieval compared to Core producer evidence; refusals for changes in stored rows, lab bytes, selected registry artifact and review ID; invalid scope/digest/revision/workspace; no database/file changes. Full CI and engineering UAT pending.

## Documentation impact

- Developer Guide / versioned Studio contract: source contract updated in docs/studio-contract.md; planned original update, blocked pending owner authorization.
- User Guide / fluid review: new read-only commands, no new Studio steps yet. Flag protected Command Reference for owner review, do not directly edit original.
- Test Cases / review transport: exact local command/results above; planned, protected original blocked pending owner authorization.
- Troubleshooting / evidence stale or unavailable: refresh summary on stderr refusal, never override digest. Planned, protected original blocked pending owner authorization.
- Engineering Methods and References: not affected (no criteria, tolerances, or algorithms changed).

Next: native Qt Studio summary and evidence inspection with capability detection, background execution and strict identities. Engineering acceptance remains not evaluated. No original Google Docs edited.
