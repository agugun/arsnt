# M4.11: Independent Material Balance Reconciliation & Per-Step Numerical Convergence (#610)

Refs: `agugun/arsnt#442`, `agugun/arsnt-studio#102`.

## Engineering Assumptions & Methodology

### 1. Independent Material Balance Reconciliation (`material_balance`)
Evaluated deterministically in `arsnt.validators.sim_qc_dataset.evaluate_material_balance()` strictly from stored field summary vectors (read-only, no OPM binary required, no interpolation):

- **Oil:** $\Delta\text{FOIP}(t) = \text{FOIP}(t_0) - \text{FOIP}(t)$ vs $\Delta\text{FOPT}(t) - \Delta\text{FOIT}(t)$
  - Assumes `FOIP` reports total surface-equivalent oil in place (free oil + vaporized oil in gas phase where enabled in OPM Flow black-oil summaries).
- **Water:** $\Delta\text{FWIP}(t) = \text{FWIP}(t_0) - \text{FWIP}(t)$ vs $\Delta\text{FWPT}(t) - \Delta\text{FWIT}(t) - \Delta\text{FAQT}(t)$
  - External aquifer cumulative influx (`FAQT`) is included when stored in the run summary.
- **Gas:** $\Delta\text{FGIP}(t) = \text{FGIP}(t_0) - \text{FGIP}(t)$ vs $\Delta\text{FGPT}(t) - \Delta\text{FGIT}(t)$
  - Assumes `FGIP` reports total surface-equivalent gas in place (free gas + dissolved gas where enabled in OPM Flow black-oil summaries).

**Normalization & Tolerance:**
- Exact timestamp intersection across required vectors (no interpolation). Phases with missing vectors or fewer than 2 aligned timestamps are marked `not_tested` (never silently `pass`).
- Relative residual normalized against `scale = max(|initial_in_place|, |net_produced|, |cumulative_injected|, |cumulative_influx|, 1e-12)`.
- Default `relative_tolerance = 1e-3` (`0.1%`), configurable on `evaluate_material_balance()`.

### 2. Per-Step Numerical Convergence (`numerical_diagnostics.step_series`)
- Extracts report-step progression (`step`, `day`, `dt_days`) and optional peak `CNV`/`MB` residuals from OPM Flow `run.log` in bounded memory (capped at 2,000 steps).
- Read-only diagnostic; execution status (`execution_vs_qc`) remains strictly separated from engineering acceptance.
