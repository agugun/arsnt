# Handover — Issue #531 (M3.5 / #441: Deterministic regional-vs-field FIP closure check)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt#531 (parent epic #441; builds on #522 / PR #523; addresses Studio #190 integration audit gap)
- **Branch:** `feature/531-init-fip-closure`
- **Base `main` commit:** `7e899f9` (`Merge pull request #530 from agugun/feature/528-sim-numerical-diagnostics`)
- **Environment:** Python 3.12.16, pytest 9.2.0

## Summary of changes
- `arsnt/validators/init_qc_dataset.py`: added read-only `reconcile_regional_fip(init_view)` checking arithmetic closure of stored regional FIP sums (`ROIP`/`RGIP`/`RWIP`) against stored field totals (`FOIP`/`FGIP`/`FWIP`) with explicit `abs_delta`, `rel_delta`, `relative_tolerance` (`1e-4`), and `all_closed` (`available`, `partial`, or `not_available`).
- Wired additive `fip_reconciliation` into `arsnt.init_qc_dataset` v1 (`build()` and `arsnt/contract.py` `"deck qc-data"` `json` list), flagged `regional_fip_closure_mismatch` in `scope_gaps` when `all_closed is False`, and kept `independent_fip_reconciliation_not_evaluated` in `scope_gaps` so arithmetic closure is never overstated as a 3D cell recalculation.
- `tests/test_init_qc_dataset.py`: added `test_fip_reconciliation_closed_mismatch_and_missing` and updated contract declaration assertion.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#531)`.

## Verification commands and observed counts
- `python -m pytest -o addopts="" -q tests/test_init_qc_dataset.py` -> **5 passed** in 4.40s
- `python -m pytest -o addopts="" -q tests/test_sim_qc_dataset.py tests/test_well_qc_dataset.py` -> **8 passed** (13 passed total across all three v1 dataset suites).

## What was not verified
- Full Core test suite requiring optional `numpy`/`pandas`/`mcp` dependencies not installed in the isolated Studio venv (covered by GitHub Actions CI on the PR).

## Blockers / Next step
- No blockers. Ready for CI, maintainer review, and merge.
