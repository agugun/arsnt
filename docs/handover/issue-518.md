# Handover — Issue #518 (M4.1 / #442: Read-only versioned simulation run QA/QC dataset)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt#518 (parent epic #442; supports agugun/arsnt-studio#102)
- **Branch:** `feature/518-sim-qc-data`
- **Base `main` commit:** `db0d5d7` (`Merge pull request #517 from agugun/feat/516-geo-tables`)
- **Environment:** Python 3.12.16, pytest 9.2.0

## Summary of changes
- `arsnt/validators/sim_qc_dataset.py`: deterministic `arsnt.sim_qc_dataset` v1 builder exposing `run`, `deck` provenance, `stored_source_fingerprint`, indexed `summary_vectors` (classified by `field`/`well`/`group`/`other` scope with min/max/last stats), `series`, read-only `log_diagnostics` via `arsnt.sim.runner.progress`, lazy `output_artifacts` file-size inventory (no 3D array loading), `counts`, explicit `scope_gaps`, and `execution_vs_qc` (`qc_evaluated: False`, `human_review_required: True`).
- `arsnt/sim/qc_data.py`: strict read-only workspace reader (`mode=ro`, `PRAGMA query_only = ON`, schema version guard, no writes/migrations/runs).
- `arsnt/cli.py` & `arsnt/contract.py`: added `arsnt results qc-data <run_id> --json` and declared `"results qc-data"` in `arsnt contract --json`.
- `tests/test_sim_qc_dataset.py`: 4 tests covering populated `done` run with log & artifacts, failed/missing-files runs, CLI read-only DB SHA-256 invariance & error exit codes, and contract declaration.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#518)`.

## Verification commands and observed counts
- `python -m pytest -o addopts="" -q tests/test_sim_qc_dataset.py tests/test_well_qc_dataset.py` -> **7 passed** in 7.85s (4 in `test_sim_qc_dataset.py`, 3 in `test_well_qc_dataset.py`).

## What was not verified
- Full Core test suite requiring optional `numpy`/`pandas`/`mcp` dependencies not installed in the isolated Studio venv (covered by GitHub Actions CI on the PR).

## Blockers / Next step
- No blockers. Ready for CI, maintainer review, and merge.
- Follow-up: Studio M4.2 (`sim_data.py` & `NativeSimQCView` for agugun/arsnt-studio#102) consuming `arsnt results qc-data <run_id> --json`.
