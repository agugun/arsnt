## Study

A study is one simulation activity with a specific goal, such as a 20-year waterflood forecast for one field. It carries the workflow in the Overview table from data to prediction: step 1 is the study's data task, steps 2 to 6 its geo, fluid, res and well tasks, step 7 its deck task, steps 8 and 9 its run task, and step 10 its optional match task. Each task belongs to one agent. The study's board says which task is ready, and each agent does only its own. The `study` skill hands each agent its ready task and tells you when something needs you (a missing file, a review, a yes before a run).

**The full cycle.** The agents do the work; the steps marked *you* wait for you.

1. **Start the study** with its goal, dates and report steps.
2. **Data:** put the files in the inbox, the production history too if the field has produced; the data manager checks and loads them (Preparing model inputs).
3. **Models:** geo, fluid, res (after geo) and well. *You* review each version: its QC report, comments, then approve or reject. A rejected version comes back as a new one (Building models, Reviewing a model).
4. **Deck:** built from the four approved models. *You* accept its initial state before it runs (Running simulations and results).
5. **Run:** the history, then the forecast under the prediction controls to the study's end date.
6. **Match** (optional, needs production history): misfit, setup, base case, sensitivity, search, proposal. *You* accept it; the modelers build new versions, *you* approve them; the deck is rebuilt, *you* accept its initial state, and its run confirms the match (History matching).
7. **Forecast:** the matched deck's run to the end date (Prediction).
8. **Forecast scenarios** (optional): other forecast cases from the same base, with new wells or new controls, run and compared in one report (Forecast scenarios).
9. **Results:** the results viewer opens the run, and the study is complete.
10. **Report** (when you want one): the study report, one HTML and Word document from the database, for you to edit and hand in (Study report).

**In Claude**

```
> start a study FieldA_WF: waterflood with 2 injectors, 20 years from January 2026, quarterly reports
```

> Study FieldA\_WF is created. Put its raw data in \~/opm-agents/data/files/studies/FieldA\_WF/inbox; the data manager is next.

Put the data in the study's inbox (see Preparing model inputs), then:

```
> run study FieldA_WF
> how is study FieldA_WF doing?
```

> FieldA\_WF: 5 of 9 tasks done. Data, fluid, geo, res and well are done; the deck builder is next.

**In the terminal**

```
$ arsnt study init FieldA_WF --requirement "Waterflood with 2 injectors, 20 years" --years 20 --start-date 2026-01-01 --report quarterly
Study FieldA_WF created: ~/opm-agents/data/files/studies/FieldA_WF
Put its raw data in ~/opm-agents/data/files/studies/FieldA_WF/inbox; the data manager is next.

$ arsnt study status FieldA_WF
Study FieldA_WF: 5 of 9 tasks done; ready: deck (deck-builder).
  data   data-manager    done
  fluid  fluid-modeler   done        {"version_id": 1, "model": "FieldA_WF_Oil", "version": 1}
  geo    geo-modeler     done        {"version_id": 1, "model": "FieldA_WF_Geo", "version": 1}
  res    res-modeler     done        {"version_id": 1, "model": "FieldA_WF_Res", "version": 1}
  well   well-modeler    done        {"version_id": 1, "model": "FieldA_WF_Wells", "version": 1}
  deck   deck-builder    ready
  run    run-agent       waiting
  view   results-viewer  waiting
  match  history-matcher waiting
```

The terminal starts the study and shows its board; the agents do the tasks, so run the study from Claude.

The same from a terminal:

```
arsnt study init FieldA_WF --requirement "Waterflood with 2 injectors, 20 years" --years 20 --report quarterly
# put the raw data in $OPWS_STUDIES/FieldA_WF/inbox/
arsnt data check FieldA_WF          # what each modeler will get, and what is missing (writes nothing)
arsnt data load FieldA_WF           # tables to the database; LAS, SEG-Y, documents filed and catalogued
arsnt study build geo FieldA_WF --complete    # builds; the task completes once the version is approved
arsnt review open geo <version id>            # you: QC report, comments, approve or reject
arsnt study task FieldA_WF geo complete --result '{"version_id": <id>}'   # after your approval
#   likewise fluid, then res and well (after geo)
arsnt study build deck FieldA_WF --complete
arsnt review accept-init <deck id>            # you: the initial state (look first: results open --deck <id> --init)
arsnt study task FieldA_WF deck complete --result '{"deck_id": <id>}'
arsnt study run FieldA_WF           # run the deck, store the results, complete the run task
arsnt hm misfit <run id> --study FieldA_WF    # with production history: how well it matches (History matching)
arsnt study task FieldA_WF view start
arsnt results open --study FieldA_WF   # the run in ResInsight
arsnt study task FieldA_WF view complete      # the study is complete
arsnt study status FieldA_WF        # the board: tasks, open requests, what is next
```

The res task starts after geo, because the res model sits on its grid (the well model uses that grid too when geo is done); the deck waits for all four models. A modeler that lacks data raises a request to the data manager and waits; the board shows it, and you resolve it by adding the file and loading again.

## Preparing model inputs

Model inputs go to the **data manager** agent, which owns the study's data task. You put the files in the study's inbox and ask it to load them; it tells you what each modeler is still missing and where to put it. It never fills in a missing number.

|  | Data manager |
| --- | --- |
| Input | Whatever you drop in the study inbox: the PVT lab report workbook, the SCAL workbook, tops, LAS logs, geo.json, the well table, surveys, perforations, controls and production history (CSV or any Excel sheet), a Landmark EDM XML export (Compass, WellPlan: its named wellbores become wells with wellhead and KB, their definitive surveys the surveys, in metres), OpenWorks well picks and perforations exports (.dat, as Equinor gives Volve's: a perforation with no date is open from the well's first production), and files such as SEG-Y, surfaces, grids, documents and images (a file in a folder named after one of the study's wells, such as 31\_2-5 for 31/2-5, or 15\_9\_F\_15A\_VSP for 15/9-F-15 A, is filed as that well's; a LAS file in a VSP or checkshot folder is borehole seismic, not a log, and checkshot .ASC files are filed as well data); a well name written with Sodir's or Equinor's NO prefix ('NO 15/9-F-12', 'NO\_15/9-F-12') is the same well, 15/9-F-12, in every table, log and folder, and the data manager says which names it changed; a study that chooses its wells (`arsnt study wells`) keeps only their rows in the wells, surveys, perforations, controls and history, and the load says what it left out, file by file |
| Process | Recognises each file by its content (any file name), maps column-name variants (WELL, EASTING, TVDSS, MD\_TOP …; a unit in the name, as in Oil (Sm3), is read, and FIELD units are converted to METRIC (Your first own study › Units)) (a tops Z that is negative throughout, as Sodir publishes it, is an elevation: read as TVDSS positive down, and said), checks tables against each other and the files (tops against logs, tops outside the grid's area, perforations against surveys, OWC against the water logs), and lists what each modeler still lacks; it never fills in a missing number |
| Output | The study's data, ready for the modelers: tables in the database, file-native data filed and catalogued, every row pointing at its source file. Which model uses what is below. |

| Data | Stored as | Used by |
| --- | --- | --- |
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

1. **Get the templates.** The fluid lab data goes in one Excel workbook with fixed sheets, and SCAL can come in its own workbook. `arsnt fluid template lab.xlsx --example` and `arsnt res template scal.xlsx --example` write them, or ask Claude "give me the lab report template".
2. **Put every file in the inbox**, `$OPWS_STUDIES/<study>/inbox/`, under any file name. The table above is the checklist.
3. **Check** what the data manager recognises and what each modeler still lacks. Nothing is written yet.
4. **Add what it asks for.** Only you have the missing numbers; put the file in the inbox and check again.
5. **Load.** The data goes into the database. When all four modelers are ready, the data task completes and the modelers can start. In the terminal, `arsnt data load <study> --complete` completes it.

**On Windows.** Files exported on the Windows side (from Petrel, say, under `C:\Users\…`) can stay there: link their folder into the study's inbox, and the data manager reads it with the rest of the inbox. In the ARSNT terminal:

```
ln -s /mnt/c/Users/me/Exports/FieldA ~/opm-agents/studies/FieldA/inbox/exports
```

A single file can also be given by its Windows path (`C:\Users\me\Exports\A1.las`, as Explorer's "Copy as path" gives it): the agents read it from `/mnt/c`. Reading across to Windows is slower than the workspace's own disk, so for large files (SEG-Y, big LAS sets) copy them into the inbox instead.

**Production history and the forecast.** If the field has produced, put its history in the inbox too: a table of well, date, and oil, water, gas and water injected (volumes per day or per month), with BHP; Volve's daily production workbook is read as it is. A well the well table gives no type or phase (an EDM export gives none) gets them from the workbook's WELL\_TYPE, its last: OP is a PRODUCER of OIL, WI an INJECTOR of WATER; a well whose type changed over time is said, since the well model holds one type per well. A well with production or injection but no perforation is a warning that names its well's perforated wellbores (Volve's history names 15/9-F-11 where its perforations name F-11 B): the deck can't flow it. The well model replays it as history, and the controls dated after the last history month become the forecast. The history matcher uses the same table as its observations, and `data check` lists it as `history`.

Steps 3 to 5, in Claude and in the terminal:

**In Claude**

```
> load the data for study <study> and tell me what's missing
```

> All four modelers have what they need. Loaded for FieldA\_WF: the PVT lab report, 12 tops and 4 LAS logs for wells A to D, the grid spec and contacts, and 2 wells (I1, P1) with surveys, perforations and controls. The lab report has no CCE, DL or viscosity data, so the fluid model can't be checked against them. One file wasn't recognised and is left in the inbox: mystery.bin.

The data manager checks the inbox first, then loads it. It answers with what each modeler (fluid, geo, res, well) still needs. Once all four are ready, it completes the data task and the modelers can start.

**In the terminal**

```
$ arsnt data check FieldA_WF      # reports only, writes nothing
All four modelers have what they need.  (check only: nothing was written)
  pvt                 1 rows
  tops               12 rows  wells: A, B, C, D
  logs                4 files  wells: A, B, C, D  curves: PERM, PHIE, VSH
  geo_spec            1 rows
  contacts            1 rows
  wells               2 rows  wells: I1, P1
  surveys             4 rows  wells: I1, P1
  perforations        2 rows  wells: I1, P1
  controls            2 rows  wells: I1, P1
  fluid: ready
  geo: ready
  res: ready
  well: ready
    fluid [warning] CCE: no CCE data: the model can't be checked against it
    fluid [warning] DL: no DL data: the model can't be checked against it
    fluid [warning] Viscosity: no Viscosity data: the model can't be checked against it
  not recognised (left in the inbox): mystery.bin

$ arsnt data load FieldA_WF
All four modelers have what they need.
  (the same report; this time the data is written)
```

### From an existing deck

When the input is a working OPM or Eclipse deck rather than raw files, the information is extracted from the deck instead. There are two routes.

**Through the data manager, in a study.** Start a study and give the data manager the deck: `arsnt data from-deck SPE9_RB .../SPE9.DATA`. It reverse-engineers the deck into the study's data, so each agent rebuilds its own part: the modelers build from that input as it is, the deck builder renders the deck, and `arsnt study compare SPE9_RB --deck-only` proves the generated deck is the same simulation deck without a run; `arsnt study compare SPE9_RB` then runs both and compares the results. A second study can take the same input with `arsnt data from-study`. `arsnt deck compare A.DATA B.DATA` compares any two decks.

**Through the deck importer.** Give the deck importer a working deck; it splits it into fluid, geo, res and well models, and proves the split is faithful by rebuilding the deck and comparing results with the original.

**In Claude**

```
> import decks/HELLO.DATA as HELLO_IMP
```

> Imported HELLO.DATA as HELLO\_IMP: fluid, geo, res and well models are waiting for your review. 26 keywords are carried verbatim; the schedule is modelled.

After you approve the four models:

```
> verify the HELLO_IMP round trip
```

> Round trip passed: static, initial state and 38 summary vectors match the original within tolerance.

**What happens**

1. The importer parses the deck with OPM and writes a **coverage report**: every keyword is mapped, passed through unchanged, or unsupported. Unsupported keywords that would change results stop the import, and you're told which ones.
2. It creates draft fluid, geo, res and well models (origin `imported`) and a deck spec, then submits them for review.
3. You review and approve the four models as usual; the QC reports also show the coverage report.
4. The deck builder rebuilds the deck from the approved models, both decks are run in OPM Flow, and the results are compared at three levels: static input, initial state, and summary vectors over time.
5. You get a **round-trip report**: pass/fail per level, and the first difference if any (e.g. a cell value or a missing schedule event).

**In the terminal**

```
$ arsnt import deck --input decks/HELLO.DATA --name HELLO_IMP
Imported HELLO.DATA as HELLO_IMP: fluid, geo, res and well models are waiting for your review. 26 keywords are carried verbatim; schedule is model.

$ arsnt import verify --name HELLO_IMP
original: finished, report step 59/60, 01-Dec-2030, 100.0% of simulated time, 2s elapsed
rebuilt: finished, report step 59/60, 01-Dec-2030, 100.0% of simulated time, 2s elapsed
Round trip passed: static, initial state and 38 summary vectors match the original within tolerance.
```

Only a passing import is marked round-trip verified. Imported models can then be used like any other, for new decks, sensitivities or edits as new versions.

**Tips**

- The original deck must run in OPM Flow first.
- Imported PVT tables are used as they are; there is no EOS behind them. To re-tune from lab data, build a new fluid model with the fluid modeler.
- Imported completions use grid cells, so the well model stays tied to the imported geo model.

**Check the system yourself.** `~/arsnt/testing/spe9-reverse-loop.md` walks through the SPE9 reverse loop by hand, with the output to expect at each step; `~/arsnt/testing/spe9_loop.sh` runs it in about 30 seconds and prints PASS or FAIL per step.

## Your first own study

The samples come ready; your own field doesn't. This section says what each model needs from you, in what form and units, what ARSNT does when something is missing, and how to read what it refuses, so you can gather it before you start. The steps are those of Preparing model inputs: put the files in the study's inbox, check, add what's asked for, load.

### What each model needs

| Model | Required | Optional, and without it | Form |
| --- | --- | --- | --- |
| Fluid | A PVT lab report: sample, reservoir temperature, saturation pressure; the composition to a plus fraction, with the plus fraction's MW and SG; the separator stages | CCE, DL and viscosity: without them the fluid model isn't checked or tuned against the lab. Salinity: fresh water, said. Table pressures: 10 % to 3 × Psat. Measured GOR, Bo and API: compared in the QC report | `arsnt fluid template lab.xlsx`; `--unit-system FIELD` for °F, psia, scf/stb, rb/stb and lb/ft3. A PDF report is typed into it |
| Geo | Tops (well, surface, x, y, TVDSS); LAS logs with porosity in some wells; geo.json: surfaces top to base, layers per zone, the areal grid | Permeability log: a poro-perm transform, said. Shale volume: no net-to-gross cut-off. Surveys: a log in MD is placed with its well's survey, else MD = TVD. Depth horizons for the surfaces (`horizons`) | Tops: CSV or any Excel sheet. LAS 2.0. geo.json: Building models › Geo model. Or a grid from other software (Bring your own geo model) |
| Res | Contacts in geo.json: datum depth and pressure, OWC (GOC with a gas cap) | SCAL: Corey defaults, each said. Rock: 4.5e-5 1/bar at the datum pressure. Regions: one of each. Aquifers: none | `arsnt res template scal.xlsx`, or `scal`, `rock`, `regions` and `aquifers` in geo.json |
| Well | Wells (well, x, y; type and phase for those completed); surveys (MD with x, y and TVDSS, or inclination and azimuth); perforations (well, date, top and bottom MD) | KB. Groups: one, FIELD. Controls: none after the history. Production history: none to replay, so the run starts on the controls | CSV or any Excel sheet, one table per sheet, with column names ARSNT recognises (WELL, EASTING, TVDSS, MD\_TOP …); a Landmark EDM export gives wells and surveys, OpenWorks exports give tops and perforations |

A table is recognised by its columns, not its file name: a sheet with well, date and control is the controls. A well may come in more than one wells table (EDM's wellheads, and a table you add with the types): its rows are combined, and where both give a value the later table's is kept.

### The study's period

A study runs from its start date (the deck starts there, from equilibrium) to its end date. The well model takes what lies between: empty history rows before the start (a workbook's days before first oil) and everything from the end on are left out, and said. History with volumes before the start is refused at the data check: move the start with `arsnt study period <study> --start <date>`, which also changes the end (`--end`). A study of the field's first years is a study with an end date before the last history.

### Units

The models ARSNT builds from your data are METRIC (m, sm3, bar, °C). Your data may be in FIELD units: it is converted when it's loaded, and each conversion is said.

- **A column says its unit in its name:** `TVDSS (ft)`, `Oil [stb]`, `bhp_psia`, `Gas (Mscf)`. Converted: m, ft; sm3, m3, stb, bbl, Mstb, MMstb; scf, Mscf, MMscf; bar, barg, psi, psia, psig, kPa, MPa; each per day too. Gauge pressures become absolute.
- **A column with no unit is in the study's unit system** (`arsnt study init --unit-system FIELD`): FIELD means lengths in ft, oil and water in stb, gas in Mscf, pressures in psia. A target rate is in stb/d or Mscf/d by its control (GRAT, and RATE of a gas injector, are gas).
- **LAS files** say their own units: depths in ft become m, porosity in % or PU becomes a fraction.
- **geo.json** is in the study's unit system, or in its own with `"units": "FIELD"`: lengths in ft, pressures in psia, compressibility in 1/psi, aquifer volumes in stb.
- **The lab and SCAL workbooks** say theirs in Info (`unit_system`): FIELD lab data in °F, psia, scf/stb, rb/stb and lb/ft3; FIELD Pc in psi.
- **Refused:** a unit ARSNT doesn't convert (`Oil (kbbl)`), a unit of the wrong kind (`Gas (stb)`), and a rate column whose unit doesn't fit some of its rows (`Rate (stb/d)` with GRAT rows). The data manager says which column and what to give instead.

A study's models, deck and results are METRIC whatever its unit system; a grid imported in feet is converted too.

### From other software

- **Petrel.** The grid: export GRDECL or RESQML and import it (Bring your own geo model). Well tops: a table with well, surface, X, Y and Z (or TVDSS); a Z negative throughout is read as an elevation, TVDSS = −Z. Well paths: MD, X, Y and Z (or TVDSS) per well, or inclination and azimuth; Petrel's TVD column (from the KB) is then not used, and said. Logs: LAS 2.0 per well, with the depth unit in the curve header.
- **OFM, or a production spreadsheet.** One table: well, date, and oil, water, gas, water injected and gas injected (volumes per month or per day), with BHP if you have it, and producing days or hours if the wells were shut in part of the month. Units in the column names, or the study's.
- **Landmark.** EDM (Compass, WellPlan) gives wells and surveys; OpenWorks well picks and perforations are read as exported. Surveys and picks from two databases may disagree in depth: the data check measures each wellbore's survey against its own picks at their MD and says those more than 5 m apart (Volve's EDM sits about 30 m above its OpenWorks picks). `"tie_surveys_to_tops": true` in geo.json shifts each survey onto its picks, and says by how much. An export that holds other platforms' wells (Volve's perforations hold the A, B and C platforms') loads as exported once the study chooses its wells: `arsnt study wells <study> --only "15/9-F-*"`.
- **Lab reports.** Typed into the lab template, sheet by sheet, as the report gives them. A report with no composition (only Psat, GOR and Bo, as a development plan gives them) can't make a fluid model: the EOS needs a composition. An analogue's composition works with your Psat, GOR and Bo in the Info sheet: with no DL table, the measured separator GOR and Bo at Pb are tuning targets, and the analogue's light ends (N2 to C6) are recombined with its oil until the GOR matches. Volve's GOR of 159 sm3/sm3 came out at 81 on the template's demo oil as it is, and within tolerance recombined (light ends about twice), with Bo 1.53 against 1.5. The assumptions say by how much the composition was recombined: it is no longer the analogue's. Get the composition from the lab report, or take the fluid from a deck (From an existing deck).

### In the terminal, step by step

```bash
arsnt study init MyField --requirement "…" --start-date 2008-02-01 --end-date 2011-01-01
# put the files in the study's inbox, then until each modeler is ready:
arsnt data check MyField
arsnt data load MyField --complete
arsnt study build geo MyField --complete      # then fluid, well, res, and last the deck
arsnt study build deck MyField --complete
arsnt study run MyField
```

`--complete` finishes each task once its model is approved. To rebuild a model after you changed its data (load again first), reopen its task: `arsnt study task MyField geo reopen`. The tasks built on it wait for it again: res, the deck, and the well model, which is placed in geo's grid.

### Reading the refusals

The data manager answers a check with what each modeler still needs; the deck builder refuses what doesn't fit together. The common ones on real data:

| It says | What to do |
| --- | --- |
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

1. **Ingest:** the agent reads the files and lists any gaps, e.g. "No viscosity above Pb; extrapolate or provide data?" Answer it, or let it use the stated default.
2. **Build:** it builds the model. The fluid modeler characterises and tunes the EOS on its own and stops only if a match misses tolerance.
3. **Validate:** it runs its checks and fixes what it can. Anything it cannot fix comes back to you.
4. **Submit:** it writes the draft, generates the QC report, and moves the version to `qc_ready`. You get a message that it is waiting for review.

In the terminal, `arsnt study build <model> <study>` builds one model from the study's data; `--complete` also starts the study task and completes it once the model is approved. Res is built after geo, and the deck after all four. With `--from-proposal <id>` it builds an accepted review proposal instead (geo and res; see Reviewing a model). Each model has its own section below.

**Versions.** Every build creates a new version (v1, v2, …). To change an approved model, ask for a new version, or agree a proposal with the modeler in the review workbench (geo and res); approved versions never change.

**QC notebooks.** Every fluid, geo, res and well version gets a QC report that is a Jupyter notebook; the HTML you review is its export, and the findings (pass, warn, fail) are listed at the top and in the spoken summary. The res notebook checks what Flow sees on the grid: the SCAL end points and how SWOF and SGOF agree, region values against their tables, pore volume per region, the datum and contacts against the cells, and the aquifers' connections and size. To dig into a finding, ask the modeler to investigate (`arsnt fluid|geo|res|well investigate <version id> --purpose "..."`): it writes and runs an investigation notebook next to the report. A change to the model is always a new build.

Each report opens with a summary of every check (pass, warn, fail, worst first), then one section per topic with tables and interactive plots. Open the HTML in a browser (it's the registered report your approval is tied to), or the `.ipynb` in VS Code to re-run cells. The captures below are from real builds: the hello demo for fluid and res, and the test suite's synthetic fields for geo and well.

### Geo model

The geo modeler builds the static model: surfaces from the well tops, a layer-cake corner-point grid with layers per zone, and porosity, permeability and NTG from the LAS logs.

|  | Geo model |
| --- | --- |
| Input | Well tops (CSV or Excel), LAS logs, and geo.json: surfaces in order, layers per zone, the areal grid, optional curve and cut-off choices |
| Process | Krigs each surface through the tops (ordinary kriging with GSTools; inverse distance below 3 wells), keeps surfaces from crossing, splits each zone into its layers on vertical pillars, upscales the logs (read with lasio) to the well cells, and krigs PORO, PERM and NTG between the wells |
| In the deck | GRID section: COORD, ZCORN and ACTNUM, PORO, PERMX, PERMY, PERMZ and NTG; FAULTS and MULTFLT for a geo model read from an existing deck or imported from other software |

**Input files.** Formation tops (CSV or Excel: well, surface, x, y, TVD), LAS logs (TVD, or MD with deviation surveys), and a `geo.json` with the grid spec: surfaces in order, layers per zone, the areal grid (x0, y0, dx, dy, nx, ny), and optional curve and cut-off choices. Porosity is read from PHIE, PHIF (Equinor's effective porosity), PHIT, PORO, PHI or NPHI\_CORR, permeability from PERM, KLOGH, KH or PERMX, and shale volume from VSH, VCL or VSHALE. Each is looked for over all of a well's LAS files, so a well whose raw logs and interpretation are separate files has them; a well with none is named, with its files. Tops more than 3 cells outside the areal grid (areal.tops\_margin\_cells) don't shape its surfaces: the build leaves them out and names their wells in its assumptions. A surface can come from a depth horizon instead of the tops: geo.json "horizons" names, per surface, an OpenWorks horizon export the data manager filed (by its file name or the horizon's name), such as {"Hugin Fm. VOLVE Top": "Hugin\_Fm\_Top+ST10010ZC11\_Near\_190314\_adj2\_2760\_EasyDC+STAT+DEPTH.dat"}; the build says how far the horizon is from that surface's tops. A horizon in time is refused: it needs depth conversion first. Horizons, fault sticks and fault polygons are filed with their domain and CRS; the grid doesn't use faults yet. One export can hold several horizons (Volve's Seabed file holds the Seabed in depth, then the Hod horizon in time): the data manager lists each when it files the file; its file name takes the first horizon, and the horizon's own name, or {"file": "Seabed+VelBuild\_04\_08+PUB+DEPTH.dat", "horizon": "Seabed+VelBuild+04+08+depth\_2011"}, takes any of them. Without an OWC (no contacts in geo.json, or one set per EQLNUM), the build reports the pore volume and says there is no hydrocarbon pore volume.

**Describing the model.** In one or two sentences, say what you know and what you want, for example: "Corner-point grid from the tops, 4 layers per zone, 100 m cells."

**Terminal or Claude.** In the terminal you provide the tops, the logs and `geo.json`; with Claude, the geo modeler writes `geo.json` from your description, investigates its QC findings and discusses the model with you in the review workbench.

**In Claude**

```
> build the geo model for FieldA_WF
```

> Geo model FieldA\_WF\_Geo version 2 is waiting for your review: grid 10 by 10 by 5, hydrocarbon pore volume 32.0 million reservoir cubic metres. Its static view opens in ResInsight with arsnt results open --geo 4.

**In the terminal**

```
$ arsnt study build geo FieldA_WF
{
  "status": "qc_ready",
  "version_id": 4,
  …
  "spoken_summary": "Geo model FieldA_WF_Geo version 2 is waiting for your review: grid 10 by 10 by 5, hydrocarbon pore volume 32.0 million reservoir cubic metres. Static view for ResInsight: arsnt results open --geo 4."
}
```

**Reviewing the model**

Two steps: read the QC report, then go through the version with the geo modeler and decide in the review workbench.

**1. Read the QC report**

Every build writes its QC report; you open it, read the findings, and ask for an investigation if one needs a closer look.

**In Claude**

```
> show me the QC report of geo FieldA_WF_Geo version 2
```

> The report is at \~/opm-agents/data/files/qc/geo\_FieldA\_WF\_Geo\_v2/geo\_qc.html. All checks pass: the surfaces honour the tops (largest misfit −0.77 m at B, BaseRes), the model porosity, permeability and NTG match the upscaled logs at the wells, every layer has log data, and leaving one well out predicts its porosity with an RMSE of 0.027.

```
> investigate the model porosity against the logs per layer
```

> Investigation notebook created next to the report: 01\_model\_porosity\_against\_the\_logs\_per\_laye.ipynb. The modeler adds the analysis and runs it.

**In the terminal**

```
$ arsnt review list
3 waiting: geo FieldA_WF_Geo version 2; res FieldA_WF_Res version 2; well FieldA_WF_Wells version 2.
  geo   id=4    FieldA_WF_Geo v2  report: ~/opm-agents/data/files/qc/geo_FieldA_WF_Geo_v2/geo_qc.html
  res   id=4    FieldA_WF_Res v2  report: ~/opm-agents/data/files/qc/res_FieldA_WF_Res_v2/res_qc.html
  well  id=4    FieldA_WF_Wells v2  report: ~/opm-agents/data/files/qc/well_FieldA_WF_Wells_v2/well_qc.html

$ xdg-open $OPWS_QC/geo_FieldA_WF_Geo_v2/geo_qc.html

$ arsnt geo investigate 4 --purpose "model porosity against the logs per layer"
{
  "ok": true,
  …
  "spoken_summary": "Investigation notebook created: 01_model_porosity_against_the_logs_per_laye.ipynb. Add the analysis cells, then run it."
}
```

`arsnt study view FieldA_WF --open` opens the reports of the versions the study uses. The report is frozen once the version waits for review: `arsnt geo qc <id>` remakes it only for a draft.

The captures below show what the report holds:

**Geo: surfaces and well tops.** Gridded surfaces against the tops at each well, and zones pinched where surfaces were stopped from crossing.

![Geo QC report: surfaces and well tops](images/geo-qc-report-surfaces-and-well-tops.png)

**Geo: cell properties.** PORO, PERMX and NTG maps of the top, middle and bottom layers, wells marked; checks for clipped values and the model porosity against the logs.

![Geo QC report: PORO, PERMX and NTG layer maps](images/geo-qc-report-poro-permx-and-ntg-layer-maps.png)

**2. Discuss and decide in the workbench**

`arsnt geo review 4` opens geo version 4 in the review workbench (see Reviewing a model): look through the version yourself, pin comments on it and go back and forth with the geo modeler.

- **Views (tabs):** Surfaces, Layer map, Section (through a well or a cell), Well, At wells, Distributions, Poro-perm, QC findings, Diff.
- **A click pins a comment on:** a cell (i, j, k, 1-based as in the deck), a well, a layer or zone, a surface top, a QC finding.
- **Proposals and What-if:** layers per zone, Vsh cut-off, kv/kh, poro-perm, minimum thickness, curves, areal grid. A preview draws the difference map; an accepted proposal is built with `arsnt geo build --from-proposal <id>`.

A version built from an existing deck has no logs or tops: the workbench shows it on cell indices (layer maps, sections by layer, distributions).

**In Claude**

```
> review session on geo version 1
```

> Waiting for your comments on geo GEO\_REVIEW\_TEST version 1. Start the workbench in your terminal (arsnt geo review 1) and comment there: I answer each comment in its thread, preview any change before I propose it, and build only what you accept.

Then comment in the workbench. The modeler's replies, proposals and builds arrive in the threads while you watch.

**In the terminal**

```
$ arsnt geo review 1
Geo review workbench for geo version 1:
  http://127.0.0.1:46033/?version_id=1#token=…
The link holds this session's review token: comments are written as you (gugun). Keep it to yourself. Ctrl-C stops it.

$ arsnt review thread 1
#1 geo GEO_REVIEW_TEST v1 [cell 9,3,2 B PORO] question, addressed
  2026-11-26 21:13:55  gugun: Is B's layer 2 porosity from the logs or the kriging? It looks high.
  2026-11-26 21:13:55  geo modeler [message]: From the logs: the cell holds 0.216 and B's upscaled layer-2 value is the same; the 0.5 Vsh cut-off keeps a shaly interval. (views: well)
  2026-11-26 21:13:56  gugun [message]: Try a 0.4 cut-off, and give TopRes 4 layers.
  2026-11-26 21:13:57  geo modeler [proposal]: Proposal #1 on v1: layers [3, 2] -> [4, 2]; petro.vsh_cutoff 0.5 -> 0.4. as asked Expected: B layer 2 PORO about the same; more NTG contrast
  2026-11-26 21:13:58  gugun [accepted]: Proposal #1 accepted: build it.
  2026-11-26 21:14:02  geo modeler [built]: Built v2 from proposal #1 (qc_ready).
  2026-11-26 21:14:10  geo modeler [answer]: addressed: v2: Vsh 0.4, TopRes in 4 layers

$ arsnt review proposal show 2
Proposal 2 on geo GEO_REVIEW_TEST v2: built (built v3)
  changes: petro.kv_kh 0.1 -> 0.05
  why: kv/kh 0.05 from the core data
  threads: #2
```

The captures below come from the review test scenario (`testing/geo_review_loop.sh`).

**Geo: comments and a proposal.** The PORO layer map with the wells. On the right, comment #2 and its thread: the proposal (kv/kh 0.1 to 0.05) with its preview, accepted, built as v3 and answered.

![Geo review workbench: the step strip, the PORO layer map, and a comment thread with an accepted proposal](images/geo-review-workbench-the-step-strip-the-poro-layer-map-and-a-comment-thread-with.png)

**Geo: What-if.** The settings on the What-if tab and the preview of kv/kh 0.05 on v2: the PERMZ difference map, the numbers that change, the QC findings, and "Ask the geo agent to build this" below.

![Geo review workbench: What-if preview, PERMZ difference from v2](images/geo-review-workbench-what-if-preview-permz-difference-from-v2.png)

**Importing a grid made in other software**

When the geologists already have a model (Petrel, RMS, ResInsight, resqpy), import it instead of building one. The import makes a geo model version from the grid as it is: the geometry, active cells, faults and properties, and its region arrays.

| Format | Files |
| --- | --- |
| GRDECL | The grid export (SPECGRID, COORD, ZCORN, ACTNUM; FAULTS and MULTFLT if any) and the property files (PORO, PERMX, PERMY, PERMZ, NTG, EQLNUM, SATNUM, FIPNUM, ...), as Petrel or RMS export them |
| EGRID and INIT | A grid written by a simulator or ResInsight, with its INIT for the properties |
| RESQML 2.0.1 | The `.epc` and its `.h5`; needs the optional extra: `pip install 'arsnt[resqml]'` (resqpy) |

```bash
arsnt geo import FIELD_GRID.GRDECL FIELD_PROPS.GRDECL --name FieldA_Geo --units METRIC
```

- **Units.** Taken from the file (GRIDUNIT, MAPUNITS, the RESQML CRS) and converted to METRIC in a study, the units of its models (`--as METRIC` or `FIELD` outside a study). A file that doesn't say its units is refused until you give `--units METRES` or `FEET`.
- **Refused:** PORO or PERMX missing, negative depths, layers that go up, and editing keywords (EQUALS, COPY, MULTIPLY...): export the edited arrays instead. Keywords the grid doesn't use (a facies array, for one) are left out and named.
- **Filled in:** PERMY = PERMX and PERMZ = kv/kh × PERMX (`--kv-kh`, 0.1 by default) when the files don't have them, listed in the version's assumptions. `--minpv` and `--pinch` set MINPV and PINCH in the deck. Cells with no PORO or PERMX (NaN, or -9999 as Petrel and RMS write an undefined value) are made inactive, and the assumptions say how many.
- **The QC report** (`geo_import`): the grid (size, active cells, orientation, cell thicknesses, layers with no active cells), the property ranges, the faults and their multipliers, the wells' paths against the grid (`--surveys`, or the study's surveys: a well that misses the grid is named), the pore volume per layer, and the files with their sha256.
- **Then** the version is reviewed and approved like a built one, its static view opens in ResInsight (on a grid too big for the computer's memory, OPM Flow needing about 3 kB a cell, the view is skipped and the result says so), and the res, well and deck steps use it as they use a built grid: completions by MD are placed in its corner-point cells, and its region arrays can be the res model's (`{"from": "grid"}`, see Res model).

**In a study**, file the grid with the study's data (format `grid`), then `arsnt study build geo FieldA --import` imports the study's grid files (or the ones named after `--import`) converted to METRIC. With Claude: "use the grid from Petrel for the geo model"; the geo modeler imports it, tells you what the QC found, and offers the grid's region arrays to the res model.

### Fluid model

The fluid modeler builds the black-oil PVT tables from the lab report: it characterises and tunes a NeqSim EOS, then writes PVTO, PVDG, PVTW and DENSITY.

|  | Fluid model |
| --- | --- |
| Input | The PVT lab report workbook: composition, saturation pressure, separator test, and CCE, DL and viscosity when measured |
| Process | Characterises the fluid and tunes a NeqSim EOS to the lab data, then simulates the black-oil properties over the requested pressure range |
| In the deck | PROPS section: PVTO (live oil), PVDG (dry gas), PVTW (water) and DENSITY; the phases in RUNSPEC |

**Input files.** The lab data goes in one Excel workbook per sample, with fixed sheets (`arsnt fluid template lab.xlsx --example` writes it):

| Sheet | Contents | Required |
| --- | --- | --- |
| `Info` | Sample name, reservoir temperature, unit system, salinity (blank if the report doesn't give it: the water is then fresh water, listed in the model's assumptions), and whether pressures are absolute or gauge (pressure\_reference; gauge adds 1.01325 bar to every pressure in the workbook) | Yes |
| `Composition` | Component and mol %, as the lab report lists them: N2, CO2, H2S, C1–C6, then single carbon numbers (C7, C8, C9 …) with their MW and SG, and last the plus fraction (C7+ … C30+) with the lab's MW and SG. A single carbon number with no MW or SG in the report takes the generalized value (Katz–Firoozabadi), which is listed as an assumption; the plus fraction never does | Yes |
| `Saturation` | Measured saturation pressure | Yes |
| `Separator` | Stage pressures and temperatures, GOR, Bo at bubble point, API | Yes |
| `CCE` | Pressure, relative volume, Y-function | Recommended |
| `DL` | Pressure, Rs, Bo, oil density, Bg, gas gravity | Recommended |
| `Viscosity` | Pressure, oil viscosity | Recommended |

The agent tells you which recommended sheets are missing and what it will assume instead.

**No DL table.** A development plan often gives only Psat, the separator GOR and Bo at the bubble point, and the composition comes from an analogue. Put the GOR and Bo in the Info sheet (`measured_gor_sm3_sm3`, `measured_bo_fb`): with no DL, they are tuning targets beside Psat. If the GOR misses, the light ends (N2 to C6) are recombined with the same oil, as a lab recombines a sample at a GOR, and Psat is tuned again; if the GOR or Bo still misses, the equation of state is regressed to all three. The assumptions say how much gas was recombined, and the QC report lists GOR and Bo as tuning targets. A GOR out of reach is said, and the build stops for your decision. `--no-recombination` keeps the composition as given. The QC report warns when Psat needs a methane / heavy-fraction interaction coefficient beyond ±0.10: the composition likely doesn't fit the fluid.

**Describing the model.** In one or two sentences, say what you know and what you want, for example: "Black oil, METRIC, sample WELL-A1 DST-2, pressure range 50–400 bar, one PVT region."

**Terminal or Claude.** In the terminal you provide the lab report typed into the template and choose the options; with Claude, the fluid modeler chooses the options from your description, investigates its QC findings and answers your comments in its next version.

**In Claude**

```
> build the fluid model for FieldA_WF
```

> Fluid FieldA\_WF\_Oil version 2 is waiting for your review. Bubble point 132 bar, Rs 83, Bo 1.294; all checks within tolerance.

**In the terminal**

```
$ arsnt study build fluid FieldA_WF
{
  "status": "qc_ready",
  "version_id": 3,
  …
  "spoken_summary": "Fluid FieldA_WF_Oil version 2 is waiting for your review. Bubble point 132 bar, Rs 83, Bo 1.294; all checks within tolerance."
}
```

**Choosing options.** EOS type, volume shift, C7+ split method, pseudo-component count and viscosity model can be set per fluid model in your request; otherwise the config defaults apply.

**Reviewing the model**

Two steps: read the QC report, then comment and decide in the review workbench.

**1. Read the QC report**

**In Claude**

```
> show me the QC report of fluid FieldA_WF_Oil version 2
```

> The report is at \~/opm-agents/data/files/qc/fluid\_FieldA\_WF\_Oil\_v2/fluid\_qc.html. Overall pass: 14 checks pass, none warn or fail; 5 don't apply because the lab report has no CCE, DL or viscosity data.

**In the terminal**

```
$ xdg-open $OPWS_QC/fluid_FieldA_WF_Oil_v2/fluid_qc.html
$ arsnt fluid investigate 3 --purpose "..."
```

The report path is also in `arsnt review list` while the version waits for review (see Geo model above).

**Fluid: summary.** Tuning checks against the tolerances first (saturation pressure within 2% here), then every table check OPM depends on.

![Fluid QC report: summary and checks](images/fluid-qc-report-summary-and-checks.png)

**Fluid: lab experiments.** Phase envelope with reservoir and separator conditions, then CCE and differential liberation curves; with lab data, measured points and error tables sit on the same plots.

![Fluid QC report: phase envelope and lab experiments](images/fluid-qc-report-phase-envelope-and-lab-experiments.png)

**2. Comment and decide in the workbench**

`arsnt review open fluid 4` opens fluid version 4 in the review workbench (see Reviewing a model): its QC report, your comments on its findings, and the Decision box. The fluid modeler answers your comments in its next version: a fluid model has no threads, views or previews. You can also approve or reject in Claude or the terminal.

### Res model

The res modeler builds on the geo grid: relative permeability and capillary pressure per SATNUM, rock compressibility, contacts and initial pressure, regions and aquifers. It starts once the geo model is approved.

|  | Res model |
| --- | --- |
| Input | The approved geo grid; contacts (datum depth and pressure, OWC, GOC); SCAL as Corey parameters or the SCAL workbook; rock compressibility; regions; aquifers |
| Process | Builds the relative permeability and capillary pressure tables per rock type, assigns the region arrays to the cells and sets up the initial equilibrium and the aquifer connections |
| In the deck | PROPS: SWOF, SGOF and ROCK. REGIONS: SATNUM, EQLNUM and FIPNUM. SOLUTION: EQUIL with RSVD or PBVD, and the aquifers (AQUFETP or AQUCT with AQUANCON) |

**Input files.** In the same `geo.json`: `contacts` (datum depth and pressure, OWC, GOC; one set, or a list with one set per equilibration region, each with its eqlnum, numbered 1..n), and optionally `scal` (Corey parameters per rock type, with their source), `rock` (compressibility, reference pressure) and `regions` (SATNUM, EQLNUM, FIPNUM by zone or layer range, or {"from": "grid"} for an array an imported grid holds). Outside a study the res modeler takes a `res.json` with the same keys.

**SCAL workbook** (instead of `scal` in geo.json): `arsnt res template scal.xlsx` writes it, and `--example` fills in one Corey and one measured rock type. Fill in **Info** (unit system: METRIC with Pc in bar, or FIELD with Pc in psi), **RockTypes** (one row per SATNUM: name, method `corey` or `tables`, the source, and the Corey parameters; blanks take the defaults), and **SWOF** / **SGOF** (measured points for `tables` rock types; a blank Pcow or Pcog is taken as 0, no capillary transition, and the warning and the model's assumptions say so; an explicit 0 is taken as given). The data manager recognises it by its RockTypes sheet, and the res modeler uses it ahead of geo.json. It stops on errors that would break the tables (no unit system, SATNUMs not 1..n, saturation not increasing, kr outside 0–1, Swc + Sorw ≥ 1, a `tables` rock type without rows, a first krw or krg that isn't 0, an SGOF not starting at Sg 0, kr going the wrong way, and an oil kr that doesn't reach 0 at the last row: a test stopped before residual oil, where it asks for the end point, kro 0 at Sg = 1 − Swc − Sorg or Sw = 1 − Sorw, or a Corey rock type) and warns on the rest.

**Aquifers** (optional, `aquifers` in geo.json or res.json): Fetkovich (`ct`, `water_volume`, `productivity_index`) or Carter-Tracy (`ct`, `permeability`, `porosity`, `inner_radius`, `thickness`, `angle`), each with `connections` to grid faces, e.g. `{"face": "I-", "layers": "2-3"}` or `{"face": "J+", "zone": "Lower"}`. A face alone connects that whole edge of the grid. Units follow the deck (METRIC: sm3, sm3/day/bar, 1/bar, mD, m). Say where the numbers come from (`source`: material balance, analogue, history match). The res QC page lists them, and the run reports influx per aquifer (AAQR, AAQT, AAQP).

**Describing the model.** In one or two sentences, say what you know and what you want, for example: "Corey SCAL from the analogue core report, two rock types by zone, OWC 2150 m, datum 2100 m at 230 bar."

**Terminal or Claude.** In the terminal you provide the contacts, SCAL, rock and regions in `geo.json` or `res.json`, or the SCAL workbook; with Claude, the res modeler writes the spec from your description and data, previews a contact, SCAL or rock change and proposes it for you to accept.

**In Claude**

```
> build the res model for FieldA_WF
```

> Res model FieldA\_WF\_Res version 2 is waiting for your review: 1 saturation region, 1 equilibration region, datum 2000 m at 200 bar on geo FieldA\_WF\_Geo v1. The QC report flags 0 fail and 1 warn finding.

**In the terminal**

```
$ arsnt study build res FieldA_WF
{
  "status": "qc_ready",
  "version_id": 4,
  …
  "spoken_summary": "Res model FieldA_WF_Res version 2 is waiting for your review: 1 saturation region(s), 1 equilibration region(s), datum 2000 m at 200 bar on geo FieldA_WF_Geo v1. The QC notebook flags 0 fail and 1 warn finding(s) for the reviewer. The geo static view now shows its regions: arsnt results open --geo 2."
}
```

**Reviewing the model**

Two steps: read the QC report, then go through the version with the res modeler and decide in the review workbench.

**1. Read the QC report**

**In Claude**

```
> show me the QC report of res FieldA_WF_Res version 2
```

> The report is at \~/opm-agents/data/files/qc/res\_FieldA\_WF\_Res\_v2/res\_qc.html. Overall warn: 9 checks pass and 1 warns. The datum (2000 m) lies above the region's cells, which start at 2004 m. There are no aquifers in this model.

**In the terminal**

```
$ xdg-open $OPWS_QC/res_FieldA_WF_Res_v2/res_qc.html
$ arsnt res investigate 4 --purpose "..."
```

**Res: SCAL.** End points per SATNUM and the SWOF and SGOF curves; the report continues with regions, contacts and aquifers.

![Res QC report: summary and SCAL curves](images/res-qc-report-summary-and-scal-curves.png)

**2. Discuss and decide in the workbench**

`arsnt res review 4` opens res version 4 in the review workbench (see Reviewing a model): look through the curves, regions and contacts yourself, and try a contact or SCAL change before asking for it.

- **Views (tabs):** Rel perm, Cap pressure, Regions, Contacts, Contact section, Aquifers, QC findings, Diff.
- **A click pins a comment on:** a SATNUM curve at a saturation, an EQLNUM contact (OWC, GOC, datum), a cell, an aquifer, a QC finding.
- **Proposals and What-if:** contacts per EQLNUM, Corey SCAL per SATNUM, rock compressibility, regions, aquifers. A preview runs no simulation and shows the curves and contacts over the version's; an accepted proposal is built with `arsnt res build --from-proposal <id>`.

**In Claude**

```
> review session on res version 1
```

> Waiting for your comments on res GEO\_REVIEW\_RES version 1. Start the workbench in your terminal (arsnt res review 1). A contact, SCAL or rock change gets a preview first (under a second, no Flow run), then a proposal for you to accept.

**In the terminal**

```
$ arsnt res review 1
Res review workbench for res version 1:
  http://127.0.0.1:44851/?version_id=1#token=…
The link holds this session's review token: comments are written as you (gugun). Keep it to yourself. Ctrl-C stops it.

$ arsnt review thread 3
#3 res GEO_REVIEW_RES v1 [EQLNUM 1 OWC] question, addressed
  2026-11-26 21:14:18  gugun: OWC 2100 looks deep: the RFT says about 2060
  2026-11-26 21:14:19  res modeler [message]: The RFT fits 2060; the oil pore volume drops by the amount shown. (views: contacts)
  2026-11-26 21:14:19  res modeler [proposal]: Proposal #3 on v1: contacts.owc_depth 2100.0 -> 2060. RFT pressure gradients
  2026-11-26 21:14:20  gugun [accepted]: Proposal #3 accepted: build it.
  2026-11-26 21:14:24  res modeler [built]: Built v2 from proposal #3 (qc_ready).
  2026-11-26 21:14:24  res modeler [answer]: addressed: v2: OWC 2060

$ arsnt review proposal show 4
Proposal 4 on res GEO_REVIEW_RES v2: built (built v3)
  changes: scal.2.nw 3 -> 2.5
  why: SCAL lab: nw 2.5 for SATNUM 2
  threads: #4
```

**Res: What-if on a contact.** Preview #3 moves the OWC from 2100 to 2060 m: cell depths per EQLNUM with the datum and contacts (v1's in grey), and the pore volume that moves from oil to water. On the right, the SCAL proposal #4, accepted and built as v3.

![Res review workbench: What-if preview of an OWC change, and a SCAL proposal thread](images/res-review-workbench-what-if-preview-of-an-owc-change-and-a-scal-proposal-thread.png)

### Well model

The well modeler builds the wells: trajectories from the surveys, perforations, production and injection history, and the prediction controls.

|  | Well model |
| --- | --- |
| Input | The well table (name, type, phase, position), deviation surveys, perforations, production and injection history, and prediction controls |
| Process | Builds each trajectory from its survey, finds the grid cells each perforation crosses, turns the history into monthly rates and the controls into prediction events |
| In the deck | SCHEDULE section: WELSPECS and COMPDAT; WCONHIST and WCONINJH for the history; WCONPROD and WCONINJE for the prediction; DATES for each report step |

**Input files.** Well table (name, x, y; type, phase and group for the wells that are completed: PRODUCER or INJECTOR, and OIL, WATER, GAS or LIQ. A wellhead list is enough for wells that only have logs: they stay out of the deck). A well name longer than 8 characters, the deck's limit (15/9-F-12), gets a deck name without its block prefix and spaces (F-12, F-15D; cut and numbered if still too long or taken): the build lists them, the study keeps its own names, and the history match reads the study's history under the deck names, deviation surveys (x, y and TVDSS; or MD, inclination and azimuth, which start at the wellhead and need the well's KB, the rig floor above sea level, in the well table to give TVDSS), perforation records, production and injection history (one row per well per date, daily or monthly; the Volve daily production workbook works as it is). An injector that took both water and gas (WAG) keeps both: each phase is its own injection event in the deck, and prediction controls.

**Describing the model.** In one or two sentences, say what you know and what you want, for example: "History 2015–2025 for 6 producers and 2 water injectors; producers on BHP limit 120 bar in prediction."

**Terminal or Claude.** In the terminal you provide the well, survey, perforation, history and control tables; with Claude, the well modeler builds from your description, answers from the well data in review, and sends a change to the wells to the data manager as a data request.

**In Claude**

```
> build the well model for FieldA_WF
```

> Well model FieldA\_WF\_Wells version 2 is waiting for your review: 2 wells, 2 perforation records, no monthly history rows. The QC report flags 0 fail and 1 warn finding.

**In the terminal**

```
$ arsnt study build well FieldA_WF
{
  "status": "qc_ready",
  "version_id": 4,
  …
  "spoken_summary": "Well model FieldA_WF_Wells version 2 is waiting for your review: 2 wells, 2 perforation records, 0 monthly history rows. The QC notebook flags 0 fail and 1 warn finding(s) for the reviewer."
}
```

**Reviewing the model**

Two steps: read the QC report, then go through the version with the well modeler and decide in the review workbench.

**1. Read the QC report**

**In Claude**

```
> show me the QC report of well FieldA_WF_Wells version 2
```

> The report is at \~/opm-agents/data/files/qc/well\_FieldA\_WF\_Wells\_v2/well\_qc.html. Overall warn: 10 checks pass and 1 warns. 2 % of P1's perforations fall outside the grid's layers. The well heads agree with the surveys, both wells are inside the grid, and every flowing well has an open perforation.

**In the terminal**

```
$ xdg-open $OPWS_QC/well_FieldA_WF_Wells_v2/well_qc.html
$ arsnt well investigate 4 --purpose "..."
```

**Well: wells and trajectories.** Heads against surveys, wells inside the grid, dogleg and station spacing, and a plan view over the top layer's porosity.

![Well QC report: summary, wells and trajectories](images/well-qc-report-summary-wells-and-trajectories.png)

**Well: history.** The volume the deck will apply against the measured volume per well and phase, missing months, spikes and missing BHP (a warning here: the injector has no BHP).

![Well QC report: history the deck applies vs measured](images/well-qc-report-history-the-deck-applies-vs-measured.png)

**2. Discuss and decide in the workbench**

`arsnt well review 4` opens well version 4 in the review workbench (see Reviewing a model): look through the paths, perforated cells and history yourself and pin comments on them.

- **Views (tabs):** Plan, Well path, Perforated cells, History, Cumulative, Schedule, QC findings, Diff.
- **A click pins a comment on:** a well, a depth along it, a perforation (with its cells), a month of history, a QC finding.
- **No proposals or What-if:** a well change is an edit to its data, so the modeler raises a data request with the data manager instead.

A version built from an existing deck has no surveys: the workbench shows the schedule and history.

**In Claude**

```
> review session on well version 1
```

> Waiting for your comments on well GEO\_REVIEW\_WELLS version 1. Start the workbench in your terminal (arsnt well review 1). I answer from the well data and the cells it opens; a change to the wells goes to the data manager as a data request.

**In the terminal**

```
$ arsnt well review 1
Well review workbench for well version 1:
  http://127.0.0.1:46405/?version_id=1#token=…
The link holds this session's review token: comments are written as you (gugun). Keep it to yourself. Ctrl-C stops it.

$ arsnt review thread 5
#5 well GEO_REVIEW_WELLS v1 [P1 perforation 1] question, wontfix
  2026-11-26 21:14:35  gugun: Is P1 perforated into the MidRes too?
  2026-11-26 21:14:35  well modeler [message]: P1 is open in layers [1, 2, 3]; MidRes starts at layer 4. (views: perforated_cells)
  2026-11-26 21:14:35  well modeler [answer]: wontfix: as built: no change needed
```

**Well: perforated cells.** Each well's open layers, sized by perforated length and coloured by PERMX. On the right, comment #5 on P1's perforation and the modeler's answer from its cells.

![Well review workbench: perforated cells, and a thread on P1's perforation](images/well-review-workbench-perforated-cells-and-a-thread-on-p1-s-perforation.png)

### Reviewing a model

You review any version, fluid included, in the review workbench, a local web page, or from Claude or the terminal. Approval is final for that version; rejection sends the modeler back with your comment. What each workbench shows is in its model's section above.

**The review workbench**

The workbench is a page on your own machine where you look at a version, pin comments on the exact place they are about, talk them through with the modeler, and approve or reject. One command opens it for any model:

```bash
arsnt review open geo 4      # or fluid, res, well
arsnt geo review 4           # the same, one command per model
```

It serves the version on 127.0.0.1 only and opens your browser at a link that carries a session token; `--no-open` prints the link instead (for the Claude desktop browser pane). Every write needs that token, so keep the link to yourself. Ctrl-C stops it.

- **Follow the steps:** a strip at the top shows 1 QC report, 2 Discuss, 3 Decide for this version: the QC result, what is open and whose turn it is, and whether you can decide. Click a step to go there. The workbench opens on the QC report tab: the findings (click one to pin a comment on it) and the full report below them.
- **Look:** tabs with the version's views (listed in each model's section). A click on a picture selects what you clicked, a cell, a well, a curve or a contact, and shows the model's values there.
- **Comment:** write in the Comment box. The comment keeps what you clicked (its anchor) and the view you were on, so the modeler sees exactly what you saw. Pins mark commented places on the maps.
- **Talk it through:** each comment is a thread. The modeler replies there, often with views you can open with one click; you reply, or write in an answered thread to reopen it. Each thread says whose turn it is. Fluid has no threads: the fluid modeler answers your comments in its next version.
- **New versions:** the version picker says where each version came from (for example "v2 · from proposal #1 on v1"). When the modeler builds a new version while the page is open, a bar offers to open it. A later version's QC report tab starts with what changed: the spec changes, QC findings fixed, still there or new, and the comments it answers.
- **Decide:** while the version waits for review, a Decision box takes approve or reject (see Deciding in the workbench below).

Agents can't start the workbench without asking you (`arsnt setup` puts these commands under "ask"). A workbench an agent started has no terminal, so it can't approve or reject: it shows the `arsnt review` commands instead.

**A review session**

Ask the modeler in Claude Code for a "review session on geo version 4" (or res, or well): it waits for you and wakes on each comment, and the workbench shows it as listening.

![a review session · 7 steps between you and the modeler](images/a-review-session-7-steps-between-you-and-the-modeler.png)

A rejected proposal comes back to step 4 with your reason; a well change goes to the data manager instead of steps 4 to 6. End session on the workbench releases the modeler.

**Changes, previews and the diff** (proposals and What-if for geo and res; the diff for all three)

- **Proposals.** When a thread calls for a change, the modeler posts a proposal in it: the spec changes (for example `petro.vsh_cutoff 0.5 -> 0.4` or `scal.2.nw 3 -> 2.5`), why, what it should change, and usually a preview. Accept it, or reject it with a reason, on its card; in the terminal `arsnt review proposal show|accept|reject <id>` (accept asks you to type `accept`).
- **Building from a proposal.** Only an accepted proposal is built: `arsnt geo build --from-proposal <id>` or `arsnt res build --from-proposal <id>`, in a study `arsnt study build geo|res <study> --from-proposal <id>`. The new version uses the same data as the one it changes, names the proposal in its assumptions, and the modeler answers the threads with it.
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

**The Decision box.** A workbench started from a terminal, here on geo v3: type GEO\_REVIEW\_TEST v3 to confirm, and write a comment to reject.

![Geo review workbench started from a terminal, on v3: the step strip at Decide, the QC report tab with what changed from v2, and the Decision box](images/geo-review-workbench-started-from-a-terminal-on-v3-the-step-strip-at-decide-the.png)

**Without the workbench.** The same review works in Claude or the terminal:

**In Claude** (your review session)

```
> what is waiting for my review?
```

> 1 waiting: fluid FieldA\_WF\_Oil version 2. QC report: \~/opm-agents/data/files/qc/fluid\_FieldA\_WF\_Oil\_v2/fluid\_qc.html

```
> approve fluid FieldA_WF_Oil version 2: Psat within tolerance
```

> Claude Code asks you to allow the approval; say yes. Then: Approved fluid FieldA\_WF\_Oil version 2.

**In the terminal**

```
$ arsnt review list
1 waiting: fluid FieldA_WF_Oil version 2.
  fluid id=3    FieldA_WF_Oil v2  report: ~/opm-agents/data/files/qc/fluid_FieldA_WF_Oil_v2/fluid_qc.html

$ arsnt review approve fluid 3 --comment 'Psat within tolerance'
approve: fluid FieldA_WF_Oil v2 (QC report 2026-11-26 04:39:22, ~/opm-agents/data/files/qc/fluid_FieldA_WF_Oil_v2/fluid_qc.html)
Type 'approve' to confirm: approve
Approved fluid FieldA_WF_Oil version 2.
```

What to check in each report, and how to reject:

1. **List what is waiting:** ask "What's pending review?" (`list_pending_reviews`).
2. **Open the QC report** (`get_qc_report`). Check:
   - **Fluid:** lab points against model curves for CCE, DL and viscosity with error tables; the phase envelope; the black-oil tables checked for what OPM needs; tuning errors against tolerance.
   - **Geo:** surfaces against the tops; each well's model cell against its upscaled logs; layer maps and sections; distributions and poro-perm against the logs; pore volume per zone.
   - **Res:** relative permeability curves and end points per SATNUM; contacts and datum; rock; regions.
   - **Well:** well paths and perforated cells on the grid; the volume the deck applies against the measured volume (downtime shows here); missing months and spikes; the schedule.
3. **Decide.**
   - Approve: "Approve fluid FieldA\_Oil v3." The version becomes usable by decks.
   - Reject: "Reject geo FieldA\_Base v2: OWC should be 2165 m." A comment is required. Ask the modeler for a new version that addresses it.

Your approval is tied to the exact QC report you reviewed. If the agent revises the model, it produces a new report and needs a new approval.

**Comments instead of a verdict.** To ask for changes item by item without rejecting: `arsnt review comment geo 12 "PERMX too high in layer 3" --item "PERMX L3"`. The modeler answers each comment with the version that addresses it, or explains why not; `arsnt review feedback --all` lists comments and answers. In the review workbench a comment is pinned where you clicked and becomes a thread; in the terminal, `arsnt review thread <id>` shows a thread and `--reply "..."` writes in it.

## Building a simulation deck

Describe the study you want; the deck builder picks the approved models, asks for anything missing, and returns a validated deck.

**In Claude**

```
> build the deck for FieldA_WF
```

> Deck FieldA\_WF is built and passed the OPM parser. It initialises with oil in place 20,539,276 SM3, gas 1,629,177,856 SM3, water 6,163,013 SM3 and an average pressure of 202.6 bar. Before the full run, you accept the initial state: arsnt review accept-init 3.

**What happens**

1. The requirement becomes a spec: model versions (latest approved unless you name one), dates, report steps, summary vectors, solver settings.
2. The agent converts completions to grid cells, writes include files and renders the deck.
3. It runs the cross-model checks and the OPM parser; a failed check stops it with the reason.
4. The deck is stored with status `validated`, naming the exact model versions it used.

**In the terminal**

```
$ arsnt study build deck FieldA_WF
{
  "ok": true,
  "deck_id": 3,
  "status": "validated",
  "init_review": "waiting",
  …
  "spoken_summary": "Deck FieldA_WF is built and passed the OPM parser. Deck FieldA_WF initialises: oil in place 20,539,276 SM3, gas 1,629,177,856 SM3, water 6,163,013 SM3, average pressure 202.6 BARSA. Open it in ResInsight with: arsnt results open --deck 3 --init. Before the full run, a person accepts the initial state: arsnt review accept-init 3."
}
```

To pin specific versions, name them: "use fluid v3, geo v7, res v4, well v2". A deck cannot use a model that is not approved, and the res version must be the one built on that geo version.

## Running simulations and results

The run agent starts OPM Flow in the background, reports progress, and stores summary vectors so you can query and compare runs.

**In Claude**

In your review session, accept the initial state first (below):

```
> accept the initial state of deck 3
```

> Claude Code asks you to allow it; say yes. Then: Initial state of deck 3 accepted: it can run.

Then, in the workspace session:

```
> run deck FieldA_WF
> how is the run doing?
```

> The run finished at report step 79 of 80, 1 October 2045, in 4 seconds. At the end: oil rate 300 sm3/d, field pressure 190 bar, water cut 3.4e-05.

**In the terminal**

```
$ arsnt review accept-init 3
Initial state of deck 3 (FieldA_WF):
  oil in place 20,539,276 SM3, gas 1,629,177,856 SM3, water 6,163,013 SM3, average pressure 202.6 BARSA
  [pass] water below the OWC (EQLNUM 1): 0 cells below 2100, all at the table's maximum Sw
  look at it in 3D: arsnt results open --deck 3 --init
Type 'accept' to confirm: accept
Initial state of deck 3 accepted: it can run.

$ arsnt run --deck FieldA_WF
running FieldA_WF in ~/opm-agents/data/files/runs/FieldA_WF_deck3 (log: ~/opm-agents/data/files/runs/FieldA_WF_deck3/run.log)
running, report step 79/80, 01-Oct-2045, 98.7% of simulated time, 2s elapsed, about 0s left
finished, report step 79/80, 01-Oct-2045, 100.0% of simulated time, 4s elapsed
```

**Accept the initial state first.** A deck runs in full only after you accept its initial state, the initialisation view made by every deck build. Look at it (`arsnt results open --deck <id> --init`), then type `accept` at `arsnt review accept-init <id>`. It shows the fluids in place, the average pressure and the contact checks first. If something is wrong, run `arsnt review reject-init <id> --to res --comment "..."`; the comment goes to that model's review feedback. Agents can't accept. With auto-approve on, a deck whose checks all pass is accepted for you. `arsnt review list` and `arsnt doctor` show decks waiting.

**What you see.** Norne's initialisation view in ResInsight (`arsnt results open --deck 1 --init`): one time step (06 Nov 1997), oil saturation at time zero in the 3D view, the cell count and statistics in the info box, and the other initial results (PRESSURE, RS, SGAS, SOIL ...) under Result Property in the property editor.

![ResInsight: Norne's initialisation view at time zero, oil saturation](images/resinsight-norne-s-initialisation-view-at-time-zero-oil-saturation.png)

- **Run:** "Run deck FieldA\_WF20." You get a run id; up to `max_parallel` runs go at once.
- **Check progress:** "Status of run 12?" shows running, done or failed, with the end of the OPM log.
- **Query results:** "Plot FOPR and FWCT for runs 12 and 13" or "WBHP for P-03 in run 12."
- **Trace a result:** every run points to its deck, and every deck to its fluid, geo, res and well versions and their source files.

**Watching a run.** Long runs take minutes, so check that Flow is moving, not just wait. Ask the run agent "How is run 3 doing?" for the report step, simulated date, percent done and time left, or follow it live in a terminal:

```bash
arsnt runs watch 3
```

It prints a line per report step, such as `running, report step 188/247, 03-Jul-2004, 73.4% of simulated time, 4m00s elapsed, about 1m27s left`. It warns after 2 minutes with no new log output, and stops with the last log lines if Flow exits without finishing; Ctrl-C stops watching, not the run. `arsnt run` and `arsnt import verify` show the same progress as they run, and `arsnt runs watch <folder>` follows any run folder, such as an import's `run_rebuilt`. The full log is `run.log` in the run folder.

**Looking at results in ResInsight.** Ask the results viewer ("open run 3 in ResInsight", "show the SPE9 deck at time zero"), or run it yourself. arsnt finds ResInsight on PATH, in `/opt/ResInsight` or in `~/.local/opt/ResInsight`, or at `[viewer] resinsight_bin`; it needs a desktop session.

| To see | Command | What it is |
| --- | --- | --- |
| A run | `arsnt results open --run 3` (or `--study FieldA_WF`, `--case <EGRID or run folder>`) | the run's grid and restart steps |
| A geo model (static) | `arsnt results open --geo <version id>` | the grid and PORO, PERMX/Y/Z, NTG, PORV, DEPTH, and the region arrays once a res model is on it; made by an OPM Flow dry run after every geo or res build |
| A deck at time zero | `arsnt results open --deck <id> --init` (`arsnt deck init <id>` makes it again and prints the checks) | the dynamic model initialised: PRESSURE, SWAT, SGAS, RS/RV and the fluids in place per FIPNUM region, from one 1e-4 day step without wells; made after every deck build |

The deck build reports the fluids in place (oil, gas, water, average pressure) and checks the contacts: below the OWC only water, below the GOC no free gas. Neither view is a run: nothing is written to `runs`.

**Summary plots.** `arsnt results open --run 1` loads the run's summary vectors beside the grid. For a quick plot of a well against its history, ResInsight's own option makes one: `resinsight --summaryplot -h "WWPR:B-3H" <run folder>/NORNE_HM.SMSPEC` (`-h` adds the history vector). Below, Norne's B-3H: the simulated water (line) rises in 2001 to about 4,000 sm3/d while the history (crosses) stays low until 2003, the early water the HM report flags.

![ResInsight summary plot: Norne well B-3H water production rate, simulated against history](images/resinsight-summary-plot-norne-well-b-3h-water-production-rate-simulated-against.png)

**A result at a time step.** A run opens on its first time step and the oil saturation. Pick another result under Result Property in the property editor (SWAT, PRESSURE ...) and move the time slider in the toolbar, or press its last-step button. Below, Norne's water saturation at the end of history (time step 64 of 64, 10 Oct 2006): water (red) has swept the north end and the eastern segment.

![ResInsight: Norne water saturation at the end of history, 10 Oct 2006](images/resinsight-norne-water-saturation-at-the-end-of-history-10-oct-2006.png)

**Release Flow only.** Runs always use `[paths] flow_bin`, which must be a release build: a Debug build is many times slower, and `arsnt` refuses a config whose `flow_bin` points at it. The Debug build is only for debugging, below.

**Debugging OPM on a deck**

Ask "Debug deck FieldA\_WF20, stop at parse". The run agent copies the deck to a debug folder, writes a VS Code launch configuration for your Debug OPM build, and opens VS Code on your OPM source. Press F5 to start; the debugger stops where you asked.

| Stop point | Where it stops |
| --- | --- |
| `parse` | Keyword parsing of the deck |
| `state` | Building grid, properties and PVT from the deck |
| `schedule` | Processing the SCHEDULE section |
| `custom` | Any function or `file:line` you name |

You need OPM built from source with debug symbols, VS Code with the C/C++ extension, and gdb. Set `opm_source_root`, `opm_debug_flow` and `vscode_bin` in `arsnt.toml`. The agent must run on the same machine as VS Code.

## History matching

The history matcher compares a finished run with the measured history and proposes parameter changes; it never edits a model. You accept or reject its proposal, the modelers build the new versions, and a confirming run closes the match. The forecast from the matched deck is the next section, Prediction.

**In Claude**

```
> how well does run 1 of Norne match the history?
```

> Run 1 against the deck history: misfit 47.39 over 7,899 monthly values. The worst is water: D-1CH produces 545 % too much cumulative water, B-3H 57 % and E-3AH 507 %.

```
> set up a history match SYN on deck 1: PERMX in layer 1 x0.25 to 4, Corey nw 1.5 to 4, run 2 as the truth
```

> History match SYN on deck 1: 2 parameters: kx\_L1, PERMX x 0.25–4 (log) in layer 1, start 1; nw, Corey nw 1.5–4 in SATNUM 1, start 2. Observations: run 2 as the truth. σ: oil 10 % (floor 1), water 10 % (floor 1), BHP 5.

It waits for your yes before it runs anything. Then:

```
> run the search and make a proposal
```

> Proposal 1 for SYN: misfit 0 (base 1.2). geo: PERMX and PERMY x 0.5 in layer 1. res: Corey nw 3 in SATNUM 1 (was 2). Review it with arsnt review hm show 1.

The misfit example is Norne's base run; the setup and proposal are the hello box with a known answer.

**What happens**

1. **Misfit.** The agent reads the observations (the study's production, or the deck's history vectors), gives the total misfit and the worst wells in words ("water in P2 arrives 14 months early"), and on request the HM report notebook.
2. **Setup.** It lists what parameters can act on (`hm_targets`), proposes ranges with reasons, and reads the setup back. Nothing runs until you say yes. Ranges are yours; it never widens one.
3. **Base case and sensitivity.** Variant decks run in parallel in Flow (within `[hm]` in `arsnt.toml`); you get the ranking of parameters and the ones with no effect. Jobs can be stopped and continue where they stopped.
4. **Search and proposal.** The optimiser searches from the best case; the proposal rounds values to what a modeler types and is run as its own case.
5. **Your decision.** `arsnt review hm show <id>`, then `arsnt review hm accept <id>` (raises a request to each parameter's owner, for example "geo: PERMX x 0.6 in zone Lower") or `reject` with a comment.
6. **Confirmation.** The modelers build new versions, you approve them, the deck is rebuilt and run, and `arsnt hm confirm` checks the run equals the proposal. The study's optional `match` task completes only then.

**In the terminal**

```
$ arsnt hm misfit 1 --objective sigma.json --terms 3
Run 1 against deck history: misfit 47.39 over 7899 points. D-1CH: cumulative water +545 % (misfit 1547.0); B-3H: cumulative water +57 % (misfit 678.9); E-3AH: cumulative water +507 % (misfit 320.1).

$ arsnt hm setup SYN --deck 1 --params params.json --source run --truth-run 2
History match SYN (revision 1) on deck 1: 2 parameter(s): kx_L1: permx x 0.25-4 log in layers 1 (start 1); nw: corey nw 1.5-4 lin in SATNUM 1 (start 2). Observations: run 2 as the truth. σ: oil 10% (floor 1), water 10% (floor 1), BHP 5.

$ arsnt hm optimise SYN --start start --budget-runs 100
job 1: least squares, up to 100 case(s), 4 at a time
  …
Job 1 (optimise) is done: 18 of 18 case(s) done, 0 running, 0 failed; best misfit 3.04e-11 (case 15).

$ arsnt hm propose SYN
Proposal 1 for SYN: misfit 0 (base 1.2). geo: PERMX and PERMY x 0.5 in layers 1. res: Corey nw 3 in SATNUM 1 (was 2). The engineer reviews it with: arsnt review hm show 1.

$ arsnt review hm accept 1
Proposal 1 accepted.

$ arsnt hm confirm 1 --run 3
Proposal 1 confirmed: run 3 equals case 18 on 720 monthly values (largest difference 0.0e+00).
```

**In a study.** With production history in the study, the match is the study's optional `match` task, and the history matcher reads the study's production (source `data_production`; `auto` picks it). The steps after the run:

1. Ask "how well does the run match the history?": the misfit and the HM report (`arsnt hm misfit <run id> --study FieldA_WF`).
2. Setup, base case, sensitivity, search and proposal, as above.
3. *You* accept (`arsnt review hm accept <id>`): one request to each parameter's owner. The match task waits, and the owners' tasks (here geo and res) are ready again.
4. Each owner builds a new version with the proposal's values; *you* review and approve it, and the owner resolves its request.
5. The deck is rebuilt from the approved models (`arsnt study build deck FieldA_WF`); *you* accept its initial state, and it runs.
6. `arsnt hm confirm <id> --run <run id>` checks that this run equals the proposal; only then does the match task complete.

Other steps: arsnt hm report, hm targets, hm base, hm sensitivity, hm status and hm stop.

Run `arsnt hm <command> -h` for each command's options.

### What the HM report shows

The HM report is a notebook exported to HTML, like the QC reports. These pictures come from real runs: Norne's base run against its own 1997–2006 history (`arsnt hm report 1`), its sensitivity (`arsnt hm match-report NORNE_HM`), and the search on the hello box.

**Findings.** The total misfit (Norne: 47.4 over 7,899 monthly values) and the worst terms in words: cumulative water far too high in D-1CH (+545 %), B-3H (+57 %) and E-3AH (+507 %), and water arriving early in 16 producers.

![HM report on Norne: total misfit and findings](images/hm-report-on-norne-total-misfit-and-findings.png)

**Misfit per well.** Bars stack each well's misfit by quantity. The map puts it at the well positions (grid i, j), so a region that is off shows as a cluster. On Norne it is nearly all water, and D-1CH stands out.

![HM report on Norne: misfit per well by quantity, and at the well positions](images/hm-report-on-norne-misfit-per-well-by-quantity-and-at-the-well-positions.png)

**A well, observed against simulated.** Circles are the history, the line is the run, and the grey band is ±σ. The dashed line marks simulated water breakthrough and the dotted line the observed one: B-3H's water arrives 7 months early. The oil panel says in how many months Flow was given the oil rate (ORAT, not counted) and in how many it is matched (RESV).

![HM report on Norne: well B-3H, observed against simulated oil, water and gas](images/hm-report-on-norne-well-b-3h-observed-against-simulated-oil-water-and-gas.png)

**Field.** Cumulative oil, water, gas and injection, observed against simulated over the same months. Norne's simulated water ends about 45 % above the observed.

![HM report on Norne: field cumulatives, observed against simulated](images/hm-report-on-norne-field-cumulatives-observed-against-simulated.png)

**Parameters and sensitivity.** In the match report: the parameters with their ranges and the best case's values (flagged at a bound), the tornado (each parameter at its low and high end against the base) and the ranking. Opening fault E\_01 lowers the misfit most (−6.6); Garn and fault BC have no effect.

![Match report on Norne: parameters, sensitivity tornado and ranking](images/match-report-on-norne-parameters-sensitivity-tornado-and-ranking.png)

**Base and best case in ResInsight.** The same B-3H well, as a ResInsight summary plot of the base run (NORNE\_HM) and the best sensitivity case (fault E\_01 opened, rerun with its grid output kept). Opening E\_01 cuts B-3H's early water from about 4,000 to about 1,000 sm3/d in 2001–02, much closer to the history (crosses); the later water barely changes.

![ResInsight summary plot: B-3H water rate, base run against fault E_01 opened, with the history](images/resinsight-summary-plot-b-3h-water-rate-base-run-against-fault-e-01-opened-with.png)

**Search.** After `hm optimise`: the misfit per evaluation and every case evaluated, best first. On hello the search finds PERMX ×0.5 and Corey nw 3 in 6 evaluations (18 cases).

![Match report on hello: parameters, cases evaluated and the search's convergence](images/match-report-on-hello-parameters-cases-evaluated-and-the-search-s-convergence.png)

## Prediction

Put the future well controls in the study inbox (a controls table: well, date, control mode, rate, BHP limit; see Preparing model inputs). The well modeler turns them into prediction events after the history, and the deck runs on to the study's end date. Ask "run the forecast for FieldA\_WF" or `arsnt study run FieldA_WF`, then "show the forecast in ResInsight". A forecast has no separate approval step yet: check that the run reaches the study's end date and that the well controls were applied (warnings in `run.log`).

After a match, the forecast is the run of the matched deck (step 5 of In a study, under History matching). To check that the controls took over, look at the rates at the first prediction date: the producers and injectors switch from the history's rates to the planned ones (the summary plots of `arsnt results open --run <id>`).

**The end of the study.** The results viewer opens the run and completes the study's last task; `arsnt study status FieldA_WF` then says "Study FieldA\_WF is complete."

**In Claude**

```
> run the forecast for FieldA_WF
```

> Run 1 finished and stored. It ran to 1 October 2045; at the end: oil rate 300 sm3/d, field pressure 190 bar, water cut 3.4e-05.

**In the terminal**

```
$ arsnt study run FieldA_WF
run 1 started (deck 2); follow it with `arsnt runs watch 1`
Run 1 finished and stored; the run task is done. Stored 38 vectors for run 1. At the end: FOPR 300, FPR 190, FWCT 3.42e-05.

$ arsnt runs watch --once
run 1 of deck FieldA_WF (stored), log ~/opm-agents/data/files/runs/run1_FieldA_WF/run.log
finished, report step 79/80, 01-Oct-2045, 100.0% of simulated time, 2s elapsed
```

## Forecast scenarios

A forecast scenario is one forecast case of a study: the same reservoir, run on to a later end date, with the wells as they are or with new wells and new controls. Scenarios start from the study's base: the confirmed history match if the study has one, else the study's run. Make as many as you like, run them, and compare them in one report.

**What a scenario may change.** Only the forecast period, after the end of the history. Without a data folder, the scenario runs the base wells on to its end date under their prediction controls. A data folder (CSV or Excel tables, as in Preparing model inputs) may hold:

- new wells: a well table (name, x, y, type, phase, group), and their perforations, by measured depth with a deviation survey or by grid cells (i, j, k1, k2) without one;
- new controls from a date on, for any well (well\_name, date, control, rate, bhp): for a base well they replace its prediction controls from that date.

A scenario that would change a base well, its trajectory or completions, the group tree, or anything up to the end of the history is refused, with what it changes. The fluid, geo and res models are the base's: a scenario never changes the reservoir.

**Your decisions.** The scenario's wells are a new well model version (TROLL\_WEST\_Wells\_injw), built by the well modeler's pipeline with its QC report: you approve it as any well version. Its deck's initial state is the base deck's, so it is accepted for you when the fluids in place are the same ("carried over from deck 1"); if they differ, you look at it and accept it yourself. Nothing runs before both.

**The report.** `arsnt scenario compare` runs a comparison notebook on the scenarios that have run, with the base run as a dotted line: field oil, water and gas rates, water injection, pressure, the cumulatives and the recovery factor over time, the well rates of each scenario, and a table of each case at its end date. The report is kept in the study folder (`forecast/compare_<time>/`) and listed with the study's QC reports.

**In a study.** The study's `forecast` task opens after the run, like the match task, and is optional. It is done once at least one scenario has run and the scenarios have been compared.

**Imported decks.** A deck that keeps its SCHEDULE as it was (Norne, a deck import) keeps its history as it is; the scenario adds the new wells and controls after the last history date.

**In Claude:** "Make a forecast scenario for TROLL\_WEST to 2040 with a water injector down-dip from 2027: the tables are in \~/troll-injector", then "Run it" and "Compare the scenarios".

**Terminal:**

```bash
arsnt scenario create TROLL_WEST base --end 2040-01-01
arsnt scenario create TROLL_WEST injw --end 2040-01-01 --data ~/troll-injector --description "P1 and P2 with water injector I1 down-dip from 2027"
arsnt scenario run TROLL_WEST base
arsnt scenario run TROLL_WEST injw
arsnt scenario compare TROLL_WEST --open
```

## Study report

At the end of a study, ARSNT writes the study report: one document a reviewer can follow without opening ARSNT, as an HTML page and a Word file for you to edit and hand in. It is written from the database, in ten sections:

1. **Objective:** the study's requirement, dates and tasks.
2. **Summary** (narrative, below).
3. **Data:** each source the data manager loaded, its rows and its sha256; the requests between the agents and how they were resolved.
4. **Models:** for each of fluid, geo, res and well, the version the final deck uses, its QC result and findings that aren't a pass, its key numbers, and the assumptions the modeler recorded, with a link to its QC report.
5. **Review decisions:** who approved or rejected what, when and why; the initial states accepted; the history match decisions. Decisions not made by a person (`auto_approve`, an initial state carried over to a scenario deck) are said as such.
6. **Deck and runs:** the deck, its fluids in place and initialisation checks, and each run at its end.
7. **History match:** the cases, the misfits, the proposals and their confirmation.
8. **Forecast scenarios:** each scenario at its end date, with a link to the comparison.
9. **Discussion** (narrative).
10. **Open issues and assumptions:** tasks not done, open requests and review comments, models approved with failing QC findings, and the data manager's warnings.

**Every number comes from the database.** Hover over a number in the HTML report to see its record (the table, the row, the column); `trace.json` beside the report lists them all. The plots stay in the QC reports and the forecast comparison, which the report links.

**The narrative.** The summary and the discussion are the only text not from the database. From a terminal they are placeholders for you to write. In Claude, the results viewer can draft them from the report's own numbers; they are then shown as written by the agent, not from the database, for you to check and edit in Word. The draft is kept, so making the report again keeps it.

The report is written to the study folder, `report/report_<time>.html` and `.docx`; each new report is a new file.

**In Claude:** "Write the study report for FieldA\_WF", or "Write the study report with a summary and discussion".

**Terminal:**

```bash
arsnt study report FieldA_WF --open
```
