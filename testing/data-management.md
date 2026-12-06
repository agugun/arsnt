# Data management on real data

This scenario checks that the data manager handles real open data, one data type at a time (#57–#64). Each data
type has to pass three checks:
1. **Stored**: it is in the study's data tables, or filed under `data/<category>/` in the catalog, with its source.
2. **Read back**: the modelers' data tools return it as the source gives it.
3. **Consumed**: the modeler that needs it builds from it.

The data comes from public sources, and their files are **never committed** here: some carry third-party rights.
Each section links to the source, says what was typed in by hand, and gives the last result. Keep your downloads
outside the repository, in the samples folder (`arsnt samples where`), with a card for each data set saying where it came from (`arsnt samples list -v`).

| Data type | Source | Modeler | Last result |
| --- | --- | --- | --- |
| [PVT lab report](#pvt-lab-report) | Sodir, well 15/12-4, FMT test 4B (1984) | fluid | 2026-12-03: stored, read back, consumed; since #84 every check within tolerance (Bo, Rs and viscosity regressed) |
| [SCAL workbook and contacts](#scal-workbook-and-contacts) | Sodir 31/2-5 SCAL (Core Laboratories UK); Norne's EQUIL | res | 2026-12-04: all 38 checks pass (since #102) |
| [Geo inputs: tops, LAS logs, grid spec](#geo-inputs-tops-las-logs-grid-spec) | FORCE 2020 LAS (NLOD), Troll West 31/2; Sodir's formation tops | geo | 2026-12-04: all 17 checks pass (since #111) |
| [Well inputs: wellheads and surveys](#well-inputs-wellheads-and-surveys) | FORCE 2020 LAS positions, Troll West 31/2 | well | 2026-12-04: all 12 checks pass (since #119) |
| [Production history: a generic monthly table](#production-history-a-generic-monthly-table) | Norne's per-well history (OPM's opm-tests) | well | 2026-12-04: all 7 checks pass (since #124) |
| [File data: SEG-Y, surfaces, grids, documents, images](#file-data-seg-y-surfaces-grids-documents-images) | USGS OF 99-449 SEG-Y; Norne's grids; Sodir's reports and core photos; Troll surfaces (derived) | the catalog, geo | 2026-12-04: all 12 checks pass (since #128 and #129) |
| [The whole study: Troll West to a run](#the-whole-study-troll-west-to-a-run) | Troll West: Sodir's 31/2-14 PVT, 31/2-5 SCAL and contacts, FORCE logs and tops; an engineer's development plan | all, the deck builder, Flow | 2026-12-04: 20 of 20, then 5 of 5 after the initial state was accepted by a person; Flow runs the deck |
| [Study input from a deck, or from another study](#study-input-from-a-deck-or-from-another-study) | SPE9 and Norne (OPM's opm-tests); Volve (Equinor) | all four, and the deck builder | 2026-12-05: SPE9 and Norne 74 of 74 checks pass (since #90); Volve 35 of 35, then 6 of 6 once a person accepted its initial states (#182) |
| [Volve's raw data: every type together](#volves-raw-data-every-type-together) | Equinor's Volve data village (an extract, 102 files, 845 MB) | data, well, geo, the catalog; the whole study to its initial state | 2026-12-06: phase 1, 32 of 32 with the fixes for #186–#193, #201–#203, #207 and #209; phase 2, 3 of 3, the initial state accepted by a person |

## Before you start

Follow [testing/README.md](README.md#before-any-scenario) for arsnt and a testing workspace. You don't need
ResInsight here, nor OPM Flow for the PVT lab report; the deck section needs Flow and the open decks
(`tools/fetch_open_data.sh`).

```bash
cd ~/repo/arsnt && source .venv/bin/activate
arsnt setup ~/arsnt-testing                  # once
export ARSNT_CONFIG=~/arsnt-testing/arsnt.toml
```

## PVT lab report

**Source.** [438_04_15_12_4_PVT_Analysis.pdf](https://factpages.sodir.no/pbl/wellbore_documents/438_04_15_12_4_PVT_Analysis.pdf):
a 19-page scanned PVT report on well 15/12-4 from the Norwegian Offshore Directorate (Sodir) factpages. It's by
Statoil Lab, on an FMT sample from test 4B at 2912 mRKB, dated 1984. The report is a black oil at 120 °C with Pb 256.1 barg. Licence: Norwegian
Licence for Open Government Data (NLOD); the factpages note that reports may carry third-party rights, so the
PDF and the typed workbook stay out of the repository.

**What the report holds, and where.** Report pages 4–6 and 9 (PDF pages 7–9 and 12):
- **Composition** of the recombined reservoir fluid, from a single flash: N2 to C6, C7–C9 with their MW, and C10+
  with MW 287.8 and density 0.877 g/cm3.
- **Single flash to stock tank:** GOR 149.9 Sm3/Sm3, Bo 1.445, STO density 0.854 g/cm3.
- **CCE:** 18 points.
- **Differential depletion:** 9 points, giving Bod, Rsd and oil density.
- **Oil viscosity:** 17 points.

All pressures are barg. The report has **no separator tests and no water salinity**.

The OCR text layer (`pdftotext -layout`) is mostly right but sometimes scrambles a table, so check each value against the page image.

### Typing it into the template

`arsnt fluid template <file>` writes the template. Type the report in as the lab wrote it. Each decision below is
one made while typing, and each is recorded in the model's assumptions or here:

| Sheet | Typed | Decision |
| --- | --- | --- |
| Info | sample `15/12-4 FMT 4B`, 120 °C, saturation pressure 256.1, `pressure_reference = gauge`, GOR 149.9, Bo 1.445, API 34.2 | API converted from the STO density (141.5/0.854 − 131.5). Salinity left blank: not in the report. |
| Composition | N2 … C6, `C7` 3.56 / 90.1, `C8` 3.96 / 103.7, `C9` 2.80 / 117.4, `C10+` 25.06 / 287.8 / 0.877 | HEXANES is C6. C7–C9 have no SG in the report; the reader uses the generalized values and says so. |
| Separator | one stage, 0 barg, 15 °C | The lab's single flash to stock tank, the only separation in the report (its GOR and Bo are the measured ones). Not the default two-stage separator. |
| CCE | the 18 points, V/Vb | as printed |
| DL | 9 points: P, Rsd, Bod, density × 1000 | The 0 barg row's Rsd is blank in the report: 0 by its definition. The "0 barg at 15 °C" row (Bod 1.000) is not at reservoir temperature: left out. |
| Viscosity | the 17 points | as printed |

### Steps

```bash
arsnt study init PVT1512 --requirement "a real PVT lab report through the data manager to the fluid modeler"
cp "PVT 15-12-4 FMT-4B.xlsx" ~/arsnt-testing/data/files/studies/PVT1512/inbox/
arsnt data check PVT1512          # exits 2: geo, res and well have no data; "fluid: ready"
arsnt data load PVT1512
arsnt data show PVT1512 pvt_samples
arsnt data show PVT1512 sources
arsnt study build fluid PVT1512   # stops with needs_decision (below)
arsnt study build fluid PVT1512 --accept-tolerance-miss   # only once you accept the miss
```

Read back as the fluid modeler does (the MCP tools `fluid_sample` and `study_data_rows`), from Python:

```python
from arsnt.core import config
from arsnt.servers.data_server import DataService
ds = DataService("fluid", config.load())
ds.fluid_sample("PVT1512")["fluid_input"]            # composition, scn_fractions, plus_fraction, cce, dl, ...
ds.study_data_rows("PVT1512", "pvt_samples")
```

### Success criteria

| # | Check | Pass when | 2026-12-03 |
| --- | --- | --- | --- |
| 1 | Check | `fluid: ready`; the fluid warnings are gauge pressures, the C7, C8 and C9 SGs (generalized), and p_min and p_max (defaults); no `required` fluid gap | PASS |
| 2 | Stored | `data_pvt_samples` 1 row (120 °C, Psat 257.11 bar absolute, GOR 149.9, Bo 1.445); `data_pvt_composition` 14 rows, C7–C9 with the lab's MW and **no SG**, C10+ 287.8 / 0.877; `data_pvt_tests` 18 CCE, 9 DL, 17 viscosity and 1 separator rows, each pressure + 1.01325; the workbook filed in `data/pvt/`, with a `data_sources` row naming it (each test's rows correspond to one sheet) | PASS |
| 3 | Read back | `fluid_sample` gives the same numbers, `scn_fractions` C7–C9 with `sg: None` | PASS |
| 4 | Consumed | the fluid model is built from the study's data, Psat tuned within 2%, and the QC report compares the model with the CCE, DL, viscosity and single flash | PASS: on 2026-12-03 with the tolerance miss accepted (below); since #82–#84 within tolerance, no miss to accept |

**The fluid build on this oil (commit `bd4ad32`).** Psat is tuned to 257.4 bar, 0.1% from the lab's (kij C1–C10+
0.033). Then the build stops (`needs_decision`), because three checks miss their tolerance:

| Check | Max error | Tolerance | Where |
| --- | --- | --- | --- |
| DL Bo | +4.7% | 2% | about 3% high over the whole depletion |
| DL Rs | −35.4% | 3% | 157.7 vs 157.3 at Pb, then low as pressure falls: 16.2 vs 25.1 at 19.7 barg |
| Oil viscosity | +52.3% | 10% | about 25% low above Pb; the +52% is the 1.9 barg point (1.60 vs 1.05 cP) |

No EOS option changes this: PR, PR78 and SRK, volume shift on or off, 6 or 12 pseudo-components all miss
the same three checks (SRK: viscosity −32%). The build tunes Psat only. With the miss accepted, version 1 is
written for review. Its QC report gives 21 pass, 2 warn and 3 fail. The fails are the three checks above. The
warnings are DL oil density (3.3%) and the single flash GOR (model 141 vs 149.9, −6%; Bo 1.433 vs 1.445;
API 34.8 vs 34.2).

**Found on this report** (each its own issue):
- `arsnt study build fluid` couldn't accept a tolerance miss: only `arsnt fluid build --input <workbook>` had
  `--accept-tolerance-miss`. On 2026-12-03 the model was built by calling `build_fluid_model(...,
  accept_tolerance_miss=True)` on `store.fluid_input`, which is what `study build fluid` calls. **Fixed** in
  [#70](https://github.com/agugun/arsnt/issues/70): `study build fluid` now takes `--accept-tolerance-miss`,
  `--allow-default-stages` and the EOS options.
- Volume shift didn't reach Bo. Bo, Rs, CCE and the separator Bo used NeqSim's `getVolume`, which ignores the
  Peneloux shift, while the densities used it, so Bo and density didn't agree. **Fixed** in
  [#71](https://github.com/agugun/arsnt/issues/71): every volume is shifted as the densities are. On this oil the
  checks are now Bo +6.0%, Rs −33.8%, viscosity +52.3% (the table above is the 2026-12-03 run, before the fix):
  the fix is for consistency, not for this miss.
- A blank salinity was stored as 0 ppm with no gap, so PVTW used fresh water and nothing said so. **Fixed** in
  [#72](https://github.com/agugun/arsnt/issues/72): it stays blank and is a warning gap, listed in the assumptions.
- Real oils miss Bo, Rs and viscosity with Psat tuning alone. **Viscosity fixed** in
  [#73](https://github.com/agugun/arsnt/issues/73): LBC regressed to the 17 lab points, +52.3% → +5.7% (passes). Bo
  and Rs are still only checked: regressing the C1–plus kij, the C10+ MW and the pseudo-components' Tc, Pc and ω
  brought Bo to about 3% only at the cost of density (3–5% off), and left Rs 28–33% low at 19.7 barg in every
  combination: the last stage's gas (MW 65) and how the lab counted it at standard conditions, not the EOS (see #73).
- The DL Rs compared two different quantities. Labs count every mole of liberated gas as ideal gas at standard
  conditions, the liquid that drops out of it included: this report's own Bo, oil density and liberated gas
  molecular weights give its Rs that way to 0.3% (and the 31/2-14 report's, another lab's, to 0.4%). The model
  counted only what is still gas at standard conditions. **Fixed** in
  [#82](https://github.com/agugun/arsnt/issues/82): the model's DL counts it as labs do. On this oil the Rs check
  is now +30.9% (the model's oil holds too much gas, consistent with Bo +6.0%), no longer a shape the EOS can't
  follow: regressing kij, the C10+ MW and the pseudo-components' Tc and Pc against this Rs gives Bo 1.3%, Rs 2.4%
  and density within 1.8%, all within tolerance.
- **Since [#84](https://github.com/agugun/arsnt/issues/84)** the fluid modeler does that regression when Bo or Rs
  miss: `arsnt study build fluid PVT1512` builds to `qc_ready` with no miss to accept. kij 0.0328 → −0.0203, C10+
  molar mass ×1.070, pseudo-component Tc ×1.050 and Pc ×1.047 (no bound reached); Psat +0.1%, Bo −1.4%, Rs +2.4%,
  viscosity +5.5% (LBC, regressed after). The QC report: 24 pass, 2 warn (CCE relative volume 2.5%, single-flash GOR
  136 vs 149.9, −9.1%), 0 fail.
- The first report found, 15/9-11 (Statoil Prolab LAB 82.10, dew point 292 barg at 103.5 °C), is a gas
  condensate. The fluid modeler builds black oils only. ([#74](https://github.com/agugun/arsnt/issues/74), an idea)

## Study input from a deck, or from another study

**Source.** SPE9 (`spe9/SPE9.DATA`) and Norne (`norne/NORNE_ATW2013.DATA`) from OPM's
[opm-tests](https://github.com/OPM/opm-tests), fetched by `tools/fetch_open_data.sh` into
the samples folder's `opm-tests/` (ODbL for Norne, as opm-tests gives it). And Volve's reservoir model,
`VOLVE_2016.DATA` and the 32 files it includes (about 190 MB), from Equinor's
[Volve data village](https://www.equinor.com/energy/volve-data-sharing) (the Volve volume's
`Reservoir_Model-Eclipse_model/Volve_sim_model_PPA-Eclipse Res Model/`); its licence, based on CC BY 4.0, asks for
credit to Equinor and the former Volve licence partners and a link to its terms, and forbids selling the data. Set
`VOLVE_DECK` to its `VOLVE_2016.DATA`. Nothing is typed by hand: the data manager reads each deck itself.

**What it checks** (`testing/deck_study_check.py`, in a new workspace with auto-approve, about a minute per deck):

1. `arsnt data from-deck <study> <deck> --check --json` writes nothing; then the load, and `arsnt data verify`.
   - **Stored**: every table in `data_deck_rows` (fluid, res and well tables, per the report). The deck's spec and
     grid are in `data_deck`, and the grid and arrays are filed in `data/deck/load-NNN/` with their sha256.
   - **Read back**: `study_data`'s deck dataset has the check report's grid, schedule mode, coverage, tables per
     model and wells. The period is read back from it and from the study.
   - **Consumed**: `arsnt study build` fluid, geo, res and well, then the deck; `arsnt study compare --deck-only`
     finds the source deck again.
2. `arsnt data from-study` into a new study: the same three checks.
3. A file in the source study's `load-NNN/` changed after loading: `from-study` stops and names it (the file is
   restored after).

```bash
testing/deck_study_check.py --decks spe9,norne,volve    # prints PASS or FAIL per check
testing/deck_study_check.py --decks spe9 --keep
```

**Last run (2026-12-05, with the fix for #182): SPE9 and Norne, 74 of 74 checks pass; Volve, 35 of 35, then 6 of 6
with `--after-accept` once a person had accepted its two decks' initial states.**

| | SPE9 | Norne |
| --- | --- | --- |
| Grid (active cells) | 24 × 25 × 15 (9,000) | 46 × 112 × 22 (44,927) |
| Wells | 26 | 36 |
| Table rows stored, tables | 198 in 13 | 5,773 in 15 |
| Grid and array files in `load-001/` | 6 | 29 |
| Schedule | carried verbatim | carried verbatim |
| Models rebuilt, deck compared | all four; the source deck again | all four; the source deck again |
| `from-study` | the same | the same; stops on a changed `EQLNUM.INC` |

Before [#90](https://github.com/agugun/arsnt/issues/90), eight failed, two per study: the study's period wasn't
read back after loading (`study.json` kept the period given at `study init`, and `study_data` didn't report the
deck's). **Fixed**: from-deck and from-study now set the study's period to the deck's (SPE9 2015-01-01 to
2017-06-19, Norne 1997-11-06 to 2006-12-01), and `study_data` reports it. Also found: `data from-deck --json` printed
its text summary before the JSON; **fixed** in [#91](https://github.com/agugun/arsnt/issues/91).

**Volve** (108 × 100 × 63, 203,522 active cells) passes since 0.6.0. Its deck tasks stop at the initial state,
which has warnings for a person to look at (`arsnt results open --deck N --init`, `arsnt review accept-init N`);
`--after-accept` in the same workspace then completes them and compares (#182). Each compare finds the source deck
again, with the items the import dropped because Flow refuses them: EQLOPTS `MOBILE` and `QUIESC` (#177), and
`PRIORITY` (#180).

Before 0.6.0 Volve was refused before anything was read. **Fixed**, in 0.6.0:

- **OPM's parser stopped on what Eclipse accepts**: `ROCK` has 13 records where `TABDIMS` declares 12 PVT regions (the
  13th marked `#13`), and `RSVD` likewise has more tables than `EQLDIMS` declares; `data from-deck` ended in a Python
  traceback. Extra records and stray text are now tolerated as Eclipse does, each listed as a data warning
  ([#92](https://github.com/agugun/arsnt/issues/92)).
- **The importer refused it on purpose**: "active cell count changed by MINPV/PINCH (386892 -> 203522); array
  mapping would be ambiguous". Volve's `ACTNUM` leaves 386,892 cells active, and its minimum pore volume and pinch-out
  rules remove 183,370 more. The importer now uses OPM's own map of the active cells
  ([#93](https://github.com/agugun/arsnt/issues/93)).
- **Then the models and the deck**: the fluid's RSVD above the PVTO's saturated Rs is a warning (#168), EQUIL records
  for regions no cell uses are kept (#170), SWFN, SGFN and SOF3 are read (#169), ADDZCORN is applied to ZCORN (#174),
  edit operators are applied once (#175), and the EQLOPTS items and PRIORITY that Flow refuses are dropped, with a
  warning (#177, #180).

## SCAL workbook and contacts

**Sources.**
- **SCAL:** [Sodir's 31/2-5 special core analysis](https://factpages.sodir.no/pbl/wellbore_documents/210_15_Special_core_analysis_by_CORELAB.pdf)
  (Core Laboratories UK, file UKSCAL 311-81039, for A/S Norske Shell; NLOD, possibly with third-party rights, so not
  committed). Plugs **9B** (7,785 mD air, Swi 25.0 %) and **5B** (1,004 mD, Swi 26.4 %) were tested both water-oil
  and gas-oil, so each is one rock type from one plug: SATNUM 1 and 2. Capillary pressure wasn't measured.
- **Contacts:** Norne's EQUIL (`INCLUDE/PETRO/E3.prop` in opm-tests): five regions; EQLNUM 1 (C+D, Garn) is datum
  2,582 m at 268.56 bar, WOC 2,692 m, GOC 2,582 m.
- **The geo model** the res model sits on is the test suite's synthetic one (`tests/study_data.py`), moved down
  580 m into Norne's EQLNUM 1 depths, with SATNUM by zone (TopRes 1, MidRes 2): a carrier, not data under test.

**Typed by hand** (`arsnt/samples/derived.py`, every value with its page; `arsnt samples derive`):
- the **measured** workbook: the two plugs' tables as printed, in fractions, with Sg = 1 − liquid saturation; Pc left
  blank;
- the **Corey** workbook: parameters **fitted** to those tables, since the report gives none. Swc, Sorw and krw_max
  come from the end points; nw, now and the gas-oil parameters are least-squares fits (rms 0.01–0.035). The gas-oil
  tests stop before residual oil (Sg 0.24 and 0.34), so Sorg is a fit: 9B's nog reaches its bound (8), 5B's krg_max
  its bound (1);
- a **measured, completed by hand** workbook (made by the script): each gas-oil table gets one end point, kro 0 at
  Sg = 1 − Swc − Sorg, with Sorg and krg_max from the Corey fit. An engineer would do this; it lets the rest of the
  path be checked.

```bash
testing/scal_contacts_check.py      # SCAL_MEASURED= / SCAL_COREY= for the workbooks; prints PASS or FAIL per check
```

**Last run (2026-12-04, with #101, #99, #100, #98 and #102): all 38 checks pass.** Since #100 the measured
workbook stops at the data manager, so it has 2 checks instead of 10.

| | Measured | Corey | Measured, completed by hand |
| --- | --- | --- | --- |
| Data manager | pass: res not ready, a required gap per SATNUM asks for the SGOF end point (Sorg) (since [#100](https://github.com/agugun/arsnt/issues/100)); the workbook filed in `data/scal/`, not stored as SCAL | ready | ready |
| Stored: `data_scal` (SATNUM 1, 2), workbook in `data/scal/`, contacts, sources | — | pass | pass |
| Read back: the rock types (`study_data_rows scal`) | — | pass | pass |
| Read back: the contacts, and their source | — | pass: `study_data_rows contacts`, `grid.json` named (since [#98](https://github.com/agugun/arsnt/issues/98)) | pass |
| Res built | — | pass (since [#101](https://github.com/agugun/arsnt/issues/101)) | pass |
| SWOF per SATNUM, EQUIL | — | pass: SWOF from the Corey end points; EQUIL is Norne's EQLNUM 1 | pass: SWOF is the workbook's points; EQUIL is Norne's EQLNUM 1 |
| Assumptions | — | invent nothing | invent nothing; say Pc was blank (since [#99](https://github.com/agugun/arsnt/issues/99)) |

The workbook gaps #58 names are reported, not filled in: no unit system, and Sw not increasing, are required gaps.

**Found:**
- **Contacts can't be read back** ([#98](https://github.com/agugun/arsnt/issues/98)): `study_data_rows` has no contacts dataset, and `study_data` shows only a
  count, with no source, although they came from `grid.json`. The res modeler reads them internally.
  **Fixed**: `study_data_rows contacts` gives them as stored, with their source; `study_data` names the geo spec
  as their source and gives their values.
- **A blank Pc becomes 0 silently** ([#99](https://github.com/agugun/arsnt/issues/99)): the reader fills Pcow and Pcog with 0 and nothing says so.
  **Fixed**: a blank Pc is a recommended gap and an assumption of the res model (0, no capillary transition); an
  explicit 0 is neither.
- **An SGOF that ends before kro = 0 passes as ready** ([#100](https://github.com/agugun/arsnt/issues/100)): the reader reports it as recommended, the data
  manager says res is ready, then the res validator rejects it.
  **Fixed**: what the res validator refuses (the oil kr not reaching 0, the first kr not 0, SGOF not from Sg 0, kr
  going the wrong way) is a required gap in the reader; the end-point gap asks for Sorg (or Sorw) or the end point.
- **Corey with Sgc = 0 crashed the res build** ([#101](https://github.com/agugun/arsnt/issues/101)): the SGOF got two rows at Sg = 0.
  **Fixed**: a fixed row is added only where the Corey curve has no point (also for Sorg = 0 and Sorw = 0).
- **Contacts per EQLNUM can't be loaded** ([#102](https://github.com/agugun/arsnt/issues/102)): a list of contacts in `geo.json` (Norne's five) crashes the loader
  with `'list' object has no attribute 'get'`, though the res modeler takes contacts per EQLNUM.
  **Fixed**: `data_contacts` keeps the EQLNUM. Norne's five load, read back per region with their source, and build
  EQUIL per EQLNUM (EQLNUM by layer on the carrier's five layers, with the Corey workbook).

## Geo inputs: tops, LAS logs, grid spec

**Sources.**
- **Logs:** the [FORCE 2020](https://zenodo.org/records/4351156) LAS files (118 Norwegian North Sea wells; the logs
  NLOD 2.0, from the Norwegian government). Troll West's six wells in block 31/2: 31/2-1, -7, -8, -9, -10 and the
  deviated 31/2-21 S. The logs are **raw**: GR, RHOB, NPHI, resistivity and sonic, indexed in MD from RKB (24–31 m
  above sea level), with each sample's position (X_LOC, Y_LOC, Z_LOC = TVDSS, negative down). No porosity,
  permeability or shale volume log.
- **Tops:** Sodir's formation tops published with the same record
  (`NPD_Lithostratigraphy_member_formations_all_wells.xlsx`: Well identifier, Surface, X, Y, Z, MD; Z is TVDSS,
  negative). 71 rows for the six wells, four formations picked twice in a well (Heather above and below Fensfjord;
  Amundsen in 31/2-8).
- **The grid spec** (`geo.json`, the engineer's): Sognefjord, Fensfjord and Krossfjord tops, 10 + 10 layers, 125 m
  cells over 8 × 25 km (at 250 m the corner points can't reach 31/2-21 S's Sognefjord pick, 10 m short: Troll's
  flanks dip steeply between the wells). No contacts: they are not under test here.

**Interpreted by hand** (`arsnt/samples/derived.py`, `force_2020`), since the logs are raw:
**derived** PHIE (density porosity, matrix 2.65 g/cm³, fluid 1.0, shale-corrected), VSH (GR index between the well's
5th and 95th percentile) and PERM (10^(−2 + 15 PHIE) mD, a generic transform, not Troll core data); and a survey per
well (md, x, y, tvd every 25 m) from the LAS position curves. The tops are Sodir's workbook cut to the six wells'
rows (since #109; columns and values as published). Since #113 the study takes the whole workbook (118 wells): the
build leaves out the 112 wells outside the grid and names them.

```bash
testing/geo_inputs_check.py      # FORCE_2020= for the data folder; prints PASS or FAIL per check
```

**Last run (2026-12-04, with the fixes for #109, #113, #110 and #111): all 17 checks pass.**

| | As delivered | Interpreted by hand |
| --- | --- | --- |
| Stored: each LAS in `data/logs/` byte for byte, sha256 in `data_files` | pass (6 of 6) | — |
| Read back: `log_stats` (unit, samples, depth range, min/mean/max) against lasio, every curve | pass | — |
| Read back: `log_samples` (31/2-9, GR and RHOB, 1540–1560 m MD) against lasio | pass | — |
| Stored: the tops | pass: 67 rows for the six wells, one per well and surface; Z read as an elevation, and said (since [#109](https://github.com/agugun/arsnt/issues/109)) | pass: the same |
| Gaps: tops outside the grid's area | pass: a warning names the 112 wells outside (since [#113](https://github.com/agugun/arsnt/issues/113)) | pass: the build leaves out their 1,754 picks and says so; the surfaces are those of the six wells alone |
| Gaps: no porosity log | pass: a required gap for each of the six wells; geo not ready | — |
| Stored: a survey per well; geo ready | — | pass |
| Consumed: geo built; logs in MD placed in TVD with the surveys (31/2-21 S) | — | pass: 64 × 200 × 20 |
| QC: the surfaces honour the tops, at each pick | — | pass (warn): largest +3.6 m (31/2-1, Fensfjord), mean 1.3 m (since [#110](https://github.com/agugun/arsnt/issues/110)) |
| QC: the model honours the upscaled logs | — | pass |
| No contacts: no HCPV, the pore volume reported, and said | — | pass: pore volume 6,351 million rm³ (since [#111](https://github.com/agugun/arsnt/issues/111)) |

The QC's other warnings are real and the reviewer's: Krossfjord is picked in two wells only, so 19 % of the Fensfjord
zone is pinched to the minimum thickness; and the wells don't predict each other's porosity (leave-one-out RMSE 0.079),
as expected of six wells 2–25 km apart in a faulted field built without faults.

**Found:**
- **Sodir's tops workbook isn't read as tops** ([#109](https://github.com/agugun/arsnt/issues/109)): its well column is "Well identifier", which isn't a
  well-name variant, so the file goes to "other" and the study gets "no tops table". Its Z is TVDSS as an elevation
  (negative), where the tops' tvd is positive down.
  **Fixed**: "Well identifier" and "wellbore name" are well-name variants; a Z that is negative throughout is read as
  an elevation (tvd = −Z), and a warning says so; a Z with both signs is a required gap.
- **Tops outside the grid's area shape its surfaces** ([#113](https://github.com/agugun/arsnt/issues/113)): with the whole workbook (118 wells), each surface
  is kriged from every pick, including wells in other fields up to 100 km away: Sognefjord's surface misses by up to
  1,680 m (35/8-4), and the wells outside are clamped onto the grid's edge columns. Nothing reports them.
  **Fixed**: the data manager warns which wells' tops lie outside the grid's area (with a 3-cell margin); the build
  uses only the picks inside, names the wells it left out in its assumptions, and refuses a surface with no pick
  inside.
- **The QC reads the surface at the well's cell centre, not at the pick** ([#110](https://github.com/agugun/arsnt/issues/110)): the build krigs each surface
  exactly through the picks, but the check compares the pick with the surface at the centre of the cell the well is
  in, 128 m away on a 0.1 m/m dip: +15.5 m, over the 10 m limit. At the pick the surface is within 3 m.
  **Fixed**: the build keeps the grid's corner points (`layer_nodes.npy`), and the QC reads each surface at the
  pick's own x, y, bilinear between them as the corner-point grid is (versions built before: between the cell
  centres). Measured that way, the 250 m grid misses 31/2-21 S by 10.4 m (the kriged surface dips to the pick
  between corner points 250 m apart), so the spec here is 125 m.
- **Without contacts the geo summary calls the whole pore volume hydrocarbon** ([#111](https://github.com/agugun/arsnt/issues/111)): 6,903 million rm³, 100 %
  of the pore volume, and no assumption says there was no OWC.
  **Fixed**: with no OWC the zones' HCPV is left out; the assumptions and the spoken summary give the pore volume
  and say there is no OWC, and the QC's HCPV finding is n/a.
- Noted, not failing on this data: the build and the QC put each well in one column, at the mean x, y of **all** its
  tops (shallow ones too). For 31/2-21 S that is 112 m from where it crosses the Sognefjord (half a cell); for a well
  as deviated as 31/2-19 S (tops spread over 1.35 km) it could be several cells.

## Well inputs: wellheads and surveys

**Sources.** Troll West's six exploration wells of the geo section (block 31/2), from the FORCE 2020 LAS position
curves (X_LOC, Y_LOC, Z_LOC = TVDSS, with MD from RKB). No open, non-Volve source with real perforations and
controls was found (Teapot Dome's CC0 archive is described as well logs and couldn't be fetched here), and these
wells were never produced: real perforations and controls are Volve's, in
[Volve's raw data](#volves-raw-data-every-type-together) (#60's comment).

**Derived** (`arsnt/samples/derived.py`, `force_2020`), from the LAS positions:
- `wells.csv`, a wellhead list as one comes: Wellbore, Purpose (EXPLORATION), Easting, Northing, KB (m) (the top
  station's position; KB = MD − TVDSS there, 24–31 m). No phase;
- `surveys_xyz.csv`: 31/2-1, -7, -9 as MD, Easting, Northing, TVDSS every 25 m;
- `surveys_incazi.csv`: 31/2-8, -10, -21 S as MD, Inclination, Azimuth, the direction between neighbouring stations;
- `trajectory.csv`: every well's real x, y, TVDSS, which minimum curvature should give back.

```bash
testing/well_inputs_check.py      # TROLL_WELLS= for the tables; prints PASS or FAIL per check
```

**Last run (2026-12-04, with the fixes for #118 and #119): all 12 checks pass.**

| Check | Result |
| --- | --- |
| Stored: `data_surveys`, both forms (488 stations), read back exactly | pass |
| Stored: `data_wells`, the six wellheads; the originals in `data/tables/`; read back | pass (since [#118](https://github.com/agugun/arsnt/issues/118)) |
| Consumed: x/y/TVDSS trajectories, across and in TVDSS | pass: as given |
| Consumed: inc/azi trajectories across | pass: from their wellheads, within 0.2–0.4 m (since [#118](https://github.com/agugun/arsnt/issues/118)) |
| Consumed: inc/azi trajectories in TVDSS | pass: within 0.03–0.66 m, the KB read from `wells.csv` (since [#119](https://github.com/agugun/arsnt/issues/119)) |
| Gaps: no perforations (required) and no controls (reported) | pass (since [#118](https://github.com/agugun/arsnt/issues/118)) |
| Well not ready | pass |

**Found:**
- **A wellhead list isn't a wells table** ([#118](https://github.com/agugun/arsnt/issues/118)): the table is recognised only with type **and** phase, so a
  list of wells with their positions (as wellhead data comes, and as exploration wells are) gives "no wells table",
  which hides the perforation and control gaps. Nor are type and phase checked: EXPLORATION is taken, and any type
  but INJECTOR is treated as a producer.
  **Fixed**: a table of well names with x, y is a wells table; type and phase are needed only for the wells with
  perforations, controls or history, and checked there (PRODUCER or INJECTOR; OIL, WATER, GAS or LIQ). Wells with
  none of these serve their trajectories and logs only, stay out of the well model, and a warning names them.
- **Inclination/azimuth surveys: start point and datum** ([#119](https://github.com/agugun/arsnt/issues/119)): with no wellhead for a well, minimum
  curvature starts silently at x = 0, y = 0 (with a wells table, as here since #118, it starts at the wellhead); and
  its TVD is measured from the MD datum (the rig floor), not sea
  level, so it lies one KB (25–31 m here) below TVDSS tops and logs. The KB in the wells table isn't read.
  **Fixed**: the wells table's KB (KB, RKB, "KB (m)", datum elevation …) is stored and brings the survey to TVDSS;
  an inc/azi survey with no start point is a required gap, and one with no KB a warning.

## Production history: a generic monthly table

**Source.** Norne's per-well history from OPM's opm-tests (ODbL), already local: the Eclipse run's history vectors
(WOPTH, WWPTH, WGPTH: oil, water and gas produced) and its injection (WWIT, WGIT: Norne's schedule gives injection as
rate controls from the reported volumes), 36 wells, November 1997 to December 2006. Sodir's monthly production is per
field, and ARSNT's history is per well, so Norne stands in for it (#61's comment).

**Written as a plain table** (`arsnt/samples/derived.py`, `norne_history`), the format only: 
`Norne monthly production.csv` with the column names a person would use (Wellbore, Month, Oil (Sm3), Water (Sm3), Gas
(Sm3), Water injected (Sm3), Gas injected (Sm3), Days on), 1,626 well-months; `wells.csv` (Well, Type, Phase, Group,
I, J, from the deck's WELSPECS, typed by the history: 9 injectors, 4 of them WAG); `totals.csv`, each well's totals,
which the table sums to within 0.3 Sm³.

```bash
testing/history_check.py      # NORNE_HISTORY= for the tables; prints PASS or FAIL per check
```

**Last run (2026-12-04, with the fixes for #123 and #124): all 7 checks pass.**

| Check | Result |
| --- | --- |
| Stored: `data_production`, one row per well and month; the original in `data/tables/` | pass: 1,626 rows, the units (Sm3) with the source (since [#123](https://github.com/agugun/arsnt/issues/123)) |
| Read back: totals per well and phase (`study_data_rows history`) | pass: exact |
| Consumed: the well history gives the run's totals per well and phase | pass: exact (since [#124](https://github.com/agugun/arsnt/issues/124)) |
| Consumed: the WAG injectors (C-1H, C-3H, C-4AH, C-4H) keep both water and gas | pass (since [#124](https://github.com/agugun/arsnt/issues/124)) |
| Combined: production vs well types holds | pass |
| Combined: a producer given injection (B-1H) is reported | pass: "B-1H is a producer but reports injection" |

**Found:**
- **A production table with units in its column names isn't read** ([#123](https://github.com/agugun/arsnt/issues/123)): "Oil (Sm3)", "Water injected (Sm3)"
  and "Month" match none of the variants, so the file is left "not recognised (left in the inbox)", without saying which
  columns were missing. "Days on" isn't read either.
  **Fixed**: a name with its unit in brackets, or a known unit after an underscore, matches on the name alone, and the
  unit goes with the source ("units: oil Sm3, …"); "Month" and "Period" are dates, "Days on" producing time; gas
  injection and producing hours have variants; a table no role takes is a warning naming the closest role and the
  columns it lacks.
- **A WAG injector's history keeps one phase** ([#124](https://github.com/agugun/arsnt/issues/124)): the well history takes only the injector's phase from the
  wells table, so Norne's C-1H, C-3H, C-4AH and C-4H keep their water and lose their gas: 8.68 billion Sm³, all of
  Norne's gas injection.
  **Fixed**: each month's water and gas injection are their own events, with their phase (`well_events.inj_phase`);
  a month that took both (31 of the WAG well-months here) is two, the continuing phase first and the other from
  mid-month, each at its volume over its days, and the deck writes each with its phase.

## File data: SEG-Y, surfaces, grids, documents, images

**Sources** (`arsnt samples list -v`):
- **SEG-Y:** USGS Open-File Report 99-449, the GYRE 1997 cruise over the Bryant Canyon, Gulf of Mexico: processed
  line 4, `line4pro.sgy` (10.8 MB; 334 traces, 8,000 samples at 0.5 ms), public domain. #62's first candidate, F3
  Netherlands, is too large for this machine; USGS's NAMSS and ScienceBase stop at bot checks.
- **Grids:** Norne's `NORNE_ATW2013.EGRID` and `IRAP_1005.GRDECL` (OPM's opm-tests, ODbL).
- **Documents:** Sodir's 31/2-5 SCAL report and 15/12-4 PVT report (PDF, NLOD). No real open Word document was found.
- **Images:** three Sodir core photos of 31/2-5's Sognefjord cores (JPEG, NLOD), dropped in an inbox folder named
  after the well, `31_2-5/`, with 31/2-5's wellhead from Sodir FactMaps as a one-row `wells.csv` (since #128: the
  study has to know the well).
- **Surfaces:** no real open non-Volve IRAP or ZMAP surface was found, so Troll West's Sognefjord and Fensfjord
  surfaces from the geo model of the geo section are written in both formats (**derived**;
  `scripts/troll_surfaces.py`): they test the file path, not the surfaces.

`segyio` comes with ARSNT's geo extra since #129 (#62 compares ARSNT's SEG-Y inspection with it). ResInsight and
xtgeo aren't installed here, so "opens" is segyio for SEG-Y, `opm.io` for EGRID and GRDECL, the header for the
surfaces, and the file signature for JPEG and PDF.

```bash
testing/file_data_check.py      # SAMPLES= and NORNE= for the data folders; prints PASS or FAIL per check
```

**Last run (2026-12-04, with the fix for #128): 12 of 12 checks pass.**

| Check | Result |
| --- | --- |
| Stored: each file in `data/<category>/` (seismic, surfaces, grids, documents, images), byte for byte, sha256 in `data_files` | pass (12 files) |
| Stored: the core photos tied to their well, 31/2-5; `study_files(well='31/2-5')` finds them | pass (since [#128](https://github.com/agugun/arsnt/issues/128)) |
| Read back: `study_files` by category lists each file | pass |
| Read back: the SEG-Y inspection matches segyio (traces, samples, interval) | pass (segyio in the geo extra since [#129](https://github.com/agugun/arsnt/issues/129)) |
| Consumed: the geo modeler finds the grids and surfaces through `study_files` | pass |
| Consumed: every stored file opens (segyio; `opm.io` EGrid 46 × 112 × 22, 44,431 active; GRDECL parsed; headers, signatures) | pass |

**Found:**
- **A file can't be tied to a well** ([#128](https://github.com/agugun/arsnt/issues/128)): only a LAS file gets a well (from its header). Core photos,
  reports and other per-well files go in with none, even in an inbox folder named after the well, so
  `study_files(well=…)` can't find them.
  **Fixed**: a file in an inbox folder named after one of the study's wells (wells, tops, logs, surveys or history;
  `31_2-5` and `31 2-5` are 31/2-5) is that well's; a numbered folder that names no well is a warning.
- **SEG-Y inspection needs segyio, which isn't a dependency** ([#129](https://github.com/agugun/arsnt/issues/129)): without it the inspector returns
  nothing, so a SEG-Y file is catalogued with no traces, samples or interval, and nothing says why. It worked here
  only because the script installs segyio.
  **Fixed**: segyio is in ARSNT's geo extra (installed by `tools/install.sh` and CI) and checked by `arsnt doctor`; a
  file it can't inspect, or no segyio, is a data warning saying why, and the file is still catalogued.

## Volve's raw data: every type together

One real field with every data type at once, as Equinor gives it (#95). The other sections test each type on its
own open data; here they come together, in the formats of one operator's tools (OpenWorks, Landmark EDM, Equinor's
LAS), and what each reader does to the others shows.

**Source:** [Equinor's Volve data village](https://www.equinor.com/energy/volve-data-sharing) (catalog
`equinor_asa_volve_data_village`, volume `volve`), under Equinor's licence based on CC BY 4.0. Only what the checks
need is downloaded, 102 files, 845 MB; the 3D seismic cubes (TBs) and the OpenWorks archive (59 GB) are left out:

| Folder | What | Read as |
| --- | --- | --- |
| `Production_data/` | the daily production workbook | history (Volve's reader); the wells' type and phase (#203) |
| `Geophysical_Interpretations/Wells/` | OpenWorks well picks and perforations | tops (#189), perforations (#190) |
| `Geophysical_Interpretations/Horizons/`, `Faults/`, `Fault_polygons/` | 32 OpenWorks horizon exports (depth and time), fault sticks, fault polygons | surfaces and faults (#191, #202) |
| `Well_logs_pr_WELL/` | petrophysical LAS of 15/9-F-1 C, F-11, F-12 and F-14 | logs (#186, #187, #188) |
| `Well_technical_data/EDM.XML/` | the Landmark EDM export (289 MB; `Compass/` is empty) | wells and definitive surveys (#192) |
| `Seismic/VSP/` | the 15/9-F-15 A VSP and the checkshots | seismic and well data, under their well (#193) |
| `Reports/` | the PUD (PDF) | a document |

Nothing is typed in by hand. Two studies: **VOLVE_RAW** takes the whole extract as it came; **VOLVE_GEO** takes what a
geo model of the Hugin reservoir needs (the picks, EDM for the surveys, the LAS of the two wells whose extract holds
an interpretation, the Hugin horizons) with a `geo.json` written by the script, the engineer's part: Hugin top to
base, 10 layers, 100 m cells around the F wells, the top from its depth horizon. A third, **VOLVE_WHOLE**, takes the
raw data to a deck (below).

```bash
export VOLVE_RAW=<the extract's folder>   # or: source <data library>/arsnt-data.env
export VOLVE_DECK=<Volve's VOLVE_2016.DATA> # for the whole study
testing/volve_raw_check.py --ws ~/arsnt-testing/volve-raw    # phase 1: PASS or FAIL per check; about 4 minutes
```

**Last run (2026-12-06, with the fixes for #186–#193, #201–#203, #207 and #209): phase 1, 32 of 32; phase 2, 3 of
3**, the whole study's initial state accepted by a person in between.

| Check | Result |
| --- | --- |
| Production: stored, read back (each well's volumes, pressures and hours as in the workbook), replayed as history | pass: 15,634 days, 7 wells, 526 history events |
| Tops: stored and read back (x, y, TVDSS as the export gives them); the picks left out said | pass: 320 picks, 34 wells, 16 surfaces; 89 left out (eroded, faulted out, not logged, not reached, crossed again, no TVDSS) |
| Wells: EDM's named wellbores with wellhead and KB; the definitive surveys as EDM gives them (metres, TVDSS) | pass: 31 wells (28 unnamed wellbores, relief well plans among them, left out and said), 4,452 stations, 26 wells |
| Wells: type and phase from the production workbook | pass (since [#203](https://github.com/agugun/arsnt/issues/203)): F-1 C and F-5, whose type changes, said |
| Perforations: stored; the undated ones open from the well's first production | pass: 44 intervals, 9 wells |
| Wells: consumed, a trajectory for each completed well with a survey | pass: 6 wells |
| Logs: each LAS stored byte for byte, tied to its well (the NO prefix dropped); porosity looked for per well | pass: 7 files, 4 wells; PHIF read as porosity; F-11 and F-14 have none in the extract, and that is said |
| Files: horizons as surfaces with their domain and CRS, faults, the VSP as seismic under 15/9-F-15 A, the PUD | pass: the two-horizon Seabed export with both horizons (since [#202](https://github.com/agugun/arsnt/issues/202)) |
| Every file filed, or said and left in the inbox | pass: 100 filed; not recognised: `Horizon-OW-IO-formatfile.xml` (OpenWorks' format definition), `Volve F.edm.zip` (the XML zipped) |
| Geo (VOLVE_GEO): ready, built, the Hugin top from its depth horizon, logs in MD placed in TVD with EDM's surveys | pass: 45 × 47 × 10; the horizon +0.5 m from its 17 tops on average, 9.8 m at most (F-1 C) |

### The whole study: raw data, the gaps from the deck

**VOLVE_WHOLE** takes the extract to a deck that initialises, filling what the raw data lacks from Volve's own deck
(`VOLVE_2016.DATA`, read into a study VOLVE_DECK), and says where each part comes from. The script then stops: a
person accepts the initial state, and phase 2 runs Flow.

```bash
export ARSNT_CONFIG=~/arsnt-testing/volve-raw/arsnt.toml
arsnt results open --deck 1 --init                    # you: look at it
arsnt review accept-init 1                            # you: accept it (a person, at a terminal)
testing/volve_raw_check.py --ws ~/arsnt-testing/volve-raw --after-accept    # phase 2: the run
```

| Input | From |
| --- | --- |
| History, wells' types (#203), perforations, tops, logs | the raw data, as in VOLVE_RAW; the F-11 and F-14 logs left out (no porosity); the perforation export's F wells only |
| Wellheads, surveys | EDM, the surveys **tied to the picks in depth** (below), in files named so in place of the EDM export |
| Fluid | the deck's PVT tables of PVTNUM 5, the region with the most pore volume (36%), as one region |
| SCAL | the deck's SATNUM 1 (83% of the pore volume), its SWFN, SGFN and SOF3 as SWOF and SGOF |
| Contacts, rock | the deck's EQLNUM 5: OWC 3000 m, datum 3060 m at 337 bar; no gas cap |
| Types the raw data lacks | F-1 B an injector, F-11 B a producer (perforated, never in the workbook) |
| Perforations the export lacks | F-1 C and F-15 D (they produce with none): the MD where EDM's survey crosses the deck's open connections |
| The workbook's 15/9-F-11 | read as F-11 B (F-11's survey stops at 292 m) |
| Grid (`geo.json`) | BCU to Hugin base from their depth horizons: 3 layers over the Draupne and Heather, 10 over the Hugin, 50 m cells (90 × 93 × 13) |

| Check | Result |
| --- | --- |
| The deck read; fluid from its PVTNUM 5 validated and approved | pass |
| Geo, res and well ready; no well produces without a perforation (#207) | pass |
| Geo, res and well built and approved; the wells get deck names (#209) | pass: 6 names longer than 8 characters, F-1B … F-15D |
| The deck built, passes the OPM parser and initialises | pass: oil in place 89.3 million Sm³, 327 bar, no warnings |
| It waits for a person to accept the initial state | pass: built with auto-approve off, as the workspace auto-approves the models |
| Phase 2: accepted by a person; Flow runs it to its end; the producers produce oil | pass: 9 years in 3 min; 7.4 million Sm³ of oil |

Oil, simulated against the history (million Sm³): F-12 4.30 / 5.01, F-14 2.12 / 4.47, F-11 B 0.47 / 1.22, F-1 C
0.32 / 0.32, F-15 D 0.17 / 0.17; 7.4 against 11.2. A test of the chain, not a history match: one PVT, SCAL and
equilibration region of the deck's eleven, and porosity from two wells' logs over a 13-layer grid. Why F-14 and
F-11 B fall short isn't looked into; F-11 B's perforations are in the zone above the Hugin.

**Making it fit: EDM's depths and OpenWorks'.** The grid comes from OpenWorks (picks and depth horizons), the
perforations are MD along EDM's surveys, and the two disagree in depth. Every perforation placed on EDM's survey
fell above the Hugin top: the deck builder refused F-11 B's ("outside the grid").
- **EDM's surveys sit up to 45 m above OpenWorks** at the reservoir: at each pick's MD the pick is 2–30 m deeper
  (median, by well) and 12–61 m away. The reader isn't the cause: it gives EDM's own bottom holes (F-12: MD 3465.1 m,
  TVDSS 2998.56 m, offsets 291.31 E, −359.89 N, exactly). The picks were made on other surveys; the perforation
  export's own TVDSS agrees with the picks, not EDM.
- **So each EDM survey is shifted in TVDSS** by the median of its well's Hugin and Heather sand picks less the
  survey (+6 to +43 m; F-1 C +43, F-15 D +39, F-11 B +38). A rigid shift keeps each station step as EDM gives it:
  tying along MD, linear between the picks, stretched the steps, and the well QC's spacing check failed. With it,
  F-11 B's survey gives the export's own TVDSS to a metre (2966.8 against 2966.0 m at 4355 m MD).
- **F-11 B's Hugin perforations are above the Hugin top**, horizon or picks: the export calls them Hugin, at
  2897–3030 m TVDSS, 10–45 m above the top horizon along its kilometre of horizontal hole, with one pick at its
  entry. Hence the grid from the BCU: they fall in the zone above.
- **F-5 is perforated in the Hugin base's last metres**, where the base dips 30 m in 100 m: with 100 m cells the
  cell's base (held at its centre) was 8 m above the interval. Hence 50 m cells.

**What the data has, reported, not pass marks:**
- **The picks and EDM's surveys disagree.** At each pick's MD, the pick's x, y and TVDSS less EDM's survey: horizontally
  12–61 m by well (median), the picks 2–30 m deeper; the shallow picks of F-7, F-9 and F-11 agree to 0.2 m. Rotating
  EDM's offsets by the site's grid convergence (−0.948°) doesn't close it, and KB is 54.9 m for all: the picks were
  made on other surveys. The geo QC's largest tops misfit, −23.3 m (F-11 T2, Hugin base), is the same: sidetracks a
  cell apart with picks tens of metres apart.
- **The history and the perforations name different wellbores.** The workbook's 15/9-F-11 is F-11 B (F-11's own survey
  stops at 292 m; F-11 B was perforated in July 2013, when "F-11" starts producing), and F-1 C and F-15 D produce with
  no perforation in the export (F-1 B and F-15 C have them). F-1 B and F-11 B are perforated with no production, so
  their type is the engineer's to give. A well that produces with no perforation is said (since
  [#207](https://github.com/agugun/arsnt/issues/207)), naming its well's perforated wellbores.
- 15/9-A-15, B-6 and C-2 H are perforated but in no EDM well (other platforms): not placed, and said.
- F-12 and F-14 report negative water volumes on some days: said.

**Found** (each fixed, in 0.6.0):
- **PHIF is porosity** ([#186](https://github.com/agugun/arsnt/issues/186)): Equinor's effective porosity curve wasn't one of the names looked for.
- **The NO prefix is the same well** ([#187](https://github.com/agugun/arsnt/issues/187)): 'NO 15/9-F-12' and 'NO_15/9-F-12' were other wells than 15/9-F-12.
- **Curves are required per well** ([#188](https://github.com/agugun/arsnt/issues/188)): a well whose raw logs and interpretation are separate files was flagged.
- **OpenWorks picks and perforations** ([#189](https://github.com/agugun/arsnt/issues/189), [#190](https://github.com/agugun/arsnt/issues/190)): not recognised; read now, with what they leave out said.
- **OpenWorks horizons and faults** ([#191](https://github.com/agugun/arsnt/issues/191)): filed as other input; filed now with their domain, and a depth horizon can be a surface of the grid.
- **EDM.XML** ([#192](https://github.com/agugun/arsnt/issues/192)): not recognised; Volve's only source of surveys.
- **VSP data** ([#193](https://github.com/agugun/arsnt/issues/193)): its LAS was taken for a log, and its folder named no well.
- **The load stopped** ([#201](https://github.com/agugun/arsnt/issues/201)) on EDM's wells (no type) with a history: `KeyError: 'type'`.
- **A horizon export holding two horizons** ([#202](https://github.com/agugun/arsnt/issues/202)) wasn't inspected.
- **Well types** ([#203](https://github.com/agugun/arsnt/issues/203)) given by the production workbook weren't read.
- **A well that produces with no perforation** ([#207](https://github.com/agugun/arsnt/issues/207)) wasn't said: the deck couldn't flow it.
- **Well names longer than 8 characters** ([#209](https://github.com/agugun/arsnt/issues/209)), the deck's limit (15/9-F-11 B), were only warned about: they get deck names now, and the history match reads the study's history under them.

## The whole study: Troll West to a run

One study, one inbox, everything from Troll West (block 31/2), taken through the data manager, the four modelers and
the deck builder to a run of OPM Flow (#64). Where the open data stops, the gap is filled by hand and said so:

| Input | From | By hand |
| --- | --- | --- |
| Fluid | Sodir's 31/2-14 PVT report (GECO for Norske Shell): composition, CCE, DL, viscosity, typed from its pages (`scripts/type_pvt_31_2_14.py`) | C10+ density 0.911, **derived** from the stock-tank oil's density (the report gives none) |
| Geo | the six FORCE 2020 wells (logs interpreted as in the geo section), Sodir's whole tops workbook, their surveys; `geo.json`: Sognefjord, Fensfjord, Krossfjord, 10 + 10 layers, 125 m cells, SATNUM by zone | — |
| Contacts | Sodir's wellbore history of 31/2-5 (gas 1536–1579 m, oil to an OWC at 1600 m RKB; KB 32 m): GOC 1547 m, OWC 1568 m TVDSS; 31/2-10 (GOC 1541 m sub-sea) and 31/2-17 B (1543 / 1558 m) agree | datum at the GOC at the bubble point, 157.0 barg |
| SCAL | Sodir's 31/2-5 report, Corey fitted (the SCAL section) | — |
| Wells | the six wellheads (the well section) | an engineer's **development plan** (`scripts/troll_development_plan.py`): two horizontal oil producers in the oil leg at 1560 m TVDSS, 1000 m perforated each, ORAT 1500 Sm³/d, BHP ≥ 130 bar. Not data: these wells were never produced |

```bash
testing/whole_study_check.py --ws ~/arsnt-testing/whole-troll    # phase 1: loads, checks, builds, stops at the initial state
export ARSNT_CONFIG=~/arsnt-testing/whole-troll/arsnt.toml
arsnt results open --deck 1 --init                                # you: look at it
arsnt review accept-init 1                                        # you: accept it (a person, at a terminal)
testing/whole_study_check.py --ws ~/arsnt-testing/whole-troll --after-accept    # phase 2: the run
```

Accepting the initial state is a person's decision: `accept-init` needs a terminal, and no agent can accept it, so the
script stops there and says what to do.

**Last run (2026-12-04): phase 1, 20 of 20; phase 2, 5 of 5, the initial state accepted by a person.**

| Check | Result |
| --- | --- |
| Combined checks on the study: perforations vs surveys, production vs well types | pass: nothing reported (the six exploration wells are said to serve logs only) |
| Broken cases, each in its own study: a raw log (no porosity), a perforation beyond its survey, a producer with injection | pass: each reported |
| OWC vs SW logs | not run: the FORCE logs have no water saturation curve |
| `study_data`: all four modelers ready; `complete_task` records the row counts and makes fluid, geo and well ready | pass |
| A request from fluid to data (salinity) blocks fluid and reopens data; resolved, fluid unblocked | pass |
| A log edited in `data/` after loading: refused by the modeler's read, named by `verify`, cleared by a reload | pass |
| Fluid: stops for the engineer's decision (Bo −3.0 %, Rs +11.0 % after regression); accepted | pass |
| Fluid, geo, res, well and the deck built; the deck initialises (oil in place 201 million Sm³, 158.3 bar) and waits | pass |
| `accept-init` refuses without a person; accepted by a person; the deck task completes | pass |
| OPM Flow runs the deck to its end (10 years, 79 s); both producers produce oil | pass: P1 0.058, P2 0.152 million Sm³ |

The run is a test of the chain, not a forecast. With 10 layers over the 200 m Sognefjord zone, the 21 m oil leg and
the GOC sit in one 21 m layer, so the producers draw the gas cap from the start (P1 3.3 billion Sm³ of gas): an engineer
would refine the layers around the oil leg. The two warnings on the initial state (cells within ~10 m of the contacts)
come from the same thick layers.

**Found:**
- **`arsnt results open` prints a traceback** ([#133](https://github.com/agugun/arsnt/issues/133)) for a deck the workspace doesn't have ("deck 1 not found"), where
  `review accept-init` says it in a line (seen when a shell lacked `ARSNT_CONFIG`).
  **Fixed**: the CLI prints a refusal no command catches on one line and exits 2.
- **The fluid misses tolerance after regression** (Bo −3.0 %, Rs +11.0 %; 15/12-4 regressed within it). The C10+
  density here is derived and C7–C9 are generalized: worth looking at before calling it a modeler issue.
- An inbox subfolder named after a category is kept under it: `logs/31_2-9.las` is filed as `data/logs/logs/31_2-9.las`.

