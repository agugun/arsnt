# Lab SCAL observations — M0A.4j (#495)

Package 1 of lab SCAL against the model, under #439/#440. The maintainer approved the design (D1–D5) on 2026-12-22;
it's recorded on #440. Consumer: Studio agugun/arsnt-studio#100. Its raw/corrected SCAL table (KT02) needs package 2,
and its parity, residuals and statistics (K07, K08, KT06) need package 3. This package stores evidence only. There's
no dataset key, comparison, outcome or approval change.

## Why

Before this, the SCAL workbook's "measured tables" **became** the model's SWOF/SGOF rows. A sample, its branch, test
conditions, or raw/corrected basis were recorded nowhere, so there was nothing to show as lab data or compare the
model against. Lab observations are now kept beside the model tables and never in them.

## Input: the SCAL workbook

`arsnt res template` writes two optional sheets after SGOF; `--example` fills one water-oil and one gas-oil series
on SATNUM 1. `res/lab_scal.py::read_lab(path, unit_system, satnums)` reads them. `read_scal` and its sheets are
unchanged.

**`LabSeries`** has one row per sample × system × branch × basis:

| Column | Required | Values |
| --- | --- | --- |
| Series ID | yes | unique in the workbook |
| Sample ID | yes | text |
| SATNUM | yes | an integer that is one of the workbook's rock types; given, never inferred from well or depth |
| Rock type, Well | no | text |
| Depth | no | m (METRIC) or ft (FIELD) |
| System | yes | `water-oil` or `gas-oil` |
| Branch | yes | `drainage` or `imbibition` |
| Basis | yes | `raw` or `corrected` |
| Correction | no | free text |
| Test method | no | free text (SS, USS, centrifuge, porous plate, …), no fixed list |
| Conditions | yes | `laboratory` or `reservoir` |
| Fluid pair | no | free text (oil-brine, air-brine, mercury-air, …) |
| Temperature | no | degC or degF |
| Pressure | no | bar or psia |
| Normalisation | no | free text |

`system`, `branch`, `basis` and `conditions` take fixed values because package 3's pairing depends on them. The
descriptive fields are free text, so ARSNT invents no list.

**`LabPoints`** has, per point: Series ID; S, which is Sw for water-oil and Sg for gas-oil; kr water or gas; kr oil;
and Pc (bar or psi). Each kr and Pc may be blank.

The workbook's `Info` `unit_system` applies to both sheets. A workbook with neither sheet, or with the empty
template's sheets, has no lab data. One sheet without the other is a required gap.

## Checks: structural only

The following are **required** gaps, and the workbook is refused as it is today:
- a point whose series isn't in LabSeries;
- a duplicate series ID;
- a missing required column;
- a SATNUM that isn't an integer ≥ 1 or isn't among the rock types;
- an unknown fixed value;
- a value that isn't a number;
- a missing S, or S outside 0–1 (the physical domain);
- a point with no kr and no Pc.

The following are **recommended** gaps:
- a series without well, depth, test method, fluid pair, temperature or pressure;
- a series with no points.

No engineering threshold is applied. A kr above 1, a non-monotonic kr or a negative Pc is stored as measured, and
Pc keeps the workbook's sign (Pcow = Po − Pw, Pcgo = Pg − Po). The same checks run in the res build on the spec's
`scal_lab`, against the rock types the build produced, so a spec typed by hand can't bypass them.

## Paths into a res version

- `res build --scal wb.xlsx` puts the workbook's lab block in the spec as `scal_lab`, replacing any `scal_lab` in
  `--spec`, because the lab sheets go with the workbook's rock types.
- The study data load stores it in `data_scal.lab_json` in the **workbook's** units. `store.res_spec` adds it as
  `scal_lab`.
- `build_res_model`, through `resolve_spec`, checks it and writes the two tables. The spec is kept in `spec_json`
  as before, so versions built from proposals carry it. Imported decks have none.

## Storage: migration `res_lab_scal`

- **`rock_lab_series`**: `version_id`, `series_id` (unique per version), the columns above, `source_unit_system`,
  `source_sheet` (`LabSeries`, or `spec` for a typed spec) and `source_row`.
- **`rock_lab_points`**: `version_id`, `series_id`, `seq` (order within the series, from 1), `saturation`, `krw`,
  `krow`, `krg`, `krog`, `pc`, `source_sheet` and `source_row`. The kr columns follow the series' system.
- **Units:** values are stored in the res version's unit system, converted with `deck.units.factor`: depth m/ft,
  pressure and Pc bar/psia, and temperature by degC/degF. kr and S are fractions.
- **Constraints:** the fixed values, S within 0–1, and a series key that points reference.
- **Locking:** rows are locked with the version, using the res child-table lock triggers.
- **Migration:** it also adds `data_scal.lab_json`. Existing versions have no rows.

## Unchanged

- The model's SWOF/SGOF/ROCK rows, with or without lab data. This is tested.
- Corey and measured-table behaviour, `read_scal`, and workbooks without lab sheets.
- The rock dataset (`res qc-data`): its keys, outcomes and fingerprint. Lab observations enter it in package 2.
- Notebook QC, deck rendering, validators and approval.

## Known gap, not changed here

`res build --scal` doesn't convert a FIELD workbook's Pc for the model's tables, while the study data load does.
The lab rows convert on both paths.

## Documentation impact

- User Guide › SCAL workbook (lab sheets): planned.
- Developer Guide (migration `res_lab_scal`, tables): planned.
- Test Cases: planned.
- Engineering Methods, Troubleshooting: not affected.
- Command Reference: not affected; there's no new command or option.
