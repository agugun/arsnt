# Handover — Issue #528 (M4.5 / #442: Parse OPM Flow numerical convergence & timestep-cut diagnostics)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt#528 (parent epic #442; builds on #518 / PR #519; addresses Studio #190 integration audit gap)
- **Branch:** `feature/528-sim-numerical-diagnostics`
- **Base `main` commit:** `6b00984` (`Merge pull request #525 from agugun/feat/524-geo-revision-compare`)
- **Environment:** Python 3.12.16, pytest 9.2.0

## Summary of changes
- `arsnt/validators/sim_qc_dataset.py`: added read-only `inspect_numerical_diagnostics(log_path)` parsing OPM Flow numerical summary lines (`total_time_steps`, `nonlinear_iterations`, `linear_iterations`, `failed_time_steps`, `timestep_cuts`, `solver_time_s`, and bounded `convergence_warnings` capped at 20 lines), returning `available`, `partial`, or `not_available` so missing diagnostics are never treated as passed.
- Wired additive `numerical_diagnostics` field into `arsnt.sim_qc_dataset` v1 (`build()`, `arsnt/sim/qc_data.py`, and `arsnt/contract.py` `"results qc-data"` `json` list) and cleared `numerical_convergence_not_evaluated` from `scope_gaps` only when `status == "available"`.
- `tests/test_sim_qc_dataset.py`: added `test_numerical_diagnostics_full_partial_and_missing` and updated contract declaration assertion.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#528)`.
- Zero conflict with PR #527: no edits to `arsnt/geo/`.

## Verification commands and observed counts
- `python -m pytest -o addopts="" -q tests/test_sim_qc_dataset.py tests/test_init_qc_dataset.py tests/test_well_qc_dataset.py` -> **12 passed** in 15.80s (5 in `test_sim_qc_dataset.py`, 4 in `test_init_qc_dataset.py`, 3 in `test_well_qc_dataset.py`).

## What was not verified
- Full Core test suite requiring optional `numpy`/`pandas`/`mcp` dependencies not installed in the isolated Studio venv (covered by GitHub Actions CI on the PR).

## Blockers / Next step
- No blockers. Ready for CI, maintainer review, and merge.
