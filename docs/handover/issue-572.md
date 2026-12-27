# Issue #572 — Single-capture workspace fluid review

## Implementation

- `arsnt.fluid.review_inventory.read_workspace_fluid_review(cfg, version_id, review_id)` calls existing workspace fluid QC transport once, reusing the captured stored source and selected registry-backed lab evidence for all six projections.
- Preserve individual public internal readers; extract pure projectors from presence/numeric and PVTG. Return the immutable review inventory and exact six evidence documents together. Reject incomplete, duplicate or out-of-order scope output.
- Missing/refused lab evidence remains an explicitly recorded diagnostic, never a fit pass. No write, persistence, new engineering criterion, eligibility, CLI, Studio or approval change. Capture does not establish current freshness or approved policy.

## Test evidence

Historical isolated staging baseline: main 353c2eae6f21edabfeb392c94e4154b536f176cc and added source/test/handover files at the following pending PR heads (not merged):
- #565 27d1cb9ce7fd5752f56bde832dcfaa73d4949484
- #567 8515687f64cc452a042c8749773ecd8541056ac5
- #569 8b8ac1904e60ea4e0b5e4062cff68973fc043dd4
- #571 05ed9763441d553347d0472d493ce5e1cc8a5311

```sh
python -m pytest -o addopts='' -q tests/test_fluid_workspace_review.py tests/test_fluid_review_inventory.py tests/test_fluid_policy_preview.py tests/test_fluid_curve_policy_preview.py tests/test_fluid_region_depth_policy_preview.py tests/test_fluid_pvtg_policy_preview.py tests/test_fluid_plausibility_policy_preview.py tests/test_fluid_lab_policy_preview.py tests/test_fluid_qc_contract.py tests/test_review_readiness.py
```

121 passed, one anyio pytest plugin deprecation warning. Initial collection lacked pytest/plotly; installed dependencies and reran successfully. Actual six producers tested together for verified, absent and refused lab evidence. One capture per call; standalone evidence parity; no database or file changes; changed stored source produces a different review identity; mandatory and material findings distinct. Full CI and field/model verification not established.

### Final merged-baseline regression

Reapplied only the integration implementation to main `1e66e75f640a5d65e212d40cb1493cceb2decf6f` after all four dependent PRs merged. Resolved the changelog conflict by preserving all current-main entries and adding #572. The six-file diff excludes all staged dependency copies.

```sh
python -m pytest -o addopts='' -q tests/test_fluid_workspace_review.py tests/test_fluid_review_inventory.py tests/test_fluid_policy_preview.py tests/test_fluid_curve_policy_preview.py tests/test_fluid_region_depth_policy_preview.py tests/test_fluid_pvtg_policy_preview.py tests/test_fluid_plausibility_policy_preview.py tests/test_fluid_lab_policy_preview.py tests/test_fluid_qc_contract.py tests/test_review_readiness.py tests/test_qc_policy.py tests/test_qc_snapshot.py tests/test_fluid_qc_dataset.py
```

186 passed, one anyio pytest plugin deprecation warning; no failures or skips. Installed missing local pytest/plotly dependencies. Full CI remains pending. No engineering acceptance or field-model verification claimed.

## Documentation impact

- Developer Guide / review inventory: explain single-capture producer and authority boundary. Planned; protected original edit blocked pending owner authorization.
- Test Cases / fluid policy preview: document actual six-producer integration and regression evidence. Planned; protected original edit blocked pending owner authorization.
- User Guide, Engineering Methods and References, Troubleshooting: not affected yet; no public behavior or criteria changed.

## Handoff

Staging was not merged. The integration-only change has been applied and retested on latest main, ready for normal issue-linked PR review. No Google Docs edited.
