![User Guide illustration 6](images/user-guide-006-57154d38a318.png)

*Figure U-2. Study workflow, model dependencies and decisions.*

## Study

A study is one simulation activity with a specific goal, such as a 20-year waterflood forecast for one field. It carries the workflow in the Overview table from data to prediction: step 1 is the study's data task, steps 2 to 6 its geo, fluid, res and well tasks, step 7 its deck task, steps 8 and 9 its run task, and step 10 its optional match task. Each task belongs to one agent. The study's board says which task is ready, and each agent does only its own. The `study` skill hands each agent its ready task and tells you when something needs you (a missing file, a review, a yes before a run).

**The full cycle.** The agents do the work; the steps marked *you* wait for you.

1.  **Start the study** with its goal, dates and report steps.

2.  **Data:** put the files in the inbox, the production history too if the field has produced; the data manager checks and loads them (Preparing model inputs).

3.  **Models:** geo, fluid, res (after geo) and well. *You* review each version: its QC report, comments, then approve or reject it in a terminal (Approving a model). A rejected version comes back as a new one (Building models, Reviewing a model).

4.  **Deck:** built from the four approved models. *You* accept its initial state before it runs (Running simulations and results).

5.  **Run:** the history, then the forecast under the prediction controls to the study's end date.

6.  **Match** (optional, needs production history): misfit, setup, base case, sensitivity, search, proposal. *You* accept it; the modelers build new versions, *you* approve them; the deck is rebuilt, *you* accept its initial state, and its run confirms the match (History matching).

7.  **Forecast:** the matched deck's run to the end date (Prediction).

8.  **Forecast scenarios** (optional): other forecast cases from the same base, with new wells or new controls, run and compared in one report (Forecast scenarios).

9.  **Results:** the results viewer opens the run, and the study is complete.

10. **Report** (when you want one): the study report, one HTML and Word document from the database, for you to edit and hand in (Study report).

`> start a study FieldA_WF: waterflood with 2 injectors, 20 years from January 2026, quarterly reports`

The agent reads the study back (name, requirement, period, start date, report frequency) and, on your yes, gives you its `arsnt study init` command to run in your terminal. Starting a study is your call: the agents don't run it, even when you ask them to.

In your terminal, the command prints where the study's inbox is:

    Study FieldA_WF created: ~/ars-agents/data/files/studies/FieldA_WF
    Put its raw data in ~/ars-agents/data/files/studies/FieldA_WF/inbox; the data manager is next.

Put the data in the study's inbox (see Preparing model inputs), then:

    > run study FieldA_WF
    > how is study FieldA_WF doing?

> *FieldA_WF: 5 of 10 tasks done. Data, fluid, geo, res and well are done; the deck builder is next.*

For terminal commands that manage a study, see Command reference › Studies.

The res task starts after geo, because the res model sits on its grid (the well model uses that grid too when geo is done); the deck waits for all four models. A modeler that lacks data raises a request to the data manager and waits; the board shows it, and you resolve it by adding the file and loading again.

## Preparing model inputs

Model inputs go to the **data manager** agent, which owns the study's data task. You put the files in the study's inbox and ask it to load them; it tells you what each modeler is still missing and where to put it. It never fills in a missing number.

|  | Data manager |
|----|----|
| Input | Whatever you drop in the study inbox: the PVT lab report workbook, the SCAL workbook, tops, LAS logs, geo.json, the well table, surveys, perforations, controls and production history (CSV or any Excel sheet), a Landmark EDM XML export (Compass, WellPlan: its named wellbores become wells with wellhead and KB, their definitive surveys the surveys, in metres), OpenWorks well picks and perforations exports (.dat, as Equinor gives Volve's: a perforation with no date is open from the well's first production), and files such as SEG-Y, surfaces, grids, documents and images (a file in a folder named after one of the study's wells, such as 15_9-F-5 for 15/9-F-5, or 15_9_F_15A_VSP for 15/9-F-15 A, is filed as that well's; a LAS file in a VSP or checkshot folder is borehole seismic, not a log, and checkshot .ASC files are filed as well data); a well name written with the NO prefix ('NO 15/9-F-12', 'NO_15/9-F-12') is the same well, 15/9-F-12, in every table, log and folder, and the data manager says which names it changed; a study that chooses its wells (`arsnt study wells`) keeps only their rows in the wells, surveys, perforations, controls and history, and the load says what it left out, file by file |
| Process | Recognises each file by its content (any file name), maps column-name variants (WELL, EASTING, TVDSS, MD_TOP …; a unit in the name, as in Oil (Sm3), is read, and FIELD units are converted to METRIC (Your first own study › Units)) (a tops Z that is negative throughout, as the Norwegian Offshore Directorate's FactPages publish it, is an elevation: read as TVDSS positive down, and said), checks tables against each other and the files (tops against logs, tops outside the grid's area, perforations against surveys, OWC against the water logs), and lists what each modeler still lacks; it never fills in a missing number |
| Output | The study's data, ready for the modelers: tables in the database, file-native data filed and catalogued, every row pointing at its source file. Which model uses what is below. |

| Data | Stored as | Used by |
|----|----|----|
| PVT lab report (template workbook) | PVT samples, composition and lab tests | Fluid model |
| Well tops | Tops table | Geo model |
| LAS logs (porosity needed, permeability and Vsh ideally) | Log files, catalogued per curve | Geo model |
| geo.json grid spec | Grid spec | Geo model |
| Contacts (in geo.json) | Contacts table | Res model (the geo model uses them only for its volume summary) |
| SCAL workbook, or scal in geo.json | SCAL table | Res model |
| Well table | Wells table | Well model |
| Deviation surveys | Surveys table | Well model, geo model |
| Perforations | Perforations table | Well model |
| Prediction controls | Controls table | Well model |
| Production and injection history | Production table | Well model; the history matcher's observations |
| SEG-Y, surfaces, grids, documents, images | Filed and catalogued | Other software; the modelers through the catalog |

**Step by step**

1.  **Get the templates.** The fluid lab data goes in one Excel workbook with fixed sheets, and SCAL can come in its own workbook. Ask "give me the lab report template" (or the SCAL template), with an example filled in if you like: the agent writes it and says where.

2.  **Put every file in the inbox,** under any file name. The agent gives you the study's inbox folder once you've started the study; on Windows, open it in Explorer under `\\wsl.localhost\Ubuntu-24.04\home\<user>\ars-agents`. The table above is the checklist.

3.  **Check** what the data manager recognises and what each modeler still lacks. Nothing is written yet.

4.  **Add what it asks for.** Only you have the missing numbers; put the file in the inbox and check again.

5.  **Load.** The data goes into the database. When all four modelers are ready, the data task completes and the modelers can start.

**On Windows.** Files on the Windows side (exported from Petrel, say, under `C:\Users\…`) can stay there: give the agent a file's Windows path, as Explorer's "Copy as path" gives it (`C:\Users\me\Exports\A1.las`), and it reads it from there. Reading across to Windows is slower than the workspace's own disk, so copy large files (SEG-Y, big LAS sets) into the study's inbox instead. A whole folder can also stay on the Windows side, linked into the inbox: Command reference › Installing, upgrading and workspaces › On Windows.

**Production history and the forecast.** If the field has produced, put its history in the inbox too: a table of well, date, and oil, water, gas and water injected (volumes per day or per month), with BHP; Volve's daily production workbook is read as it is. A well the well table gives no type or phase (an EDM export gives none) gets them from the workbook's WELL_TYPE, its last: OP is a PRODUCER of OIL, WI an INJECTOR of WATER; a well whose type changed over time is said, since the well model holds one type per well. A well with production or injection but no perforation is a warning that names its well's perforated wellbores (Volve's history names 15/9-F-11 where its perforations name F-11 B): the deck can't flow it. The well model replays it as history, and the controls dated after the last history month become the forecast. The history matcher uses the same table as its observations, and `data check` lists it as `history`.

Steps 3 to 5, in your AI tool:

`> load the data for study <study> and tell me what's missing`

> *All four modelers have what they need. Loaded for FieldA_WF: the PVT lab report, 12 tops and 4 LAS logs for wells A to D, the grid spec and contacts, and 2 wells (I1, P1) with surveys, perforations and controls. The lab report has no CCE, DL or viscosity data, so the fluid model can't be checked against them. One file wasn't recognised and is left in the inbox: mystery.bin.*

The data manager checks the inbox first, then loads it. It answers with what each modeler (fluid, geo, res, well) still needs. Once all four are ready, it completes the data task and the modelers can start.

From a terminal: `arsnt data check` and `arsnt data load` (Command reference › Data).

**Data provenance and confidence**

During preparation, distinguish measured data (laboratory PVT and production observations), interpreted data (formation tops and petrophysical logs), derived data (upscaled properties and aggregated rates), assumed data (defaults), analogue data (borrowed correlations) and calibrated data (history-matched parameters). For each consequential input, retain its source, units, reference conditions, transformations, uncertainty and approval rationale. Where these attributes are not captured automatically, record them in the study notes or supporting files. Missing measurements and assumed values should remain visible during review.

### From an existing deck

When the input is a working OPM or Eclipse deck rather than raw files, the information is extracted from the deck instead. There are two routes.

**Through the data manager, in a study.** Start a study and give the data manager the deck ("load the deck .../SPE9.DATA into study SPE9_RB"). It reverse-engineers the deck into the study's data, so each agent rebuilds its own part: the modelers build from that input as it is, the deck builder renders the deck, and the run agent proves the generated deck is the same simulation deck, first without a run, then by running both and comparing the results. A second study can take the same input ("take study SPE9_RB's input"). From a terminal: `arsnt data from-deck`, `arsnt study compare` and `arsnt deck compare` (Command reference › Data, Deck and import).

**Through the deck importer. A working deck can supply four models for review. This example uses SPE1CASE1.DATA. After approval, compare the rebuilt deck with its source and read the result at every available level.**

`> import decks/SPE1CASE1.DATA as SPE1_IMP`

> *Imported SPE1CASE1.DATA as SPE1_IMP: fluid, geo, res and well models are waiting for your review. 24 keywords are carried verbatim; schedule is model.*

After you approve the four models:

`> verify the SPE1_IMP round trip`

> *Check static, initial and dynamic results separately. If the restart files begin at different times, Core can run both decks briefly to compare report step 0 at day 0. If time zero is unavailable, read the reason before proceeding. If Core flags a previously accepted view made after the first step, regenerate it with arsnt deck init ID, inspect it with arsnt results open --deck ID --init and make a fresh review decision.*

**What happens**

1.  The importer parses the deck with OPM and writes a **coverage report**: every keyword is mapped, passed through unchanged, or unsupported. Unsupported keywords that would change results stop the import, and you're told which ones.

2.  It creates draft fluid, geo, res and well models (origin `imported`) and a deck spec, then submits them for review.

3.  You review and approve the four models as usual; the QC reports also show the coverage report.

4.  The deck builder rebuilds the deck from the approved models, both decks are run in OPM Flow, and the results are compared at three levels: static input, initial state, and summary vectors over time.

5.  You get a **round-trip report** showing which levels were compared and where a difference occurred. An unavailable level means there was insufficient evidence for that check.

Only match marks the import as round-trip verified. A confirmed difference gives differs. If no difference is found but a required level is unavailable, the result is incomplete. Imported models can then be used like any other, for new decks, sensitivities or edits as new versions.

**Tips**

- The original deck must run in OPM Flow first.

- Imported PVT tables are used as they are; there is no EOS behind them. To re-tune from lab data, build a new fluid model with the fluid modeler.

- Imported completions use grid cells, so the well model stays tied to the imported geo model.

**Check the system yourself in a source checkout at ~/arsnt.** `~/arsnt/testing/spe9-reverse-loop.md` walks through the SPE9 reverse loop by hand, with the output to expect at each step; `~/arsnt/testing/spe9_loop.sh` runs it in about 30 seconds and prints PASS or FAIL per step. The apt installation in /opt/arsnt does not include these files.

## Your first own study

The samples come ready; your own field doesn't. This section says what each model needs from you, in what form and units, what ARSNT does when something is missing, and how to read what it refuses, so you can gather it before you start. The steps are those of Preparing model inputs: put the files in the study's inbox, check, add what's asked for, load.

### What each model needs

| Model | Required | Optional, and without it | Form |
|----|----|----|----|
| Fluid | A PVT lab report: sample, reservoir temperature, saturation pressure; the composition to a plus fraction, with the plus fraction's MW and SG; the separator stages | CCE, DL and viscosity: without them the fluid model isn't checked or tuned against the lab. Salinity: fresh water, said. Table pressures: 10 % to 3 × Psat. Measured GOR, Bo and API: compared in the QC report | `arsnt fluid template lab.xlsx`; `--unit-system FIELD` for °F, psia, scf/stb, rb/stb and lb/ft3. A PDF report is typed into it |
| Geo | Tops (well, surface, x, y, TVDSS); LAS logs with porosity in some wells; geo.json: surfaces top to base, layers per zone, the areal grid | Permeability log: a poro-perm transform, said. Shale volume: no net-to-gross cut-off. Surveys: a log in MD is placed with its well's survey, else MD = TVD. Depth horizons for the surfaces (`horizons`) | Tops: CSV or any Excel sheet. LAS 2.0. geo.json: Building models › Geo model. Or a grid from other software (Bring your own geo model) |
| Res | Contacts in geo.json: datum depth and pressure, OWC (GOC with a gas cap) | SCAL: Corey defaults, each said. Rock: 4.5e-5 1/bar at the datum pressure. Regions: one of each. Aquifers: none | `arsnt res template scal.xlsx`, or `scal`, `rock`, `regions` and `aquifers` in geo.json |
| Well | Wells (well, x, y; type and phase for those completed); surveys (MD with x, y and TVDSS, or inclination and azimuth); perforations (well, date, top and bottom MD) | KB. Groups: one, FIELD. Controls: none after the history. Production history: none to replay, so the run starts on the controls | CSV or any Excel sheet, one table per sheet, with column names ARSNT recognises (WELL, EASTING, TVDSS, MD_TOP …); a Landmark EDM export gives wells and surveys, OpenWorks exports give tops and perforations |

A table is recognised by its columns, not its file name: a sheet with well, date and control is the controls. A well may come in more than one wells table (EDM's wellheads, and a table you add with the types): its rows are combined, and where both give a value the later table's is kept.

### The study's period

A study runs from its start date (the deck starts there, from equilibrium) to its end date. The well model takes what lies between: empty history rows before the start (a workbook's days before first oil) and everything from the end on are left out, and said. History with volumes before the start is refused at the data check: move the start with `arsnt study period <study> --start <date>`, which also changes the end (`--end`). A study of the field's first years is a study with an end date before the last history.

### Units

The input conversion uses recognized units in column labels first, then study defaults. In FIELD, unlabeled gas volumes are Mscf (not scf), liquid volumes stb, depths ft and pressures psia. Gauge pressure conversions add standard atmospheric pressure, 1.01325 bar. Incompatible units block loading; use explicit source reference conditions when standard gas or oil volumes differ. See [<u>units.py</u>](https://github.com/agugun/arsnt/blob/v1.2.0/arsnt/data/units.py).

The models ARSNT builds from your data are METRIC (m, sm3, bar, °C). Your data may be in FIELD units: it is converted when it's loaded, and each conversion is said.

- **A column says its unit in its name:** `TVDSS (ft)`, `Oil [stb]`, `bhp_psia`, `Gas (Mscf)`. Converted: m, ft; sm3, m3, stb, bbl, Mstb, MMstb; scf, Mscf, MMscf; bar, barg, psi, psia, psig, kPa, MPa; each per day too. Gauge pressures become absolute.

- **A column with no unit is in the study's unit system** (`arsnt study init --unit-system FIELD`): FIELD means lengths in ft, oil and water in stb, gas in Mscf, pressures in psia. A target rate is in stb/d or Mscf/d by its control (GRAT, and RATE of a gas injector, are gas).

- **LAS files** say their own units: depths in ft become m, porosity in % or PU becomes a fraction.

- **geo.json** is in the study's unit system, or in its own with `"units": "FIELD"`: lengths in ft, pressures in psia, compressibility in 1/psi, aquifer volumes in stb.

- **The lab and SCAL workbooks** say theirs in Info (`unit_system`): FIELD lab data in °F, psia, scf/stb, rb/stb and lb/ft3; FIELD Pc in psi.

- **Refused:** a unit ARSNT doesn't convert (`Oil (kbbl)`), a unit of the wrong kind (`Gas (stb)`), and a rate column whose unit doesn't fit some of its rows (`Rate (stb/d)` with GRAT rows). The data manager says which column and what to give instead.

The deck uses the geo model’s unit system. Models read from a deck keep its units. For example, SPE1 uses FIELD. The builder converts a fluid model between FIELD and METRIC when needed. The reservoir and well models must use the geo model’s units.

### From other software

- **Petrel.** The grid: export GRDECL or RESQML and import it (Bring your own geo model). Well tops: a table with well, surface, X, Y and Z (or TVDSS); a Z negative throughout is read as an elevation, TVDSS = −Z. Well paths: MD, X, Y and Z (or TVDSS) per well, or inclination and azimuth; Petrel's TVD column (from the KB) is then not used, and said. Logs: LAS 2.0 per well, with the depth unit in the curve header.

- **OFM, or a production spreadsheet.** One table: well, date, and oil, water, gas, water injected and gas injected (volumes per month or per day), with BHP if you have it, and producing days or hours if the wells were shut in part of the month. Units in the column names, or the study's.

- **Landmark.** EDM (Compass, WellPlan) gives wells and surveys; OpenWorks well picks and perforations are read as exported. Surveys and picks from two databases may disagree in depth: the data check measures each wellbore's survey against its own picks at their MD and says those more than 5 m apart (Volve's EDM sits about 30 m above its OpenWorks picks). `"tie_surveys_to_tops": true` in geo.json shifts each survey onto its picks, and says by how much. An export that holds other platforms' wells (Volve's perforations hold the A, B and C platforms') loads as exported once the study chooses its wells: `arsnt study wells <study> --only "15/9-F-*"`.

- **Lab reports.** Typed into the lab template, sheet by sheet, as the report gives them. A report with no composition (only Psat, GOR and Bo, as a development plan gives them) can't make a fluid model: the EOS needs a composition. An analogue's composition works with your Psat, GOR and Bo in the Info sheet: with no DL table, the measured separator GOR and Bo at Pb are tuning targets, and the analogue's light ends (N2 to C6) are recombined with its oil until the GOR matches. Volve's GOR of 159 sm3/sm3 came out at 81 on the template's demo oil as it is, and within tolerance recombined (light ends about twice), with Bo 1.53 against 1.5. The assumptions say by how much the composition was recombined: it is no longer the analogue's. Get the composition from the lab report, or take the fluid from a deck (From an existing deck).

### Rebuilding a model

To rebuild a model after you changed its data, load the data again, then ask for the model again ("rebuild the geo model of MyField"): its task is reopened and built anew. The tasks built on it wait for it again: res, the deck, and the well model, which is placed in geo's grid. From a terminal: `arsnt study task MyField geo reopen` (Command reference › Studies).

### Reading the refusals

The data manager answers a check with what each modeler still needs; the deck builder refuses what doesn't fit together. The common ones on real data:

| It says | What to do |
|----|----|
| `no PVT lab report workbook in the template format` | Fill `arsnt fluid template`; a PDF can't be read. |
| `<well>: no porosity curve (PHIE, PHIF, PHIT or PORO)` | Give that well's interpretation LAS, or say which curve is porosity: `"curves": {"phi": "MYPHI"}` in geo.json. |
| `surfaces with no tops picks: …` | geo.json's surfaces are named as in the tops: copy the names exactly. |
| `wells not in the wells table: …` | Every well the other tables name is in a wells table. Wells of another field or platform: choose the study's wells, `arsnt study wells <study> --only <wells>` (or `--leave-out`), and load again; the load says, file by file, the rows it left out. |
| `<well> is completed but its type is not given` | Add a table with well, type and phase (PRODUCER OIL, INJECTOR WATER); it's combined with the wells you have. |
| `history before the study's start` | `arsnt study period <study> --start <the first month>`. |
| `<well> perforation … is outside its survey` | The perforation is deeper than the survey, or the two are in different depth references. |
| `whose survey is more than 5 m from its own picks` (a warning) | `"tie_surveys_to_tops": true` in geo.json, or surveys that agree with the picks. |
| `perforation … m MD (… m TVDSS on its survey) is outside the grid` | Give the grid a shallower top or a deeper base surface; or tie the surveys to the picks. |
| `<col> is in <unit>, a unit ARSNT doesn't convert` | Give the column in a unit listed under Units. |
| `<model> can't start: it is already done` | `arsnt study task <study> <model> reopen`, then build it again. |
| `well model was built for a different geo version` | Rebuild the well model: reopening geo reopens it. |

Each is in Troubleshooting with its cause.

### Before you start: a checklist

- [ ] The lab report typed into the template, with its unit system.

- [ ] Tops for every surface of the grid in the wells you'll model, named as you'll name them in geo.json.

- [ ] Porosity logs for some wells, with their depth units; surveys for the wells whose logs are in MD.

- [ ] geo.json: surfaces top to base (the grid must hold every perforation), layers, the areal grid, contacts with datum depth and pressure.

- [ ] Wells, surveys and perforations; controls for after the history; production history if the field has produced.

- [ ] The study's start before its first history, and its end where you want the run to stop.

- [ ] Units: in the column names, or the study's unit system for those that say none.

- [ ] Surveys and picks in the same depth reference (the data check says).

- [ ] The same well names everywhere (the NO prefix is dropped for you).

## Building models

Ask a modeler in plain language, attach the files, and answer its questions; it works through ingest, build, validate and QC on its own.

**What happens**

1.  **Ingest:** the agent reads the files and lists any gaps, e.g. "No viscosity above Pb; extrapolate or provide data?" Answer it, or let it use the stated default.

2.  **Build:** it builds the model. The fluid modeler characterises and tunes the EOS on its own and stops only if a match misses tolerance.

3.  **Validate:** it runs its checks and fixes what it can. Anything it cannot fix comes back to you.

4.  **Submit:** it writes the draft, generates the QC report, and moves the version to `qc_ready`. You get a message that it is waiting for review.

Res is built after geo, and the deck after all four. An accepted review proposal is built the same way, as a new version (geo and res; see Reviewing a model). Each model has its own section below. From a terminal: `arsnt study build` builds one model from the study's data (Command reference › Studies).

**Versions.** Every build creates a new version (v1, v2, …). To change an approved model, ask for a new version, or agree a proposal with the modeler in the review workbench (geo and res); approved versions never change.

**QC notebooks.** Every fluid, geo, res and well version gets a QC report that is a Jupyter notebook; the HTML you review is its export, and the findings (pass, warn, fail) are listed at the top and in the spoken summary. The res notebook checks what Flow sees on the grid: the SCAL end points and how SWOF and SGOF agree, region values against their tables, pore volume per region, the datum and contacts against the cells, and the aquifers' connections and size. To dig into a finding, ask the modeler to investigate it ("investigate the model porosity against the logs per layer"): it writes and runs an investigation notebook next to the report. A change to the model is always a new build.

Review the summary and the checks that apply to your model. Open the HTML report in a browser. If the model has a notebook, open the `.ipynb` file to inspect its calculations. The examples below use synthetic inputs. They do not establish the quality of a field model.

### Geo model

The geo modeler builds the static model: surfaces from the well tops, a layer-cake corner-point grid with layers per zone, and porosity, permeability and NTG from the LAS logs.

|  | Geo model |
|----|----|
| Input | Well tops (CSV or Excel), LAS logs, and geo.json: surfaces in order, layers per zone, the areal grid, optional curve and cut-off choices |
| Process | Krigs each surface through the tops (ordinary kriging with GSTools; inverse distance below 3 wells), keeps surfaces from crossing, splits each zone into its layers on vertical pillars, upscales the logs (read with lasio) to the well cells, and krigs PORO, PERM and NTG between the wells |
| In the deck | GRID section: COORD, ZCORN and ACTNUM, PORO, PERMX, PERMY, PERMZ and NTG; FAULTS and MULTFLT for a geo model read from an existing deck or imported from other software |

**Input files.** Formation tops (CSV or Excel: well, surface, x, y, TVD), LAS logs (TVD, or MD with deviation surveys), and a `geo.json` with the grid spec: surfaces in order, layers per zone, the areal grid (x0, y0, dx, dy, nx, ny), and optional curve and cut-off choices. Porosity is read from PHIE, PHIF (Equinor's effective porosity), PHIT, PORO, PHI or NPHI_CORR, permeability from PERM, KLOGH, KH or PERMX, and shale volume from VSH, VCL or VSHALE. Each is looked for over all of a well's LAS files, so a well whose raw logs and interpretation are separate files has them; a well with none is named, with its files. Tops more than 3 cells outside the areal grid (areal.tops_margin_cells) don't shape its surfaces: the build leaves them out and names their wells in its assumptions. A surface can come from a depth horizon instead of the tops: geo.json "horizons" names, per surface, an OpenWorks horizon export the data manager filed (by its file name or the horizon's name), such as {"Hugin Fm. VOLVE Top": "Hugin_Fm_Top+ST10010ZC11_Near_190314_adj2_2760_EasyDC+STAT+DEPTH.dat"}; the build says how far the horizon is from that surface's tops. A horizon in time is refused: it needs depth conversion first. Horizons, fault sticks and fault polygons are filed with their domain and CRS; the grid doesn't use faults yet. One export can hold several horizons (Volve's Seabed file holds the Seabed in depth, then the Hod horizon in time): the data manager lists each when it files the file; its file name takes the first horizon, and the horizon's own name, or {"file": "Seabed+VelBuild_04_08+PUB+DEPTH.dat", "horizon": "Seabed+VelBuild+04+08+depth_2011"}, takes any of them. Without an OWC (no contacts in geo.json, or one set per EQLNUM), the build reports the pore volume and says there is no hydrocarbon pore volume.

**Describing the model.** In one or two sentences, say what you know and what you want, for example: "Corner-point grid from the tops, 4 layers per zone, 100 m cells."

**From your description** the geo modeler writes `geo.json`, investigates its QC findings and discusses the model with you in the review workbench. Ask it for the model:

`> build the geo model for FieldA_WF`

> *Geo model FieldA_WF_Geo version 2 is waiting for your review: grid 10 by 10 by 5, hydrocarbon pore volume 32.0 million reservoir cubic metres. Its static view opens in ResInsight with arsnt results open --geo 4.*

**Reviewing the model**

Two steps: read the QC report, then go through the version with the geo modeler and decide in the review workbench.

**1. Read the QC report**

Every build writes its QC report; you open it, read the findings, and ask for an investigation if one needs a closer look.

`> show me the QC report of geo FieldA_WF_Geo version 2`

> *The report is at ~/ars-agents/data/files/qc/geo_FieldA_WF_Geo_v2/geo_qc.html. All checks pass: the surfaces honour the tops (largest misfit −0.77 m at B, BaseRes), the model porosity, permeability and NTG match the upscaled logs at the wells, every layer has log data, and leaving one well out predicts its porosity with an RMSE of 0.027.*

`> investigate the model porosity against the logs per layer`

> *Investigation notebook created next to the report: 01_model_porosity_against_the_logs_per_laye.ipynb. The modeler adds the analysis and runs it.*

Ask for the reports of the versions the study uses ("open the QC reports of FieldA_WF"): they open in your browser. A report is frozen once its version waits for review. From a terminal: `arsnt study view`, `arsnt geo qc` and `arsnt geo investigate` (Command reference › Studies, Geo).

The captures below show what the report holds:

**Geo: surfaces and well tops.** Gridded surfaces against the tops at each well, and zones pinched where surfaces were stopped from crossing.

![Geo QC report: surfaces and well tops](images/user-guide-007-bdbdf2011143.png)

*Figure U-3. Geo QC report: surfaces and well tops*

**Geo: cell properties.** PORO, PERMX and NTG maps of the top, middle and bottom layers, wells marked; checks for clipped values and the model porosity against the logs.

![Geo QC report: PORO, PERMX and NTG layer maps](images/user-guide-008-d6a4d2c2844f.png)

*Figure U-4. Geo QC report: PORO, PERMX and NTG layer maps*

**2. Discuss and decide in the workbench**

The review workbench (see Reviewing a model) opens the version in your browser: look through it yourself, pin comments on it and go back and forth with the geo modeler. You start it in a terminal, with the command the geo modeler gives you (`arsnt geo review 4` for geo version 4); Approving a model says how to open one.

- **Views (tabs):** Surfaces, Layer map, Section (through a well or a cell), Well, At wells, Distributions, Poro-perm, QC findings, Diff.

- **A click pins a comment on:** a cell (i, j, k, 1-based as in the deck), a well, a layer or zone, a surface top, a QC finding.

- **Proposals and What-if:** layers per zone, Vsh cut-off, kv/kh, poro-perm, minimum thickness, curves, areal grid. A preview draws the difference map; a proposal you accept, the geo modeler builds as a new version.

A version built from an existing deck has no logs or tops: the workbench shows it on cell indices (layer maps, sections by layer, distributions).

`> review session on geo version 1`

> *Waiting for your comments on geo GEO_REVIEW_TEST version 1. Start the workbench in your terminal (arsnt geo review 1) and comment there: I answer each comment in its thread, preview any change before I propose it, and build only what you accept.*

Then comment in the workbench. The modeler's replies, proposals and builds arrive in the threads while you watch.

The captures below come from the review test scenario (`testing/geo_review_loop.sh`).

**Geo: comments and a proposal.** The PORO layer map with the wells. On the right, comment \#2 and its thread: the proposal (kv/kh 0.1 to 0.05) with its preview, accepted, built as v3 and answered.

![Geo review workbench: the step strip, the PORO layer map, and a comment thread with an accepted proposal](images/user-guide-009-aaba1ada16ee.png)

*Figure U-5. Geo review workbench: the step strip, the PORO layer map, and a comment thread with an accepted proposal*

**Geo: What-if.** The settings on the What-if tab and the preview of kv/kh 0.05 on v2: the PERMZ difference map, the numbers that change, the QC findings, and "Ask the geo agent to build this" below.

![Geo review workbench: What-if preview, PERMZ difference from v2](images/user-guide-010-23590ff26bd9.png)

*Figure U-6. Geo review workbench: What-if preview, PERMZ difference from v2*

**Importing a grid made in other software**

When the geologists already have a model (Petrel, RMS, ResInsight, resqpy), import it instead of building one. The import makes a geo model version from the grid as it is: the geometry, active cells, faults and properties, and its region arrays.

| Format | Files |
|----|----|
| GRDECL | The grid export (SPECGRID, COORD, ZCORN, ACTNUM; FAULTS and MULTFLT if any) and the property files (PORO, PERMX, PERMY, PERMZ, NTG, EQLNUM, SATNUM, FIPNUM, ...), as Petrel or RMS export them |
| EGRID and INIT | A grid written by a simulator or ResInsight, with its INIT for the properties |
| RESQML 2.0.1 | The `.epc` and its `.h5`; needs the optional extra: `pip install 'arsnt[resqml]'` (resqpy) |

Ask the geo modeler: "import the grid in FIELD_GRID.GRDECL and FIELD_PROPS.GRDECL as FieldA_Geo". From a terminal: `arsnt geo import`, with its options (Command reference › Geo).

- **Units.** Taken from the file (GRIDUNIT, MAPUNITS, the RESQML CRS) and converted to METRIC in a study, the units of its models (`--as METRIC` or `FIELD` outside a study). A file that doesn't say its units is refused until you give `--units METRES` or `FEET`.

- **Refused:** PORO or PERMX missing, negative depths, layers that go up, and editing keywords (EQUALS, COPY, MULTIPLY...): export the edited arrays instead. Keywords the grid doesn't use (a facies array, for one) are left out and named.

- **Filled in:** PERMY = PERMX and PERMZ = kv/kh × PERMX (`--kv-kh`, 0.1 by default) when the files don't have them, listed in the version's assumptions. `--minpv` and `--pinch` set MINPV and PINCH in the deck. Cells with no PORO or PERMX (NaN, or -9999 as Petrel and RMS write an undefined value) are made inactive, and the assumptions say how many.

- **The QC report** (`geo_import`): the grid (size, active cells, orientation, cell thicknesses, layers with no active cells), the property ranges, the faults and their multipliers, the wells' paths against the grid (`--surveys`, or the study's surveys: a well that misses the grid is named), the pore volume per layer, and the files with their sha256.

- **Then** the version is reviewed and approved like a built one, its static view opens in ResInsight (on a grid too big for the computer's memory, OPM Flow needing about 3 kB a cell, the view is skipped and the result says so), and the res, well and deck steps use it as they use a built grid: completions by MD are placed in its corner-point cells, and its region arrays can be the res model's (`{"from": "grid"}`, see Res model).

**In a study**, put the grid's files in the study's inbox with the rest of the data, and say so: "use the grid from Petrel for the geo model". The data manager files them, and the geo modeler imports the grid converted to METRIC, tells you what the QC found, and offers the grid's region arrays to the res model. From a terminal: `arsnt study build geo FieldA --import` (Command reference › Studies).

**Engineering review: geological representation**

Check grid geometry, active-cell volumes, depth ordering, property bounds, directional permeability and the representativeness of upscaled logs. Interpolated properties are estimates, not observations away from wells. Review variogram assumptions, anisotropy and sensitivity to sparse sampling. Native layered-grid construction is not a substitute for a fully faulted geological model; import an appropriate external grid when structural complexity requires it.

### Fluid model

The fluid modeler builds the black-oil PVT tables from the lab report: it characterises and tunes a NeqSim EOS, then writes PVTO, PVDG, PVTW and DENSITY.

|  | Fluid model |
|----|----|
| Input | The PVT lab report workbook: composition, saturation pressure, separator test, and CCE, DL and viscosity when measured |
| Process | Characterises the fluid and tunes a NeqSim EOS to the lab data, then simulates the black-oil properties over the requested pressure range |
| In the deck | PROPS section: PVTO (live oil), PVDG (dry gas), PVTW (water) and DENSITY; the phases in RUNSPEC |

**Input files.** The lab data goes in one Excel workbook per sample, with fixed sheets. Ask for one ("write me a lab workbook template with an example"); from a terminal, `arsnt fluid template lab.xlsx --example` writes it:

| Sheet | Contents | Required |
|----|----|----|
| `Info` | Sample name, reservoir temperature, unit system, salinity (blank if the report doesn't give it: the water is then fresh water, listed in the model's assumptions), and whether pressures are absolute or gauge (pressure_reference; gauge adds 1.01325 bar to every pressure in the workbook) | Yes |
| `Composition` | Component and mol %, as the lab report lists them: N2, CO2, H2S, C1–C6, then single carbon numbers (C7, C8, C9 …) with their MW and SG, and last the plus fraction (C7+ … C30+) with the lab's MW and SG. A single carbon number with no MW or SG in the report takes the generalized value (Katz–Firoozabadi), which is listed as an assumption; the plus fraction never does | Yes |
| `Saturation` | Measured saturation pressure | Yes |
| `Separator` | Stage pressures and temperatures, GOR, Bo at bubble point, API | Yes |
| `CCE` | Pressure, relative volume, Y-function | Recommended |
| `DL` | Pressure, Rs, Bo, oil density, Bg, gas gravity | Recommended |
| `Viscosity` | Pressure, oil viscosity | Recommended |

The agent tells you which recommended sheets are missing and what it will assume instead. Missing measurements reduce the evidence available for validation; a passing QC report does not establish predictive accuracy outside the measured pressure range.

**No DL table.** A development plan often gives only Psat, the separator GOR and Bo at the bubble point, and the composition comes from an analogue. Put the GOR and Bo in the Info sheet (`measured_gor_sm3_sm3`, `measured_bo_fb`): with no DL, they are tuning targets beside Psat. If the GOR misses, the light ends (N2 to C6) are recombined with the same oil, as a lab recombines a sample at a GOR, and Psat is tuned again; if the GOR or Bo still misses, the equation of state is regressed to all three. The assumptions say how much gas was recombined, and the QC report lists GOR and Bo as tuning targets. A GOR out of reach is said, and the build stops for your decision. `--no-recombination` keeps the composition as given. The QC report warns when Psat needs a methane / heavy-fraction interaction coefficient beyond ±0.10: the composition likely doesn't fit the fluid.

**Describing the model.** In one or two sentences, say what you know and what you want, for example: "Black oil, METRIC, sample WELL-A1 DST-2, pressure range 50–400 bar, one PVT region."

**From your description** the fluid modeler chooses the options, investigates its QC findings and answers your comments in its next version. From a terminal: Command reference › Fluid. Ask it for the model:

`> build the fluid model for FieldA_WF`

> *Fluid FieldA_WF_Oil version 2 is waiting for your review. Bubble point 132 bar, Rs 83, Bo 1.294; all checks within tolerance.*

**Choosing options.** EOS type, volume shift, C7+ split method, pseudo-component count and viscosity model can be set per fluid model in your request; otherwise the config defaults apply.

**Reviewing the model**

Two steps: read the QC report, then comment and decide in the review workbench.

**1. Read the QC report**

`> show me the QC report of fluid FieldA_WF_Oil version 2`

> *Illustrative FieldA_WF output. The report is at ~/ars-agents/data/files/qc/fluid_FieldA_WF_Oil_v2/fluid_qc.html. Overall pass: 14 checks pass, none warn or fail; 5 don't apply because the lab report has no CCE, DL or viscosity data.*

**Fluid: summary.** Check the reported tolerances and identify which laboratory data were available. A missing experiment cannot establish agreement with measurements.

![User Guide illustration 11](images/user-guide-011-a58808593ecd.png)

*Figure U-7. ExampleOil v1. Fluid QC checks for the synthetic template oil.*

**Fluid: lab experiments.** Check the phase envelope and experiment plots. Distinguish model curves from measured data. The template oil illustrates the report layout.

![User Guide illustration 12](images/user-guide-012-90a0b64700d1.png)

*Figure U-8. ExampleOil v1. Phase envelope for the synthetic template oil.*

**2. Comment and decide in the workbench**

The review workbench (see Reviewing a model) shows the version in your browser: its QC report, your comments on its findings, and the Decision box. You start it in a terminal, with the command the fluid modeler gives you (`arsnt review open fluid 4` for fluid version 4). The fluid modeler answers your comments in its next version: a fluid model has no threads, views or previews. You can also approve or reject it at the terminal alone (Approving a model).

**Engineering review: fluid properties**

Review saturation pressure, density, formation volume factors, solution gas ratio and viscosity against available laboratory measurements at consistent temperature and reference conditions. Check positivity, continuity and physically plausible trends in the generated tables. Identify extrapolation beyond measured pressure ranges and distinguish measured, analogue and assumed inputs. A fit to the available measurements does not independently validate the extrapolated fluid behavior.

### Res model

The res modeler builds on the geo grid: relative permeability and capillary pressure per SATNUM, rock compressibility, contacts and initial pressure, regions and aquifers. It starts once the geo model is approved.

|  | Res model |
|----|----|
| Input | The approved geo grid; contacts (datum depth and pressure, OWC, GOC); SCAL as Corey parameters or the SCAL workbook; rock compressibility; regions; aquifers |
| Process | Builds the relative permeability and capillary pressure tables per rock type, assigns the region arrays to the cells and sets up the initial equilibrium and the aquifer connections |
| In the deck | PROPS: SWOF, SGOF and ROCK. REGIONS: SATNUM, EQLNUM and FIPNUM. SOLUTION: EQUIL with RSVD or PBVD, and the aquifers (AQUFETP or AQUCT with AQUANCON) |

**Input files.** In the same `geo.json`: `contacts` (datum depth and pressure, OWC, GOC; one set, or a list with one set per equilibration region, each with its eqlnum, numbered 1..n), and optionally `scal` (Corey parameters per rock type, with their source), `rock` (compressibility, reference pressure) and `regions` (SATNUM, EQLNUM, FIPNUM by zone or layer range, or {"from": "grid"} for an array an imported grid holds). Outside a study the res modeler takes a `res.json` with the same keys.

**SCAL workbook** (instead of `scal` in geo.json): ask for one ("write me a SCAL workbook template with an example"): the example fills in one Corey and one measured rock type; from a terminal, `arsnt res template scal.xlsx --example`. Fill in **Info** (unit system: METRIC with Pc in bar, or FIELD with Pc in psi), **RockTypes** (one row per SATNUM: name, method `corey` or `tables`, the source, and the Corey parameters; blanks take the defaults), and **SWOF** / **SGOF** (measured points for `tables` rock types; a blank Pcow or Pcog is taken as 0, no capillary transition, and the warning and the model's assumptions say so; an explicit 0 is taken as given). The data manager recognises it by its RockTypes sheet, and the res modeler uses it ahead of geo.json. It stops on errors that would break the tables (no unit system, SATNUMs not 1..n, saturation not increasing, kr outside 0–1, Swc + Sorw ≥ 1, a `tables` rock type without rows, a first krw or krg that isn't 0, an SGOF not starting at Sg 0, kr going the wrong way, and an oil kr that doesn't reach 0 at the last row: a test stopped before residual oil, where it asks for the end point, kro 0 at Sg = 1 − Swc − Sorg or Sw = 1 − Sorw, or a Corey rock type) and warns on the rest.

**The examples are for trying ARSNT, not for a study.** A workbook made with `--example` (lab or SCAL) is marked as an example, and a study's data load refuses it, even renamed or copied: "the template's example: demo values, not measured". Fill in an empty template (no `--example`) with your own data. The agents won't put made-up or example data in a study either, even when asked; they tell you what's missing instead.

**Aquifers** (optional, `aquifers` in geo.json or res.json): Fetkovich (`ct`, `water_volume`, `productivity_index`) or Carter-Tracy (`ct`, `permeability`, `porosity`, `inner_radius`, `thickness`, `angle`), each with `connections` to grid faces, e.g. `{"face": "I-", "layers": "2-3"}` or `{"face": "J+", "zone": "Lower"}`. A face alone connects that whole edge of the grid. Units follow the deck (METRIC: sm3, sm3/day/bar, 1/bar, mD, m). Say where the numbers come from (`source`: material balance, analogue, history match). The res QC page lists them, and the run reports influx per aquifer (AAQR, AAQT, AAQP).

**Describing the model.** In one or two sentences, say what you know and what you want, for example: "Corey SCAL from the analogue core report, two rock types by zone, OWC 2150 m, datum 2100 m at 230 bar."

**From your description and data** the res modeler writes the spec (contacts, SCAL, rock and regions), previews a contact, SCAL or rock change and proposes it for you to accept. From a terminal: Command reference › Res. Ask it for the model:

`> build the res model for FieldA_WF`

> *Res model FieldA_WF_Res version 2 is waiting for your review: 1 saturation region, 1 equilibration region, datum 2000 m at 200 bar on geo FieldA_WF_Geo v1. The QC report flags 0 fail and 1 warn finding.*

**Reviewing the model**

Two steps: read the QC report, then go through the version with the res modeler and decide in the review workbench.

**1. Read the QC report**

`> show me the QC report of res FieldA_WF_Res version 2`

> *Illustrative FieldA_WF output. The report is at ~/ars-agents/data/files/qc/res_FieldA_WF_Res_v2/res_qc.html. Overall warn: 9 checks pass and 1 warns. The datum (2000 m) lies above the region's cells, which start at 2004 m. There are no aquifers in this model.*

**Res: SCAL.** Inspect the endpoint checks for each saturation region. Review any warnings before interpreting the relative permeability and capillary pressure curves.

![User Guide illustration 13](images/user-guide-013-fc63541c6431.png)

*Figure U-9. GEO_REVIEW_RES v1. Synthetic two-region model with one QC warning.*

**2. Discuss and decide in the workbench**

The review workbench (see Reviewing a model) opens the version in your browser: look through the curves, regions and contacts yourself, and try a contact or SCAL change before asking for it. You start it in a terminal, with the command the res modeler gives you (`arsnt res review 4` for res version 4).

- **Views (tabs):** Rel perm, Cap pressure, Regions, Contacts, Contact section, Aquifers, QC findings, Diff.

- **A click pins a comment on:** a SATNUM curve at a saturation, an EQLNUM contact (OWC, GOC, datum), a cell, an aquifer, a QC finding.

- **Proposals and What-if:** contacts per EQLNUM, Corey SCAL per SATNUM, rock compressibility, regions, aquifers. A preview runs no simulation and shows the curves and contacts over the version's; a proposal you accept, the res modeler builds as a new version.

`> review session on res version 1`

> *Waiting for your comments on res GEO_REVIEW_RES version 1. Start the workbench in your terminal (arsnt res review 1). A contact, SCAL or rock change gets a preview first (under a second, no Flow run), then a proposal for you to accept.*

**Res: What-if on a contact.** Preview \#3 moves the OWC from 2100 to 2060 m: cell depths per EQLNUM with the datum and contacts (v1's in grey), and the pore volume that moves from oil to water. On the right, the SCAL proposal \#4, accepted and built as v3.

![Res review workbench: What-if preview of an OWC change, and a SCAL proposal thread](images/user-guide-014-1687bbe9eb26.png)

*Figure U-10. Res review workbench: What-if preview of an OWC change, and a SCAL proposal thread*

**Engineering review: rock-fluid behavior**

Check saturation endpoints, relative permeability bounds and trends, capillary pressure sign conventions, region assignments, compressibility and aquifer parameters. Review initial pressure and saturation against contacts and capillary transition zones rather than assuming a sharp saturation boundary. Confirm that the chosen correlations and rock types are appropriate for the available SCAL evidence.

### Well model

The well modeler builds the wells: trajectories from the surveys, perforations, production and injection history, and the prediction controls.

|  | Well model |
|----|----|
| Input | The well table (name, type, phase, position), deviation surveys, perforations, production and injection history, and prediction controls |
| Process | Builds each trajectory from its survey, finds the grid cells each perforation crosses, turns the history into monthly rates and the controls into prediction events |
| In the deck | SCHEDULE section: WELSPECS and COMPDAT; WCONHIST and WCONINJH for the history; WCONPROD and WCONINJE for the prediction; DATES for each report step |

**Input files.** Well table (name, x, y; type, phase and group for the wells that are completed: PRODUCER or INJECTOR, and OIL, WATER, GAS or LIQ. A wellhead list is enough for wells that only have logs: they stay out of the deck). A well name longer than 8 characters, the deck's limit (15/9-F-12), gets a deck name without its block prefix and spaces (F-12, F-15D; cut and numbered if still too long or taken): the build lists them, the study keeps its own names, and the history match reads the study's history under the deck names, deviation surveys (x, y and TVDSS; or MD, inclination and azimuth, which start at the wellhead and need the well's KB, the rig floor above sea level, in the well table to give TVDSS), perforation records, production and injection history (one row per well per date, daily or monthly; the Volve daily production workbook works as it is). An injector that took both water and gas (WAG) keeps both: each phase is its own injection event in the deck, and prediction controls.

**Describing the model.** In one or two sentences, say what you know and what you want, for example: "History 2015–2025 for 6 producers and 2 water injectors; producers on BHP limit 120 bar in prediction."

**From your description** the well modeler builds the model, answers from the well data in review, and sends a change to the wells to the data manager as a data request. From a terminal: Command reference › Well. Ask it for the model:

`> build the well model for FieldA_WF`

> *Well model FieldA_WF_Wells version 2 is waiting for your review: 2 wells, 2 perforation records, no monthly history rows. The QC report flags 0 fail and 1 warn finding.*

**Reviewing the model**

Two steps: read the QC report, then go through the version with the well modeler and decide in the review workbench.

**1. Read the QC report**

`> show me the QC report of well FieldA_WF_Wells version 2`

> *The report is at ~/ars-agents/data/files/qc/well_FieldA_WF_Wells_v2/well_qc.html. Overall warn: 10 checks pass and 1 warns. 2 % of P1's perforations fall outside the grid's layers. The well heads agree with the surveys, both wells are inside the grid, and every flowing well has an open perforation.*

**Well: wells and trajectories.** Heads against surveys, wells inside the grid, dogleg and station spacing, and a plan view over the top layer's porosity.

![Well QC report: summary, wells and trajectories](images/user-guide-015-f171c7cbdd66.png)

*Figure U-11. Well QC report: summary, wells and trajectories*

**Well: history.** The volume the deck will apply against the measured volume per well and phase, missing months, spikes and missing BHP (a warning here: the injector has no BHP).

![Well QC report: history the deck applies vs measured](images/user-guide-016-d72230b24765.png)

*Figure U-12. Well QC report: history the deck applies vs measured*

**2. Discuss and decide in the workbench**

The review workbench (see Reviewing a model) opens the version in your browser: look through the paths, perforated cells and history yourself and pin comments on them. You start it in a terminal, with the command the well modeler gives you (`arsnt well review 4` for well version 4).

- **Views (tabs):** Plan, Well path, Perforated cells, History, Cumulative, Schedule, QC findings, Diff.

- **A click pins a comment on:** a well, a depth along it, a perforation (with its cells), a month of history, a QC finding.

- **No proposals or What-if:** a well change is an edit to its data, so the modeler raises a data request with the data manager instead.

A version built from an existing deck has no surveys: the workbench shows the schedule and history.

`> review session on well version 1`

> *Waiting for your comments on well GEO_REVIEW_WELLS version 1. Start the workbench in your terminal (arsnt well review 1). I answer from the well data and the cells it opens; a change to the wells goes to the data manager as a data request.*

**Well: perforated cells.** Each well's open layers, sized by perforated length and coloured by PERMX. On the right, comment \#5 on P1's perforation and the modeler's answer from its cells.

![Well review workbench: perforated cells, and a thread on P1's perforation](images/user-guide-017-f1633508d4e2.png)

*Figure U-13. Well review workbench: perforated cells, and a thread on P1's perforation*

**Engineering review: wells and controls**

Verify trajectory reference depths, completion-to-cell mapping, well status and production or injection units. Compare scheduled volumes with observed volumes over the same reporting periods. Where relevant, independently review well index, skin, completion changes and group constraints. A historical rate imposed as a simulator control is not an independent prediction of that rate.

### Reviewing a model

![User Guide illustration 18](images/user-guide-018-70d6446ae293.png)

*Figure U-14. Model review and approval loop.*

You review any version, fluid included, in the review workbench, a local web page, or at a terminal alone (Approving a model). Approval is final for that version; rejection sends the modeler back with your comment. What each workbench shows is in its model's section above.

**The review workbench**

The workbench is a page on your own machine where you look at a version, pin comments on the exact place they are about, talk them through with the modeler, and approve or reject. You start it in a terminal, with the command the modeler gives you (Approving a model says how to open one); one command opens it for any model:

    arsnt review open geo 4      # or fluid, res, well
    arsnt geo review 4           # the same, one command per model

It serves the version on 127.0.0.1 only and opens your browser at a link that carries a session token; `--no-open` prints the link instead (for the Claude desktop browser pane). Every write needs that token, so keep the link to yourself. Ctrl-C stops it.

- **Follow the steps:** a strip at the top shows 1 QC report, 2 Discuss, 3 Decide for this version: the QC result, what is open and whose turn it is, and whether you can decide. Click a step to go there. The workbench opens on the QC report tab: the findings (click one to pin a comment on it) and the full report below them.

- **Look:** tabs with the version's views (listed in each model's section). A click on a picture selects what you clicked, a cell, a well, a curve or a contact, and shows the model's values there.

- **Comment:** write in the Comment box. The comment keeps what you clicked (its anchor) and the view you were on, so the modeler sees exactly what you saw. Pins mark commented places on the maps.

- **Talk it through:** each comment is a thread. The modeler replies there, often with views you can open with one click; you reply, or write in an answered thread to reopen it. Each thread says whose turn it is. Fluid has no threads: the fluid modeler answers your comments in its next version.

- **New versions:** the version picker says where each version came from (for example "v2 · from proposal \#1 on v1"). When the modeler builds a new version while the page is open, a bar offers to open it. A later version's QC report tab starts with what changed: the spec changes, QC findings fixed, still there or new, and the comments it answers.

- **Decide:** while the version waits for review, a Decision box takes approve or reject (see Deciding in the workbench below).

Agents don't start the workbench: it writes as you, so they give you the command. A workbench started without a terminal can't approve or reject: it shows the `arsnt review` commands instead.

**A review session**

Ask the modeler in Claude Code for a "review session on geo version 4" (or res, or well): it waits for you and wakes on each comment, and the workbench shows it as listening.

![a review session · 7 steps between you and the modeler](images/user-guide-019-213a280b5a86.png)

Figure U-15. a review session · 7 steps between you and the modeler

A rejected proposal comes back to step 4 with your reason; a well change goes to the data manager instead of steps 4 to 6. End session on the workbench releases the modeler.

**Changes, previews and the diff** (proposals and What-if for geo and res; the diff for all three)

- **Proposals.** When a thread calls for a change, the modeler posts a proposal in it: the spec changes (for example `petro.vsh_cutoff 0.5 -> 0.4` or `scal.2.nw 3 -> 2.5`), why, what it should change, and usually a preview. Accept it, or reject it with a reason, on its card, or at a terminal (Command reference › Review).

- **Building from a proposal.** Only an accepted proposal is built, by its modeler: the new version uses the same data as the one it changes, names the proposal in its assumptions, and the modeler answers the threads with it. From a terminal: `--from-proposal` (Command reference › Studies, Geo, Res).

- **What-if.** Change the settings on the What-if tab and press Preview: a scratch build on the version's own data, compared with it. Geo takes seconds (about 2 s at 200,000 cells); res takes under a second and runs no simulation. You see the numbers that moved, QC findings fixed or new, and the difference map (geo) or the curves and contacts over the version's (res). Nothing is saved as a version; preview grids are deleted after 7 days (`[geo_review] preview_keep_days`).

- **Your own change.** After a preview, "Ask the agent to build this" makes it your proposal, accepted at once. Tick the comments it answers; with none ticked, your reason becomes a new comment.

- **Diff.** The Diff tab compares the version with the one it was built from (or another you pick): spec changes, numbers side by side (zone volumes, tops misfit and errors at the wells for geo; pore volume per contact interval, end points and contacts for res; wells, perforations and volumes for well), QC findings fixed, still there or new, and the comments this version answers. Geo draws difference maps by layer, or by zone when the layering changed.

**Deciding in the workbench**

While the version waits for review, the Decision box approves or rejects it, with the same record as the terminal.

- **Confirm:** type the model name and version (for example `FieldA_WF_Geo v2`), as the terminal asks you to type `approve`.

- **Open change comments block approval:** the box lists them; answer them first, or reject. Open questions and notes are listed but don't block.

- **Reject needs a reason:** it reaches the modeler as a comment, as a rejection in the terminal does.

- **Same record:** the approval goes through the reviewer tools and is tied to the QC report on the workbench's QC report tab.

- **Started from a terminal only:** a workbench an agent started shows the `arsnt review approve|reject` commands instead of the box.

**The Decision box.** A workbench started from a terminal, here on geo v3: type GEO_REVIEW_TEST v3 to confirm, and write a comment to reject.

![Geo review workbench started from a terminal, on v3: the step strip at Decide, the QC report tab with what changed from v2, and the Decision box](images/user-guide-020-00639dd61d05.png)

*Figure U-16. Geo review workbench started from a terminal, on v3: the step strip at Decide, the QC report tab with what changed from v2, and the Decision box*

**Without the workbench.** Ask your AI tool what's waiting:

`> what is waiting for my review?`

> *1 waiting: fluid FieldA_WF_Oil version 2. QC report: ~/ars-agents/data/files/qc/fluid_FieldA_WF_Oil_v2/fluid_qc.html*

Then approve or reject it at a terminal, with the command your AI tool gives you: see Approving a model. Approval is intended to be performed by the engineer in the terminal. This is a workflow safeguard, not an independent security boundary if an agent has unrestricted shell access under the same user identity.

What to check in each report, and how to reject:

1.  **List what is waiting:** ask "what is waiting for my review?".

2.  **Open the QC report** (ask for it, or open the link the modeler gave you). Check:

    - **Fluid:** lab points against model curves for CCE, DL and viscosity with error tables; the phase envelope; the black-oil tables checked for what OPM needs; tuning errors against tolerance.

    - **Geo:** surfaces against the tops; each well's model cell against its upscaled logs; layer maps and sections; distributions and poro-perm against the logs; pore volume per zone.

    - **Res:** relative permeability curves and end points per SATNUM; contacts and datum; rock; regions.

    - **Well:** well paths and perforated cells on the grid; the volume the deck applies against the measured volume (downtime shows here); missing months and spikes; the schedule.

3.  **Decide**, in the workbench or at a terminal (Approving a model).

    - Approve: the version becomes usable by decks.

    - Reject: a comment is required, for example "OWC should be 2165 m". Ask the modeler for a new version that addresses it.

Your approval is tied to the exact QC report you reviewed. If the agent revises the model, it produces a new report and needs a new approval.

**Comments instead of a verdict.** To ask for changes item by item without rejecting, comment in the review workbench: a comment is pinned where you clicked and becomes a thread. The modeler answers each comment with the version that addresses it, or explains why not; ask your AI tool for the open comments and their answers. From a terminal: `arsnt review comment`, `feedback` and `thread` (Command reference › Review).

## Building a simulation deck

![User Guide illustration 21](images/user-guide-021-059f9fdb1d56.png)

*Figure U-17. Approved model versions, deck validation and initialization.*

A newly built deck's cross-model checks include initial datum pressure and well BHP within the PVT range, constant region IDs within available tables and compatible geo references. Deck-derived/imported models may keep findings as warnings to preserve the source. Database consistency checks and OPM parsing still apply. If an INCLUDE is missing, ARSNT reports the filename; supply the real file and reload rather than inventing data.

Describe the study you want; the deck builder picks the approved models, asks for anything missing, and returns a validated deck.

`> build the deck for FieldA_WF`

> *Deck FieldA_WF is built and passed the OPM parser. It initialises with oil in place 20,539,276 SM3, gas 1,629,177,856 SM3, water 6,163,013 SM3 and an average pressure of 202.6 bar. Before the full run, you accept the initial state: arsnt review accept-init 3.*

**What happens**

1.  The requirement becomes a spec: model versions (latest approved unless you name one), dates, report steps, summary vectors, solver settings.

2.  The agent converts completions to grid cells, writes include files and renders the deck.

3.  It runs the cross-model checks and the OPM parser; a failed check stops it with the reason.

4.  The deck is stored with status validated, naming the exact model versions it used. Parser and consistency checks do not establish numerical convergence or geological validity.

To pin specific versions, name them: "use fluid v3, geo v7, res v4, well v2". A deck cannot use a model that is not approved, and the res version must be the one built on that geo version. From a terminal: `arsnt study build deck` (Command reference › Studies).

## Running simulations and results

A run requires validated deck status and accepted initialization. The default maximum is two active runs, configurable in the workspace. Automatic static/initialization views use an empirical 3,000 bytes-per-cell RAM estimate; this is not a full-run sizing guarantee. A wait timeout may leave the run running; inspect run.log, SMSPEC and the final simulation date before treating a result as complete.

The run agent starts OPM Flow in the background, reports progress, and stores summary vectors so you can query and compare runs.

First accept the deck's initial state, at a terminal (below). Then ask for the run:

    > run deck FieldA_WF
    > how is the run doing?

> *The run finished at report step 79 of 80, 1 October 2045, in 4 seconds. At the end: oil rate 300 sm3/d, field pressure 190 bar, water cut 3.4e-05.*

**Accept the initial state first.** A deck runs in full only after you accept its initial state, the initialisation view made by every deck build. Ask to see it ("show deck 3 at time zero"), then accept it at a terminal with the command the agent gives you (`arsnt review accept-init 3`; see Approving a model). Check that the view shows report step 0 at day 0. Review the fluids in place, average pressure and contact checks. Acceptance is tied to the deck file, its includes, Flow options and the view’s EGRID, INIT and UNRST files. If any change, regenerate the view and review it again. A view without report step 0 at day 0 needs a new review after upgrade. If something is wrong, reject it (`reject-init`) with a comment for the model at fault: the comment goes to that model's review feedback. The agent's normal tool permissions exclude this decision. With auto-approve on, a deck whose checks all pass or are not applicable is accepted for you; warnings and failures require a decision. Forecast scenarios can carry over a directly accepted initial state when the fluid, geo and res versions and initial inventories/pressure agree within the configured check. A passed initialization is not a forecast approval. Source: [<u>arsnt/deck/init_review.py</u>](https://github.com/agugun/arsnt/blob/v1.2.0/arsnt/deck/init_review.py).

**What you see.** Norne's initialisation view in ResInsight ("show the Norne deck at time zero"): one time step (06 Nov 1997), oil saturation at time zero in the 3D view, the cell count and statistics in the info box, and the other initial results (PRESSURE, RS, SGAS, SOIL ...) under Result Property in the property editor.

![ResInsight: Norne's initialisation view at time zero, oil saturation](images/user-guide-022-a7513a7d6186.png)

*Figure U-18. ResInsight: Norne's initialisation view at time zero, oil saturation*

- **Run:** "Run deck FieldA_WF20." You get a run id; up to `max_parallel` runs go at once.

- **Check progress:** "Status of run 12?" shows running, done or failed, with the end of the OPM log.

- **Query results:** "Plot FOPR and FWCT for runs 12 and 13" or "WBHP for P-03 in run 12."

- **Trace a result:** every run points to its deck, and every deck to its fluid, geo, res and well versions and their source files.

**Watching a run.** Long runs take minutes, so check that Flow is moving, not just wait. Ask the run agent "How is run 3 doing?" for the report step, simulated date, percent done and time left; it says so when the log has stopped moving, and gives the last log lines if Flow exits without finishing. The full log is `run.log` in the run folder. To follow a run live yourself: `arsnt runs watch` (Command reference › Runs and results).

**Looking at results in ResInsight.** Ask the results viewer: it opens ResInsight on your desktop. ARSNT finds ResInsight on PATH, in `/opt/ResInsight` or in `~/.local/opt/ResInsight`, or at `[viewer] resinsight_bin`. From a terminal: `arsnt results open` (Command reference › Runs and results).

| To see | Ask | What it is |
|----|----|----|
| A run | "open run 3 in ResInsight" | the run's grid and restart steps |
| A geo model (static) | "show geo version 4 in ResInsight" | the grid and PORO, PERMX/Y/Z, NTG, PORV, DEPTH, and the region arrays once a res model is on it; made by an OPM Flow dry run after every geo or res build |
| A deck at time zero | "show deck 3 at time zero" | the dynamic model initialised: PRESSURE, SWAT, SGAS, RS/RV and the fluids in place per FIPNUM region, from one 1e-4 day step without wells; made after every deck build |

The deck build reports the fluids in place (oil, gas, water, average pressure) and checks the contacts: below the OWC only water, below the GOC no free gas. Neither view is a run: nothing is written to `runs`.

**Summary plots.** A run opens with its summary vectors beside the grid. For a quick plot of a well against its history, ResInsight's own option makes one: `resinsight --summaryplot -h "WWPR:B-3H" <run folder>/NORNE_HM.SMSPEC` (`-h` adds the history vector). Below, Norne's B-3H: the simulated water (line) rises in 2001 to about 4,000 sm3/d while the history (crosses) stays low until 2003, the early water the HM report flags.

![ResInsight summary plot: Norne well B-3H water production rate, simulated against history](images/user-guide-023-9260b73b0cfb.png)

*Figure U-19. ResInsight summary plot: Norne well B-3H water production rate, simulated against history*

**A result at a time step.** A run opens on its first time step and the oil saturation. Pick another result under Result Property in the property editor (SWAT, PRESSURE ...) and move the time slider in the toolbar, or press its last-step button. Below, Norne's water saturation at the end of history (time step 64 of 64, 10 Oct 2006): water (red) has swept the north end and the eastern segment.

![ResInsight: Norne water saturation at the end of history, 10 Oct 2006](images/user-guide-024-c51c09967693.png)

*Figure U-20. ResInsight: Norne water saturation at the end of history, 10 Oct 2006*

**Release Flow is recommended. The runner normally uses \[paths\] flow_bin (study-specific options are passed to this executable); if it is unavailable, the low-level runner can fall back to opm.simulators bindings, without binary options. For normal work use the release build (see [<u>runner.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/sim/runner.py#L22-L67)): a debug build** is many times slower, and `arsnt` refuses a config whose `flow_bin` points at it. The Debug build is only for debugging, below.

**Debugging OPM on a deck**

Ask "Debug deck FieldA_WF20, stop at parse". The run agent copies the deck to a debug folder, writes a VS Code launch configuration for your Debug OPM build, and opens VS Code on your OPM source. Press F5 to start; the debugger stops where you asked.

| Stop point | Where it stops                                  |
|------------|-------------------------------------------------|
| `parse`    | Keyword parsing of the deck                     |
| `state`    | Building grid, properties and PVT from the deck |
| `schedule` | Processing the SCHEDULE section                 |
| `custom`   | Any function or `file:line` you name            |

You need OPM built from source with debug symbols, VS Code with the C/C++ extension, and gdb. Set `opm_source_root`, `opm_debug_flow` and `vscode_bin` in `arsnt.toml`. The agent must run on the same machine as VS Code.

**Engineering review: numerical behavior**

A completed run is not necessarily an acceptable run. Inspect convergence warnings, timestep cuts, nonlinear and linear iterations, material balance, well-control switching and anomalous pressure or saturation behavior where the simulator exposes these diagnostics. Record any solver changes and rerun the same case before attributing a result difference to reservoir physics. This is an engineer's review checklist, not a claim that ARSNT automatically extracts every diagnostic.

## History matching

![User Guide illustration 25](images/user-guide-025-3544d06dc0c5.png)

*Figure U-21. Sensitivity, calibration and confirmation workflow.*

The history matcher compares a finished run with the measured history and proposes parameter changes; it never edits a model. You accept or reject its proposal, the modelers build the new versions, and a confirming run closes the match. The forecast from the matched deck is the next section, Prediction. A lower misfit does not establish a unique reservoir model or guarantee forecast accuracy; review parameter plausibility and alternative matches.

`> how well does run 1 of Norne match the history?`

> *Run 1 against the deck history: misfit 47.39 over 7,899 monthly values. The worst is water: D-1CH produces 545 % too much cumulative water, B-3H 57 % and E-3AH 507 %.*

`> set up a history match SYN on deck 1: PERMX in layer 1 x0.25 to 4, Corey nw 1.5 to 4, run 2 as the truth`

> *History match SYN on deck 1: 2 parameters: kx_L1, PERMX x 0.25–4 (log) in layer 1, start 1; nw, Corey nw 1.5–4 in SATNUM 1, start 2. Observations: run 2 as the truth. σ: oil 10 % (floor 1), water 10 % (floor 1), BHP 5.*

It waits for your yes before it runs anything. Then:

`> run the search and make a proposal`

> *Proposal 1 for SYN: misfit 0 (base 1.2). geo: PERMX and PERMY x 0.5 in layer 1. res: Corey nw 3 in SATNUM 1 (was 2). Review it with arsnt review hm show 1.*

The misfit example uses the Norne base run. The setup and proposal illustrate a separate historical synthetic case.

**What happens**

1.  **Misfit.** The agent reads the observations (the study's production, or the deck's history vectors), gives the total misfit and the worst wells in words ("water in P2 arrives 14 months early"), and on request the HM report notebook.

2.  **Setup.** It lists what parameters can act on, proposes ranges with reasons, and reads the setup back. Nothing runs until you say yes. Ranges are yours; it never widens one.

3.  **Base case and sensitivity.** Variant decks run in parallel in Flow (within `[hm]` in `arsnt.toml`); you get the ranking of parameters and the ones with no effect. Jobs can be stopped and continue where they stopped.

4.  **Search and proposal.** The optimiser searches from the best case; the proposal rounds values to what a modeler types and is run as its own case.

5.  **Your decision**, at a terminal with the commands the matcher gives you (Approving a model): `arsnt review hm show <id>`, then `accept` (raises a request to each parameter's owner, for example "geo: PERMX x 0.6 in zone Lower") or `reject` with a comment.

6.  **Confirmation.** The modelers build new versions, you approve them, the deck is rebuilt and run, and the matcher checks the run equals the proposal. The study's optional `match` task completes only then.

**In a study.** With production history in the study, the match is the study's optional `match` task, and the history matcher reads the study's production (source `data_production`; `auto` picks it). The steps after the run:

1.  Ask "how well does the run match the history?": the misfit and the HM report.

2.  Setup, base case, sensitivity, search and proposal, as above.

3.  *You* accept the proposal at a terminal: one request to each parameter's owner. The match task waits, and the owners' tasks (here geo and res) are ready again.

4.  Each owner builds a new version with the proposal's values; *you* review and approve it, and the owner resolves its request.

5.  The deck is rebuilt from the approved models; *you* accept its initial state, and it runs.

6.  The matcher checks that this run equals the proposal; only then does the match task complete.

For terminal examples using `arsnt hm`, see Command reference › History matching.

**Engineering review: calibration and uncertainty**

Treat history matching as an inverse problem. Several physically plausible parameter sets may match the same observations and produce different forecasts. Weight residuals using measurement uncertainty where available, avoid counting imposed controls as independent observations, and constrain parameter changes to defensible geological and engineering ranges. Compare alternative matches and retain rejected proposals and their rationale. Ensemble methods and probabilistic forecasts should not be assumed to be available unless explicitly supported by the installed release.

### What the HM report shows

The history-match report is an HTML export of a notebook. The following figures show the Norne base run against 1997–2006 history (`arsnt hm report 1`), its sensitivity (`arsnt hm match-report NORNE_HM`), and a separate sensitivity test using synthetic SPE1 inputs.

**Findings.** The total misfit (Norne: 47.4 over 7,899 monthly values) and the worst terms in words: cumulative water far too high in D-1CH (+545 %), B-3H (+57 %) and E-3AH (+507 %), and water arriving early in 16 producers.

![HM report on Norne: total misfit and findings](images/user-guide-026-1ff3045a9072.png)

*Figure U-22. HM report on Norne: total misfit and findings*

**Misfit per well.** Bars stack each well's misfit by quantity. The map puts it at the well positions (grid i, j), so a region that is off shows as a cluster. On Norne it is nearly all water, and D-1CH stands out.

![HM report on Norne: misfit per well by quantity, and at the well positions](images/user-guide-027-76340391c9fe.png)

*Figure U-23. HM report on Norne: misfit per well by quantity, and at the well positions*

**A well, observed against simulated.** Circles are the history, the line is the run, and the grey band is ±σ. The dashed line marks simulated water breakthrough and the dotted line the observed one: B-3H's water arrives 7 months early. The oil panel says in how many months Flow was given the oil rate (ORAT, not counted) and in how many it is matched (RESV).

![HM report on Norne: well B-3H, observed against simulated oil, water and gas](images/user-guide-028-ff30cdf5c64d.png)

*Figure U-24. HM report on Norne: well B-3H, observed against simulated oil, water and gas*

**Field.** Cumulative oil, water, gas and injection, observed against simulated over the same months. Norne's simulated water ends about 45 % above the observed.

![HM report on Norne: field cumulatives, observed against simulated](images/user-guide-029-b0e5e7c006f8.png)

*Figure U-25. HM report on Norne: field cumulatives, observed against simulated*

**Parameters and sensitivity.** In the match report: the parameters with their ranges and the best case's values (flagged at a bound), the tornado (each parameter at its low and high end against the base) and the ranking. Opening fault E_01 lowers the misfit most (−6.6); Garn and fault BC have no effect.

![Match report on Norne: parameters, sensitivity tornado and ranking](images/user-guide-030-d9843618cd79.png)

*Figure U-26. Match report on Norne: parameters, sensitivity tornado and ranking*

**Base and best case in ResInsight.** The same B-3H well, as a ResInsight summary plot of the base run (NORNE_HM) and the best sensitivity case (fault E_01 opened, rerun with its grid output kept). Opening E_01 cuts B-3H's early water from about 4,000 to about 1,000 sm3/d in 2001–02, much closer to the history (crosses); the later water barely changes.

![ResInsight summary plot: B-3H water rate, base run against fault E_01 opened, with the history](images/user-guide-031-8e3ac5d8880d.png)

*Figure U-27. ResInsight summary plot: B-3H water rate, base run against fault E_01 opened, with the history*

In this SPE1-based test, the synthetic reference uses layer 1 PERMX ×0.5 and krg_max 0.5. The test compares a base case and ten single-parameter variations. Reducing the layer 1 permeability multiplier and the gas endpoint gave the two largest reductions in misfit. This ranks sensitivities for this case only.

![User Guide illustration 32](images/user-guide-032-c669973415a0.png)

*Figure U-28. Synthetic SPE1 sensitivity test. OPM Flow 2024.10 initialized the case. The simulations used the OPM Flow 2026.10 Python bindings. Negative bars show lower misfit than the base case. These results show sensitivity only and do not validate a forecast.*

## Prediction

Put the future well controls in the study inbox (a controls table: well, date, control mode, rate, BHP limit; see Preparing model inputs). The well modeler turns them into prediction events after the history, and the deck runs on to the study's end date. Ask "run the forecast for FieldA_WF", then "show the forecast in ResInsight". A forecast has no separate approval step yet. Engineering acceptance remains the engineer's responsibility: check that the run reaches the study's end date and that the well controls were applied (warnings in `run.log`). From a terminal: `arsnt study run` (Command reference › Studies).

After a match, the forecast is the run of the matched deck (step 5 of In a study, under History matching). To check that the controls took over, look at the rates at the first prediction date: the producers and injectors switch from the history's rates to the planned ones (the run's summary plots in ResInsight).

**The end of the study.** The results viewer opens the run and completes the study's last task; the study's status then says "Study FieldA_WF is complete."

`> run the forecast for FieldA_WF`

> *Run 1 finished and stored. It ran to 1 October 2045; at the end: oil rate 300 sm3/d, field pressure 190 bar, water cut 3.4e-05.*

**Engineering review: forecast acceptance**

Before using a forecast for a decision, review the accepted base model, future controls, operating constraints, initial or restart state, forecast duration and scenario assumptions. Compare cumulative production and recovery on a consistent basis. A deterministic scenario comparison is not a probability distribution or an economic ranking. Record the engineer's forecast acceptance separately when no dedicated application approval gate exists.

## Forecast scenarios

![User Guide illustration 33](images/user-guide-033-7465926674d7.png)

*Figure U-29. Scenario construction, execution and comparison.*

A forecast scenario is one forecast case of a study: the same reservoir, run on to a later end date, with the wells as they are or with new wells and new controls. Scenarios start from the study's base: the confirmed history match if the study has one, else the study's run. Make as many as you like, run them, and compare them in one report.

**What a scenario may change.** Only the forecast period, after the end of the history. Without a data folder, the scenario runs the base wells on to its end date under their prediction controls. A data folder (CSV or Excel tables, as in Preparing model inputs) may hold:

- new wells: a well table (name, x, y, type, phase, group), and their perforations, by measured depth with a deviation survey or by grid cells (i, j, k1, k2) without one;

- new controls from a date on, for any well (well_name, date, control, rate, bhp): for a base well they replace its prediction controls from that date.

The scenario refuses changes to existing well definitions, trajectories, economic limits or the group hierarchy, and protects completions, events and group controls through history. With a verbatim source schedule, the forecast starts after that deck's end. New scenario well versions must be approved before the deck is built; the fluid, geo and res versions remain the base's. A match in progress or blocked without a confirmed proposal prevents fallback to an unmatched run. The scenario must end after the base deck's end. Source: [<u>arsnt/forecast/scenarios.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/forecast/scenarios.py#L54-L365).

**Your decisions.** The scenario's wells are a new well model version (NORNE_Wells_infill), built by the well modeler's pipeline with its QC report: you approve it as any well version. A scenario without new wells or controls (`base`) keeps the base's approved version, and its wells run on under their last controls. Its deck's initial state is the base deck's, so it is accepted for you when the fluids in place are the same ("carried over from deck 1"); if they differ, you look at it and accept it yourself. Nothing runs before both.

**The report.** Comparing the scenarios runs a comparison notebook on the scenarios that have run, with the base run as a dotted line: field oil, water and gas rates, water injection, pressure, the cumulatives and the recovery factor over time, the well rates of each scenario, and a table of each case at its end date. The report is kept in the study folder (`forecast/compare_<time>/`) and listed with the study's QC reports.

**In a study.** The study's `forecast` task opens after the run, like the match task, and is optional. It is done once at least one scenario has run and the scenarios have been compared.

**Imported decks.** A deck that keeps its SCHEDULE as it was (Norne, a deck import) keeps its history as it is; the scenario adds the new wells and controls after the last history date.

**Ask your AI tool:** "Make a forecast scenario for NORNE to 2015 with an infill producer from 2007: the tables are in ~/norne-infill", then "Run it" and "Compare the scenarios".

From a terminal: `arsnt scenario create`, `run` and `compare` (Command reference › Forecast scenarios).

## Study report

At the end of a study, ARSNT writes the study report: one document a reviewer can follow without opening ARSNT, as an HTML page and a Word file for you to edit and hand in. It is written from the database, in ten sections:

1.  **Objective:** the study's requirement, dates and tasks.

2.  **Summary** (narrative, below).

3.  **Data:** each source the data manager loaded, its rows and its sha256; the requests between the agents and how they were resolved.

4.  **Models:** for each of fluid, geo, res and well, the version the final deck uses, its QC result and findings that aren't a pass, its key numbers, and the assumptions the modeler recorded, with a link to its QC report.

5.  **Review decisions:** who approved or rejected what, when and why; the initial states accepted; the history match decisions. Decisions not made by a person (`auto_approve`, an initial state carried over to a scenario deck) are said as such.

6.  **Deck and runs:** the deck, its fluids in place and initialisation checks, and each run at its end.

7.  **History match:** the cases, the misfits, the proposals and their confirmation.

8.  **Forecast scenarios:** each scenario at its end date, with a link to the comparison.

9.  **Discussion** (narrative).

10. **Open issues and assumptions:** tasks not done, open requests and review comments, models approved with failing QC findings, and the data manager's warnings.

**Every number comes from the database.** Hover over a number in the HTML report to see its record (the table, the row, the column); `trace.json` beside the report lists them all. The plots stay in the QC reports and the forecast comparison, which the report links.

**The narrative.** The summary and the discussion are the only text not from the database. The results viewer can draft them from the report's own numbers; they are then shown as written by the agent, not from the database, for you to check and edit in Word. Made from a terminal, they are placeholders for you to write. The draft is kept, so making the report again keeps it.

The report is written to the study folder, `report/report_<time>.html` and `.docx`; each new report is a new file.

**Ask your AI tool:** "Write the study report for FieldA_WF", or "Write the study report with a summary and discussion".

From a terminal: `arsnt study report FieldA_WF --open` (Command reference › Studies).

**Reproducibility checklist**

Retain the study identifier, source-data files and checksums where practical, model version identifiers, generated deck and included files, simulator and ARSNT versions, dependency environment, solver settings, execution date, results and review decisions. The existing versioning and audit log support traceability; any additional metadata not automatically recorded should be retained with the study report. Reproducibility means that another engineer can reconstruct the inputs and rerun the case within documented numerical tolerances.
