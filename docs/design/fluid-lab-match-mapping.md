# Captured laboratory PVT fit evidence — M0A.3b.5 (#463)

This is a read-only internal projection of lab-vs-EOS **experiment** pairs,
not a new tuning or review gate and not a comparison of measured PVT data
against the simulator deck. It complements the stored-table source
projections of #453, #455, #457, #459 and #461 under #439/#440.

## Source and physical basis audit

- `fluid/pipeline.py` records normalized laboratory inputs and EOS
  simulations in the notebook QC folder's schema-1 `payload.json`
  (`notebooks/runner.py::write_payload`). `fluid/excel.py` converts FIELD
  workbooks to METRIC and gauge pressures to absolute; the pipeline writes
  METRIC fluid versions. The expected payload basis is absolute bar.
  The old payload does not explicitly carry per-experiment units or raw
  workbook cell provenance; do not treat arbitrary foreign JSON as a
  normalized payload.
- `notebooks/qc_lib.py::match_frame` uses pressure rounded to three decimals,
  skips missing and zero lab values and silently overwrites duplicate model
  pressure keys. `dl_model_rows` can fall back to a dense plotting curve.
  The new descriptive projection preserves rounding but exposes ambiguity
  and missing evidence instead of inheriting those silent choices.
- `pvt/engine.py::simulate_dl` is path-dependent: liberated gas is counted
  as ideal gas at standard conditions (including liquid dropout) relative
  to residual oil, as in the existing lab experiment simulation. The
  pipeline additionally simulates DL on the lab's pressure steps and records
  it in `model.dl_lab_steps`. Use **only** this series for the three DL
  properties. PVTO separator-basis Bo/Rs and dense DL curves are not
  interchangeable. `compare_dl` in the existing tuner can use the saturated
  model point for lab pressures above model Psat. This projection does not
  apply that fallback or re-evaluate the tuner's tolerance verdict.
- Notebook, HTML, EOS simulations, configured tuning tolerances, legacy
  review gates and approval behavior are unchanged.

## Version 1 descriptive series

| Rule ID | Lab / model field | Stored unit and basis |
| --- | --- | --- |
| `fluid.lab_match.cce.relative_volume` | CCE relative_volume / relative_volume | V/Vsat, CCE |
| `fluid.lab_match.dl.bo` | DL bo / bo_d | rm3/sm3, residual oil |
| `fluid.lab_match.dl.rs` | DL rs / rs_d | sm3/sm3, residual oil, ideal gas per existing DL method |
| `fluid.lab_match.dl.oil_density` | DL oil_density / oil_density | kg/m3, DL oil at experiment pressure |
| `fluid.lab_match.viscosity.mu_o` | viscosity mu_o / mu_o | cP, reservoir-fluid oil |

The result is scoped to the captured source, not PVTNUM or a particular
accepted model. Neither region nor temperature/sample compatibility is
inferred. No separator-summary, other lab experiment, raw lab QA/QC,
matching interpolation, or simulation-table validation in this slice.

## Pairing, coverage and statistics

`arsnt.validators.fluid_lab_match.evaluate_lab_matches(version_id, payload_bytes)`
takes original caller-selected fluid payload bytes (or None for absent
payload). Check schema and expected fluid revision ID, reject malformed
relevant source shapes and duplicate JSON object keys, calculate the
SHA-256 of the exact bytes. The optional sample label retains its scalar type.
Source metadata and per-row JSON pointer
(e.g. `/lab/dl/2`, `/model/dl_lab_steps/1`) refer to that artifact,
not guessed workbook row numbers. Typed observed pressure/value retain
missing, nonnumeric and nonfinite source data without creating invalid
numeric JSON. Numeric comparisons use the finite floating point values.

The payload provider is responsible for selecting the normalized captured
fluid artifact. The digest and version ID are **not** authentication,
artifact registration, current model content identity, or evidence freshness.
Imported models and HTML-only builds may have no such payload: return
explicit unavailable series, not reconstructed or zero-error evidence.
No DB/file reads inside the evaluator, no model regeneration, no writes
or storage migration.

For each lab observation (even excluded ones):
- Match the unique normalized pressure bucket using Python round to
  three decimals, in bar. Keep each actual lab/model pressure and model
  candidate row pointer; no interpolation, extrapolation, nearest point,
  dense DL fallback, or saturated-point fallback.
- Duplicate rounded lab or model pressure buckets are ambiguous, not
  averaged or overwritten. If a model pressure cannot be located (invalid
  pressure), conservatively leave matches for that property unevaluated
  and retain the invalid model pointers; cannot establish a unique
  population. Other distinct properties remain independent.
- Check finite positive pressure and positive CCE volume, Bo, density,
  viscosity; DL Rs may be zero but not negative. Missing/invalid values
  have explicit reasons. These are pairing input validity conditions,
  not new approval constraints. An unavailable/malformed experiment
  never becomes a fabricated passing fit. No data from other properties
  substituted.
- Retain coverage: lab count, absolute matched count, excluded lab count,
  and relative usable/excluded counts among matched observations.
  State complete means absolute pairing coverage only, not good fit,
  not relative coverage, not overall fluid quality. Partial/no-match
  states and individual reasons must remain visible.

For each matched pair, with lab observation L and model observation M:
- Signed residual e = M - L, in the property unit.
- Signed relative residual (%) = 100 e / L where L is nonzero and the
  result finite. Zero lab Rs can still provide useful absolute residual;
  no percent value is invented. Overflow of relative residual excludes
  only that relative calculation.
- AARE (%) = mean(abs(100 e / L)) over finite defined relative residuals.
- RMSE = sqrt(mean(e²)), maximum absolute error = max(abs(e)),
  and mean signed error = mean(e), over matched absolute residuals.
  Equal weights; no trimming, pooling of different properties, or
  implicit engineering threshold. Scale before averaging/squaring to
  avoid intermediate overflow. Null statistics when no eligible pairs.

## Native Studio evidence view (#97)

Provide separate CCE, DL Bo_D/Rs_D/density and oil viscosity panels:
1. Overlay captured lab markers and the correct model experiment series
   versus absolute pressure; distinguish dense *display-only* curves
   from actual paired lab-step rows. Use a clear DL residual-oil label.
2. Crossplot lab x / model y (same property units, identity line) and
   signed residual versus lab pressure (zero line). Link plotted points
   to lab and model payload pointers and display both source pressures.
   No point for an undefined percent residual; no interpolated marker for
   excluded data.
3. Display AARE, RMSE, max absolute and mean signed error, total/matched/
   excluded coverage and relative count per property. Show partial
   coverage and excluded reasons in the linked table. Clearly distinguish
   these descriptive values from existing tuning targets/tolerances and
   engineering acceptance.

The UI, persistence, public Core–Studio contract, authentic artifact
selection and immutable QC-run binding remain future work. No additional
engineer approval action or new HTML dependency.

## Verification and documentation

Tests validate rounded pairing and source digest/pointers, original
schema-1 artifact writer, notebook valid-pair parity, DL path basis,
missing/invalid/ambiguous evidence, no extrapolation, zero denominator,
numerical overflow, known metrics, deterministic serialization and
wrong-source rejection. The existing end-to-end synthetic fluid build test
now also verifies the captured lab-step payload. Local notebook execution
was blocked by the environment denying an IPC socket; the generated payload
was independently read and matched successfully. Synthetic source tests
are not field-model or lab validation. Developer Guide, Engineering Methods and References, and
Test Cases master updates are planned; User Guide and Troubleshooting
changes deferred until UI integration. Original Google Docs not edited
or approved. Command Reference and generated release wiki unchanged.
