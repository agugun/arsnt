# Internal fluid review evidence bundle (#585)

M0A / #446 and #439; builds on the single-capture producer (#575), internal
envelope (#577), read-only transport (#580) and file-level primitive (#548).
All catalog/profile classifications remain draft. The existing read-only CLI,
legacy approval guards and Studio behavior are unchanged.

## Internal lifecycle

`arsnt.fluid.review_store.publish(cfg, version_id, review_id,
expected_inventory_sha256)` captures the current six scopes from Core exactly
once, compares the previously displayed inventory digest, and requires every
scope to be recorded. Source or registry changes reflected in the inventory
cause refusal before publication. This is not an approval action, and there is
no external command. The result is a `ReviewReceipt` with revision ID, review
ID, inventory SHA-256 and file SHA-256.

The canonical schema/version-1 bundle consists of the existing validated
inventory and evidence envelope, including original canonical ASCII evidence
strings, plus the corresponding six full policy snapshots (catalog, profile,
run with observations). The source pointers, fingerprint and dependency
manifests are checked by rebuilding the inventory. The file is placed at
`<file_store>/fluid-review-v1/<sha256(canonical revision-ID/review-ID object)>.json`.
A review ID is never used directly as a file path. The same ID on the same
revision cannot silently record a new review after inputs change.

A flushed temporary file and atomic same-directory hard link publish the full
bundle in a single step. Identical concurrent retries succeed; differing
content or existing corrupt/symlink targets are refused. No overwrite
fallback. The file store must be Core-controlled and support hard links.
Directory-entry durability, quota/retention and orphan cleanup are not
implemented; the bundle is not yet bound to a database transaction.

`load(file_store, receipt)` checks the independently retained file digest, decodes
typed policy snapshots, reconstructs all evidence associations and the exact
inventory against the expected revision/review ID and inventory digest. It
re-encodes the entire record to refuse unknown fields, noncanonical JSON,
modified assessments, mislabeled evidence, reordered or incomplete scopes.
Historical loading does not recapture sources and can succeed after the source
has changed. Neither a caller-generated receipt nor file existence proves
authenticity, authorization, approved catalog coverage, or current freshness.

## Next M0A seam

Bind the exact file receipt to an authoritative Core transaction and handle
recovery/orphans; independently verify source freshness and relevant
dependencies at decision time. Require engineering-reviewed catalog/profile
activation, human-only warning acknowledgments, mandatory blockers and existing
stricter guards; validate the entire selected set atomically. Do not equate
this file-level publication with individual/batch acceptance, baseline adoption
or run authorization. This PR adds no database migration, approval, public
command, source changes, or automatic QC hook.

## Verification

Core base `c9c63dbaae93184883063d29d0f0af052a25a563`, Studio integration
PR #245 independent. Python 3.12.16, pytest 8.4.2, pytest-xdist 3.9.0, Plotly
7.3.0, mcp 2.4.1, NumPy 2.3.5, SciPy 1.17.0. The Core synthetic fluid fixture
uses `tests.test_fluid_qc_dataset.version/populate`,
`tests.test_fluid_qc_contract._notebook` and
`tests.test_fluid_lab_policy_preview.raw_for`. Tests exercise the real
stored-table/lab evidence producers and assert unchanged SQLite bytes and
all original file-store bytes, preserve mandatory failures/material warnings,
verify concurrent retry, changed stored/lab source refusal, historical
read, invalid receipts, incomplete scopes, failed publication and corruption.

`python -m pytest -q -n 0 tests/test_fluid_review_store.py tests/test_qc_snapshot.py
tests/test_qc_policy.py tests/test_fluid_review_transport.py
tests/test_fluid_review_envelope.py tests/test_fluid_review_inventory.py
tests/test_review_readiness.py`: 128 passed, no skips. No full release suite,
SPE1 end-to-end UAT or field-model accuracy claim.

Broader regression: `python -m pytest -q -n 2 $(printf '%s\n' tests/test_fluid*py | grep -v '/test_fluid_pipeline.py$') tests/test_qc_snapshot.py tests/test_qc_policy.py tests/test_review_readiness.py tests/test_m5_core_contract_gates.py`
returned **444 passed**, no skips. The initial run including
`tests/test_fluid_pipeline.py` had 444 passes and one collection error
(`ModuleNotFoundError: neqsim` in the local environment); the pipeline is
excluded from the successful rerun and not verified here. Full CI pending.

Docs impact: Developer Guide (internal capture/storage and trust boundary),
Test Cases (integrity regression), Troubleshooting (stale/retry/conflict),
all planned; no original guide or Command Reference edits or approval claimed.
