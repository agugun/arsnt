# Handover — Issue #548 (M0A / #446)

- Client: ChatGPT
- Branch: `feat/548-immutable-qc-policy-snapshot`
- Base: `91074556faa89cc48c703ad05b5a959b11790b67`
- Scope: internal immutable policy snapshot v1, no CLI, schema migration, engineering gate, or Studio contract change.

## Implementation
- `arsnt/core/qc_snapshot.py`: canonical full catalog/profile/run encoding, digest-derived filename, strict decode, expected identity and independently retained file SHA-256, atomic create-if-absent, identical retry, reject differing content for the same identity.
- Finalized runs with explicit records are publishable even if their policy outcomes are blocked. A record is not an engineering decision. Unknown schemas, stale identities, missing records, and noncanonical data fail closed.
- `tests/test_qc_snapshot.py`: synthetic fixtures only; covers concurrent same/different content, corrupt/stale/unsupported data, failure cleanup, exact warning and blocker preservation.
- Updated design note and changelog.

## Verification
- `python -m pytest -o addopts='' -q tests/test_qc_policy.py tests/test_qc_snapshot.py tests/test_fluid_qc_dataset.py tests/test_review_readiness.py` — **82 passed**, one unrelated anyio pytest deprecation warning.
- Full CI and real engineering/UAT evidence not run locally.

## Remaining work
- Select engineering-reviewed production rule catalog and verify actual source/anchor and revision/dependency hashes.
- Authoritative database binding and crash recovery (file storage assumes a Core-controlled directory and a filesystem supporting hard links; directory fsync not implemented).
- Authenticated warning acknowledgment and explicit acceptance transaction with exact current identity and existing stricter gates. Only then expose evaluated policy readiness. Separate baseline adoption and initialization acceptance are unchanged.
- Developer Guide (QC persistence/authority) and Test Cases (synthetic coverage): blocked pending human approval of protected originals. No edits to the masters.
