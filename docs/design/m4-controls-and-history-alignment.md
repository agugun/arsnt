# M4.13: Operational Controls Comparison & Observed-vs-Simulated History Alignment (#612)

Refs: `agugun/arsnt#442`, `agugun/arsnt-studio#102`.

## Engineering Assumptions & Methodology

### 1. Operational Controls Comparison (`evaluate_operational_controls`)
- Compares each well's latest scheduled `well_events` target (`ORAT`/`WRAT`/`GRAT`/`BHP`/`THP`) against the corresponding stored simulated summary vector (`WOPR:<W>`, `WWPR:<W>`, `WGPR:<W>`, `WBHP:<W>`, `WTHP:<W>`).
- Default shortfall tolerance is `5%` (`0.05`) on peak achieved rate vs target.
- **Target shortfall alone is never an error:** classified as `shortfall_info` (or `bhp_limit_reached` when `min(WBHP:<W>) <= 1.02 * bhp_limit`).
- Wells without a positive scheduled target or matching simulated vector are explicitly marked `not_tested`.

### 2. Observed-vs-Simulated History Alignment (`evaluate_history_alignment`)
- Matches stored historical summary vectors (`*H`, e.g. `FOPRH`/`FOPR`, `WOPRH:P1`/`WOPR:P1`, `WWCTH:P1`/`WWCT:P1`, `WBHPH:P1`/`WBHP:P1`) against simulated counterparts on **exact aligned timestamps** (no interpolation).
- Computes `n_points`, `coverage_pct`, `rmse`, `mae`, and `bias` (`sim - obs`).
- Explicitly tags each pair's `role`:
  - `imposed_control_or_rate` (e.g. `WOPRH`/`FOPRH` where rate may be an imposed schedule target)
  - `independent_observation` (e.g. `WBHPH`, `WTHPH`, `WWCTH`, `WGORH`, `FWCTH`, `FGORH`)
  - `cumulative_rate` (e.g. `FOPTH`, `WOPTH`)
