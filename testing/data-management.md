# Data management on real data

This scenario checks that the data manager handles real open data, one data type at a time (#57–#64). Each data
type has to pass three checks:
1. **Stored**: it is in the study's data tables, or filed under `data/<category>/` in the catalog, with its source.
2. **Read back**: the modelers' data tools return it as the source gives it.
3. **Consumed**: the modeler that needs it builds from it.

The data is open data with clear terms (#267): OPM's opm-tests (ODbL) and Equinor's Volve (Equinor's open
licence: credit Equinor and the partners, never sell it). Its files are **never committed** here. Each section links
to the source, says what is an engineer's or reverse-engineered from a deck, and gives the last result; each case's
input is also a folder to copy into a study's inbox (`arsnt samples cases build --to <folder>`, with a README and a
MANIFEST.csv saying where each file comes from). Keep your downloads
outside the repository, in the samples folder (`arsnt samples where`), with a card for each data set saying where it came from (`arsnt samples list -v`).

| Data type | Source | Modeler | Last result |
| --- | --- | --- | --- |
| [Study input from a deck, or from another study](#study-input-from-a-deck-or-from-another-study) | SPE9 and Norne (OPM's opm-tests); Volve (Equinor) | all four, and the deck builder | 2026-12-05: SPE9 and Norne 74 of 74 checks pass (since #90); Volve 35 of 35, then 6 of 6 once a person accepted its initial states (#182) |
| [Geo inputs: tops, LAS logs, grid spec](#geo-inputs-tops-las-logs-grid-spec) | Volve's raw data: OpenWorks picks, EDM, LAS, depth horizons | geo | 2026-12-08: 8 of 8 (TC-04, on Volve since #267) |
| [Well inputs: wellheads and surveys](#well-inputs-wellheads-and-surveys) | Volve's raw data: EDM, perforations, production workbook | well | 2026-12-08: 5 of 5 (TC-05, on Volve since #267) |
| [Production history: a generic monthly table](#production-history-a-generic-monthly-table) | Norne's per-well history (OPM's opm-tests) | well | 2026-12-04: all 7 checks pass (since #124) |
| [File data: SEG-Y, surfaces, grids, documents](#file-data-seg-y-surfaces-grids-documents) | Volve's VSP, horizons and PUD; Norne's grids | the catalog, geo | 2026-12-08: 9 of 9 (TC-07, since #267) |
| [Volve's raw data: every type together](#volves-raw-data-every-type-together) | Equinor's Volve data village (an extract, 102 files, 845 MB) | data, well, geo, the catalog; the whole study (TC-08) to a run | 2026-12-06: phase 1, 32 of 32 with the fixes for #186–#193, #201–#203, #207 and #209; phase 2, 3 of 3, the initial state accepted by a person. TC-08 (2026-12-08): 18 of 18, from the same inbox |

## Before you start

Follow [testing/README.md](README.md#before-any-scenario) for arsnt and a testing workspace. You don't need
ResInsight here; the deck section needs Flow and the open decks
(`tools/fetch_open_data.sh`).

```bash
cd ~/repo/arsnt && source .venv/bin/activate
arsnt setup ~/arsnt-testing                  # once
export ARSNT_CONFIG=~/arsnt-testing/arsnt.toml
```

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

## Geo inputs: tops, LAS logs, grid spec

**Source.** Volve's raw data (Equinor's data village, Equinor's open licence; `arsnt samples fetch volve-raw --from
<folder>`): the OpenWorks well picks, the Landmark EDM export (wells and definitive surveys), every petrophysical LAS of
the extract (15/9-F-1 C, F-11, F-12, F-14) and the Hugin's depth horizons. Nothing typed in by hand; one file is the
engineer's: VOLVE_GEO's `geo.json` (Hugin top to base, 10 layers, 100 m cells a kilometre around the F wells' Hugin
picks, the top from its depth horizon). Two studies: GEO_INPUTS (the picks, EDM and the LAS files as they came) and
VOLVE_GEO (what a geo model of the Hugin needs). Before 1.0 this case ran on other wells whose terms weren't clear
enough to share; it moved to Volve in #267.

```bash
arsnt verify TC-04                          # or: testing/geo_inputs_check.py --ws <new folder>
arsnt samples cases build volve-geo --to <folder>    # the two inboxes, to copy into studies of your own
```

**Last run (2026-12-08): 8 of 8.**

| Check | Result |
| --- | --- |
| Tops: stored and read back, each pick's x, y and TVDSS as in the export | pass: 320 picks, 34 wells, 16 surfaces |
| Tops: the picks left out (eroded, faulted out, not reached, crossed again) said | pass: 89 rows |
| Logs: each LAS stored byte for byte, tied to its well | pass: 7 files, 4 wells |
| Logs: porosity looked for per well (#188) | pass: F-1 C and F-12 have it (PHIF, #186); F-11 and F-14 have none in the extract, and that is said |
| VOLVE_GEO: geo ready, and built | pass: 45 × 47 × 10, pore volume 214.2 million rm³ |
| Consumed: the Hugin top from its depth horizon, how far it is from the tops said (#191) | pass: +0.5 m from its 17 tops on average, 9.8 m at most (F-1 C) |
| Consumed: logs in MD placed in TVD with EDM's surveys, porosity from PHIF | pass: F-1 C 2836–3071 m TVD, F-12 2782–2999 m |

The geo QC notebook flags one fail (11 pass, 3 warn): the build is checked, the QC finding is the engineer's to read.

## Well inputs: wellheads and surveys

**Source.** Volve's raw data: EDM.XML (the wells, their wellheads and KB, the definitive surveys in metres, TVDSS),
the OpenWorks perforations and the daily production workbook (each well's type and phase). Nothing typed in by hand.
One study, WELL_INPUTS. Moved to Volve in #267.

```bash
arsnt verify TC-05                          # or: testing/well_inputs_check.py --ws <new folder>
arsnt samples cases build volve-wells --to <folder>
```

**Last run (2026-12-08): 5 of 5.**

| Check | Result |
| --- | --- |
| Wells: every named wellbore of EDM with its wellhead and KB | pass: 31 wells; 28 unnamed wellbores left out and said |
| Surveys: the definitive surveys stored and read back as EDM gives them | pass: 4,452 stations, 26 wells |
| Type and phase from the production workbook (#203) | pass: 15/9-F-12 producer, F-4 and F-5 injectors |
| Perforations: stored, the undated ones from the well's first production (#190) | pass: 44 intervals, 9 wells |
| Consumed: the well modeler reads them, a trajectory for each completed well with a survey | pass: 9 wells, 9 trajectories |

What the data lacks is said, not filled: wells that produce with no perforation in the export (F-1 C, F-11, F-12,
F-14, F-15 D), and perforated wells with no production (B-6, A-15, C-2H: other platforms; F-11 B, F-12, F-14, F-1 B).

## Production history: a generic monthly table

**Source.** Norne's per-well history from OPM's opm-tests (ODbL), already local: the Eclipse run's history vectors
(WOPTH, WWPTH, WGPTH: oil, water and gas produced) and its injection (WWIT, WGIT: Norne's schedule gives injection as
rate controls from the reported volumes), 36 wells, November 1997 to December 2006. The directorate's public monthly
production is per field, and ARSNT's history is per well, so Norne stands in for it (#61's comment).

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

## File data: SEG-Y, surfaces, grids, documents

**Sources**, all with clear terms:
- **Seismic:** a VSP of well 15/9-F-15 A, SEG-Y as recorded (Volve, Equinor's open licence).
- **Surfaces:** Volve's Hugin top and the Seabed, OpenWorks depth horizons (the Seabed export holds two horizons,
  depth and time).
- **Grids:** Norne's `NORNE_ATW2013.EGRID` and `IRAP_1005.GRDECL` (OPM's opm-tests, ODbL).
- **Documents:** Volve's plan for development and operation, the PUD (PDF).
- **Images:** no open image with clear terms is in the library: the image path stays on the unit tests (#267).

One study, FILES_REAL, its inbox the six files renamed by category. Moved to these files in #267.

```bash
arsnt verify TC-07                          # or: testing/file_data_check.py --ws <new folder>
arsnt samples cases build files --to <folder>
```

**Last run (2026-12-08): 9 of 9.**

| Check | Result |
| --- | --- |
| Stored: each file catalogued in its folder (seismic, surfaces, grids, documents), byte for byte with its sha256 | pass: 6 files |
| Read back: `study_files` by category lists each | pass: 1, 2, 2 and 1 |
| Read back: the SEG-Y inspect output matches segyio | pass: 312 traces, 1997 samples, 0.25 ms |
| Consumed: the geo modeler finds the grids and surfaces | pass: 4 of 4 |
| Consumed: every stored file opens | pass: the VSP in segyio; the Hugin top (184,066 points) and the Seabed (2 horizons, 516,254 points) in ARSNT's reader; the EGRID (46 × 112 × 22, 44,431 active) and the GRDECL in opm.io; the PUD's PDF signature |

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
person accepts the initial state, and phase 2 runs Flow. This is TC-08 since #267 (`arsnt verify TC-08` accepts the initial state on its
reference match, in verify's own workspace). Its inbox is the case folder `volve-whole` (`arsnt samples cases build
volve-whole --to <folder>`), where MANIFEST.csv marks the three inputs **reverse-engineered** from the deck (`geo.json`'s
contacts, rock and SCAL; `wells from the deck.csv`; `perforations from the deck.csv`) and the four **derived** from raw
files. The fluid is built from the deck's tables, not from an inbox file: no command does that yet, so the case
folder's README says so.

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

