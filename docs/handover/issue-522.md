# Handover — Issue #522 (M3.1 / #441: Read-only versioned initialization & FIP QA/QC dataset)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt#522 (parent epic #441; supports agugun/arsnt-studio#99)
- **Branch:** `feature/522-init-qc-data`
- **Base `main` commit:** `738bd86` (`Merge pull request #519 from agugun/feature/518-sim-qc-data`)
- **Environment:** Python 3.12.16, pytest 9.2.0

## Summary of changes
- `arsnt/validators/init_qc_dataset.py`: deterministic `arsnt.init_qc_dataset` v1 builder exposing `deck`, exact linked `components` (`fluid`, `geo`, `well`, `res` revisions with approval and unit-system consistency), read-only `init_view` from `init_view.json` (`in_place`, `units`, `regions`, `pressure`, `hydrocarbon_pv_fraction`, `checks`, `made_from`, `view_sha256`), hash-bound `init_review` & `acceptance_gate` (`accepted_current`, `stale_acceptance`, `rejected`, `pending`), `stored_source_fingerprint`, `counts`, and explicit `scope_gaps`.
- `arsnt/deck/qc_data.py`: strict read-only workspace reader (`mode=ro`, `PRAGMA query_only = ON`, schema version guard; no writes, migrations, or Flow execution).
- `arsnt/cli.py` & `arsnt/contract.py`: added `arsnt deck qc-data <deck_id> --json` and declared `"deck qc-data"` in `arsnt contract --json`.
- `tests/test_init_qc_dataset.py`: 4 tests covering `accepted_current` vs `stale_acceptance` hash mismatch, missing `init_view.json` & `rejected` state, CLI read-only DB SHA-256 invariance & error exit codes, and contract declaration.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#522)`.
- Zero conflict with PR #521: no edits to `arsnt/geo/`.

## Verification commands and observed counts
- `python -m pytest -o addopts="" -q tests/test_init_qc_dataset.py tests/test_sim_qc_dataset.py tests/test_well_qc_dataset.py` -> **11 passed** in 15.02s (4 in `test_init_qc_dataset.py`, 4 in `test_sim_qc_dataset.py`, 3 in `test_well_qc_dataset.py`).

## What was not verified
- Full Core test suite requiring optional `numpy`/`pandas`/`mcp` dependencies not installed in the isolated Studio venv (covered by GitHub Actions CI on the PR).

## Blockers / Next step
- No blockers. Ready for CI, maintainer review, and merge.
- Follow-up: Studio M3.2 (`init_data.py` & `NativeInitQCView` for agugun/arsnt-studio#99) consuming `arsnt deck qc-data <deck_id> --json`.
