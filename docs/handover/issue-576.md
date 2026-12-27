# Issue #576 — Consolidated fluid review JSON envelope

## Internal draft transport

Base: main `1e66e75f640a5d65e212d40cb1493cceb2decf6f` (#571). No import of pending #575, no command/contract declaration. `arsnt.fluid.review_envelope.build_review_envelope(inventory, previews)` returns detached JSON-only values:

- `schema`: `{"name":"arsnt.fluid_review_envelope","version":1}`.
- `inventory`: exact JSON projection of the immutable review inventory (review ID, revision ID/fingerprint, all six ordered scopes, findings, descriptions, blockers and refs); `inventory_sha256` is SHA-256 of its canonical JSON bytes (ASCII escaped, sorted keys, compact separators, no NaN). Acceptance is always `not_evaluated`.
- `evidence_documents`: one record for each supplied scope, in inventory order: `scope`, `source`, `sha256`, `canonical_json`. Decode the outer JSON, then hash the ASCII bytes of `canonical_json` directly and parse that inner JSON; do not hash a reserialized, pretty-printed or rounded document. Finding anchors are JSON pointers against that exact inner document. Missing capture has no document; incomplete capture preserves its actual recorded evidence. No new aggregate eligibility or authorization.
- The builder revalidates previews against the expected identity and compares the rebuilt inventory canonical bytes with the supplied inventory. Inconsistent inventory or preview evidence raises PolicyError. Digests demonstrate association, not authenticity, semantic correctness, source freshness, policy completeness or authorization.
- No persistence, DB/file writes, new criteria or CLI/Studio changes. Exact existing documents carry repeated stored table projections; make no bandwidth or performance claim. A small synthetic six-scope fixture (74 findings, captured lab evidence) measured 302,837 canonical envelope bytes, including 182,550 original evidence bytes. This is not a field-model payload bound. Before exposing a public command, evaluate actual large fluid model payload size and consider bounded/lazy access without losing exact associations.

## Test evidence

```sh
python -m pytest -o addopts='' -q tests/test_fluid_review_envelope.py tests/test_fluid_review_inventory.py tests/test_fluid_policy_preview.py tests/test_fluid_curve_policy_preview.py tests/test_fluid_region_depth_policy_preview.py tests/test_fluid_pvtg_policy_preview.py tests/test_fluid_plausibility_policy_preview.py tests/test_fluid_lab_policy_preview.py tests/test_fluid_qc_contract.py tests/test_review_readiness.py
```

123 passed, one anyio pytest plugin deprecation warning, no failures/skips. Actual six merged producers, exact canonical byte preservation, JSON roundtrip, deterministic order, JSON pointer resolution, distinct warnings, missing/incomplete scopes, no writes, and mismatch refusal. Full CI and engineering/field verification remain outstanding.

## Documentation impact

- Developer Guide / engineering review contract: proposed internal envelope, digest and authority boundary, payload size limitation; planned, protected original edit blocked pending owner authorization.
- Test Cases / engineering review: actual all-scope envelope and negative tests, 123 targeted tests; planned, protected original edit blocked pending owner authorization.
- User Guide, Engineering Methods and References, Troubleshooting: not affected yet; no public behavior/criteria change.

After #575 and this PR merge, wire the single-capture producer to a versioned read-only CLI transport, preserve existing contract compatibility, and add native Studio review UI. No Google Docs edited.
