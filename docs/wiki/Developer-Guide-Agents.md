Four modelers build approved inputs from the study data the data manager prepares; the deck builder assembles them; the run agent runs and stores; the results viewer opens runs in ResInsight; the deck importer turns existing decks back into model inputs (see Reverse deck). In your own session the `study` skill coordinates: it hands each agent its ready task.

| Agent | Inputs | Output | Engine / tools | Writes to |
|----|----|----|----|----|
| Data manager | Study inbox: lab report workbook, LAS, tops, well tables, Volve exports, SCAL workbook, geo.json; or an existing deck, or another study's input | Study data tables, originals filed with checksums (DO-1) | `arsnt.data` (load, checks, store) | study data |
| Fluid modeler | The study's selected lab sample (or an Excel lab report) | PVTO, PVDG, PVTW, DENSITY, RSVD/PBVD | NeqSim (PVT engine server), QC notebook | fluid model versions |
| Geo modeler | Tops, LAS logs, surveys, geo spec (surfaces, layers, areal grid) | Corner-point grid, PORO, PERMX/Y/Z, NTG, PVTNUM, faults | Python (lasio, numpy, gstools kriging), QC notebook, static view | geo model versions |
| Res modeler | A geo version, contacts and datum pressure, SCAL (workbook, Corey or tables), rock, region rules, aquifers | SWOF/SGOF per SATNUM, ROCK (or SWFN/SGFN/SOF3, from a deck that uses them), contacts (EQUIL), SATNUM/EQLNUM/FIPNUM/ROCKNUM, SWATINIT, aquifers | Python, QC notebook | res model versions |
| Well modeler | Wells, surveys, perforations, history (incl. Volve), controls, groups | Wells, trajectories, MD completions, history and prediction events | Python, QC notebook | well model versions |
| Deck importer | An existing OPM/Eclipse deck | Fluid, geo, res and well drafts, deck spec, coverage report | OPM parser (`opm.io`) | model versions (origin imported) |
| Deck builder | Requirement + four approved versions | Validated OPM .DATA deck and include files, initialisation view | Python renderer, OPM parser check | decks |
| Run agent | A validated deck | Runs (history and prediction), live progress, summary vectors, comparisons | Release OPM Flow (simulation server) | runs, results |
| Results viewer | A finished run, a geo static view or an initialised deck | ResInsight session: grid, properties over time, summary vectors | ResInsight | (nothing) |
| History matcher | A finished run, measured history (`data_production`), the deck's approved models | Misfit, sensitivities, optimised match proposals, HM report | HM server: misfit, variant decks run in parallel in Flow, bounded least squares | hm\_\* tables, hm_proposals |

The study-specific settings (start date, report steps, summary vectors, solver tuning) live in the deck builder's requirement spec, not in the models.

## Studies and the data layer

![Developer Guide illustration 4](images/developer-guide-004-569634a5e3c1.png)

*Figure D-4. Conceptual study and data relationships.*

Unit normalization reads explicit units before study defaults; incompatible or unsupported quantities are load-stopping issues. The file catalog and verified_path check SHA-256. Input QC distinguishes required gaps from warnings (e.g. perforations outside survey coverage, history before start, tops/logs/contact conflicts, survey datum differences and unperforated producers). DB connections enable foreign keys; migration backs up only when needed and applies pending migrations in one transaction. See [<u>units.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/data/units.py), [<u>checks.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/data/checks.py), [<u>store.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/data/store.py#L156-L215) and [<u>db.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/core/db.py#L554-L565).

A study is one simulation question, worked through by all the agents in a fixed chain of tasks on a board in the database (`studies`, `study_tasks`, `study_requests`, `study_events`).

![Study task chain · 10 tasks, match and forecast optional](images/developer-guide-005-e5440301771c.png)

*Figure D-5. Study task chain · 10 tasks, match and forecast optional*

Study task chain · 10 tasks, match and forecast optional

A task is ready when every task it waits for is done. An agent starts and completes only its own task, and completing checks the result is real: an approved model version, a validated deck, a finished run. A modeler that lacks data raises a request to the data manager and is blocked until it is resolved.

- **Tabular data.** The data manager converts tops, wells, surveys, perforations, controls, production and the lab report into study data tables (`data_*`), each row linked to its source file.

- **File-native data.** LAS, SEG-Y, surfaces, documents and images stay files, as they came, in `<study>/data/<category>/`, catalogued in `data_files` (each LAS curve's unit, range and statistics in `data_log_curves`).

- **Units.** The loader converts supported study inputs to METRIC and uses the study’s default units for unlabelled values. Models imported from a deck retain its units. The geo model sets the deck units. `arsnt/data/units.py` converts on loading: a column's unit from its name (kept by `canonical`), else the study's default (FIELD: ft, stb, Mscf, psia); a target rate by its control, liquid or gas; geo.json, SCAL Pc and LAS depth and porosity; each conversion becomes a note, an unknown or unfitting unit a problem. The lab workbook converts its own FIELD sheets (`arsnt/fluid/excel.py`). `tests/test_units.py` builds a study twice, in METRIC and in FIELD, and checks the two decks are the same number for number.

- **One read layer.** The modelers read both through `arsnt.data.store`, which checks each file against its checksum; its checks combine tables and files: tops against porosity logs, the OWC against SW logs, perforations against surveys, production against well types.

- **Input from a deck or another study.** `data from-deck` reads an existing deck into study data (tables as rows, grid and arrays as files) so the study rebuilds it; `data from-study` copies another study's deck input after checking each file.

- **Approval and feedback.** `[study] auto_approve = true` approves a model as soon as it passes its validator, recorded as `auto (approval disabled)`. Reviewer comments (`review_feedback`) go item by item; the modeler answers each with the version that addresses it.

## Common modeler pattern

All four modelers run the same four steps and differ only in domain code.

1.  **Read.** In a study, the study data through `arsnt.data.store`, which checks every file against the checksum it was loaded with; outside a study, the files given on the command line. Gaps are listed, and a modeler raises a request to the data manager rather than guessing.

2.  **Build and validate.** Deterministic code writes the version through the data server; the kind's validator runs, and errors keep it a draft. Every assumption (correlation, default, extrapolation) goes in `assumptions_json`.

3.  **QC.** Fluid, geo and well run a standard Jupyter notebook in a fresh kernel; its HTML export is the version's QC report, and the approval is tied to its sha256. Findings (pass, warn, fail) go to `qc_summary.json` and the version's metrics; investigation notebooks dig into a finding. The res modeler writes a static page for now.

4.  **Submit.** The version moves to `qc_ready` for your review, or is approved at once when auto-approve is on.

**Code layout.** One skill per agent (`arsnt/skills/<agent>/SKILL.md`, shipped in the package and copied into the workspace by `arsnt setup`); the logic lives in the `arsnt` package: `fluid/`, `geo/`, `res/`, `well/`, `data/`, `deck/`, `notebooks/`, `validators/`, `servers/`.

**When the agent must stop and ask you:** missing critical data (contacts, Psat, initial pressure), conflicting lab data, a tuning or fit that misses tolerance, or any choice that changes volumes in place.

## Fluid modeler (NeqSim)

The fluid modeler tunes a NeqSim EOS to your lab data and generates the black-oil tables with our own depletion-plus-separator method. NeqSim 3.29 runs here, but its built-in Eclipse exporter is not used: in testing its bubble point (78.6 bar) contradicted its own saturation-pressure result (168 bar) and its PVTO repeated Rs rows.

**Pipeline**

1.  **Ingest.** From the study's selected lab sample (loaded by the data manager) or an Excel lab report: composition C1 to C6 plus C7+ (MW, SG), reservoir temperature, Psat, CCE, DL, separator test with field stage pressures and temperatures, oil viscosity, water salinity. Output: `fluid_input.json` plus a list of gaps.

2.  **Lab data QC (before any EOS work).** Composition sums to 100%; C7+ MW and SG are plausible; CCE Y-function is linear; DL Bo and Rs are consistent and its mass balance closes.

3.  **Characterise.** You choose the options per fluid model, recorded in its spec: EOS (Peng-Robinson, PR78 or SRK, with or without volume shift), C7+ splitting method, number of pseudo-components after lumping, and viscosity model. Defaults: Peng-Robinson with volume shift, 6 pseudo-components.

4.  **Tune in stages automatically, each recorded before and after. The agent stops and asks you only if a match misses tolerance; you review the result in the final QC report.**

    - Psat: methane / C7+ binary interaction coefficient (built). C7+ molar mass was tested first but moved Psat only 117–142 bar on the demo oil, too little leverage.

    - Bo and Rs: check differential-liberation errors, then regress the EOS to DL and Psat when either misses tolerance and EOS regression is enabled. Parameters include the C1/heavy-fraction interaction, plus-fraction molar mass and pseudo-component critical properties. Recheck Psat, Bo and Rs after regression; density is not established as a separate automatic fitting target. Source: [<u>arsnt/servers/pvt_server.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/servers/pvt_server.py#L120-L162).

    - Viscosity: if oil viscosity misses tolerance and at least five valid lab viscosity points are available, regress the five LBC coefficients, then recheck. A remaining tolerance miss needs an explicit engineering decision. Source: [<u>arsnt/servers/pvt_server.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/servers/pvt_server.py#L175-L189).

5.  **Generate black-oil tables.**

    - PVTO: deplete the tuned fluid as in a DL; flash each step's oil through the separator train for Rs and Bo; compress each saturated oil for the undersaturated rows.

    - PVDG: from the equilibrium gas at each step, extended above Psat to cover the full pressure range.

    - PVTW: NeqSim water at the stated salinity. DENSITY: stock-tank oil, gas and water.

    - RSVD/PBVD: from depth data if provided, otherwise constant with the assumption logged.

6.  **Validate.** Fluid rules (Validation layers) plus a one-cell OPM deck as a smoke test.

7.  **QC report.** The standard QC notebook, executed for every version (its HTML export is the report): lab data checks, phase envelope, lab points over model curves for CCE, DL (on the lab's own steps) and viscosity with error tables, and the black-oil tables as stored, checked for what OPM needs. Findings pass, warn or fail.

8.  **Write draft, move to** `qc_ready`**, wait for approval.**

**Default tolerances:** Psat ±2%, Bo ±2%, Rs ±3%, oil viscosity ±10%.

## Geo modeler

The geo modeler builds the static model: the grid and the properties attached to its cells. Its engine is Python only (lasio, numpy, gstools and our own scripts). Since 0.3, SCAL, rock compressibility, contacts and the region arrays belong to the res model.

**Pipeline**

1.  **Read.** Tops (well, surface, x, y, TVD), LAS logs (TVD, or MD converted with the surveys), and a geo spec: surfaces in order, layers per zone, areal grid (x0, y0, dx, dy, nx, ny), curve and cut-off choices.

2.  **Build.**

    - Surfaces: ordinary kriging of the tops (inverse-distance weighting below 3 wells), kept from crossing.

    - Layers split each zone proportionally; vertical pillars to COORD/ZCORN.

    - Logs upscaled per well and layer (porosity arithmetic, permeability geometric, NTG from the Vsh cut-off), then kriged per layer; a poro-perm transform when there is no permeability log.

    - PERMY = PERMX, PERMZ = kv/kh × PERMX. No faults are built yet (imported decks carry theirs).

3.  **Validate.** Geo rules (Validation layers).

4.  **QC notebook.** Surfaces against the tops, pinched zones, the model cell against each well's upscaled logs, leave-one-well-out porosity, PERMY/PERMZ against the spec, values at clip limits, volumes recomputed from the stored arrays, and the registered files' checksums. Plots: surface maps with tops, layer maps, sections through a well, logs against the model column, distributions, poro-perm.

5.  **Static view.** The geo version as a deck (its GRID section with placeholder PROPS and SOLUTION) run through an OPM Flow dry run gives EGRID and INIT for ResInsight in a few seconds, in the version's QC folder. It is made after every geo build and again after a res build on it (adding EQLNUM, FIPNUM and the other region arrays); on SPE9 and Norne it equals the source deck's own INIT. Read only: it registers nothing.

Large cell arrays are stored as files (path and checksum in the database); small tables as rows.

## Res modeler

The res modeler (reservoir engineer) builds the dynamic model on one geo version's grid: everything that sets how fluids flow and where they start. A deck takes four approved models, and the res version must be defined on the deck's geo version.

**Pipeline**

1.  **Read.** The geo version (grid size, zones, layer depths), contacts and datum pressure from the study data, the SCAL from the study's SCAL workbook (`data_scal`, loaded by the data manager from `arsnt res template`'s format: rock types per SATNUM as Corey parameters or measured SWOF/SGOF, with their source), else the `scal` of `res.json` or geo.json, and the engineer's rock and region choices.

2.  **Build.**

    - SWOF and SGOF per SATNUM: Corey parameters (the defaults used are listed in the assumptions) or measured tables.

    - ROCK per region; contacts and datum per EQLNUM (they feed EQUIL).

    - Region arrays SATNUM, EQLNUM, FIPNUM, ROCKNUM by geo zone or layer range, written as arrays on the geo grid; SWATINIT from imported decks.

    - Analytical aquifers (Fetkovich, or Carter-Tracy with the built-in influence table) with their connections to grid faces: a face alone is that edge of the grid, narrowed by i, j, layers or a geo zone. The datum defaults to the OWC and the initial pressure to equilibrium. The deck builder renders AQUDIMS, AQUFETP, AQUCT and AQUANCON, and adds AAQR, AAQT and AAQP per aquifer to the summary.

3.  **Validate.** Res rules (Validation layers), checked against the geo grid.

4.  **QC notebook.** `res_qc.ipynb` runs on the geo version's static view, which is now made before QC, with this version's regions, so it sees PORV, DEPTH, SATNUM, EQLNUM and FIPNUM as Flow does on any grid. It checks the SCAL end points per SATNUM, the mobile oil window, kro at connate water in SWOF against SGOF, SGOF within 1 - Swc, and Pcow. It checks the region values against the tables, flags unused tables, and gives pore volume per region. It places the datum and contacts against the cells' faces, checks the rock compressibility range, and checks that aquifer connections are on active cells, with each aquifer's size against the reservoir. Investigation notebooks and `run_qc_notebook` work as for fluid, geo and well. An imported deck's AQUFETP, AQUCT and AQUANCON become its res model's aquifers; other aquifer forms stay passthrough.

## Well modeler

The well modeler (or production engineer) defines the wells, how they are completed, and how they are controlled over time.

**Pipeline**

1.  **Read.** Wells, deviation surveys (x, y, TVD, or inclination and azimuth by minimum curvature), perforations by MD, production and injection history (daily or monthly; the Volve daily workbook directly), prediction controls, groups.

2.  **Build.**

    - Wells (WELSPECS) with group, type, preferred phase and head location; trajectories.

    - Completions over time in MD, so they work with any grid; the deck builder places them in cells. IJK completions only when tied to one geo version.

    - History aggregated to monthly average rates (volume over producing days) as WCONHIST / WCONINJH events; prediction controls as WCONPROD / WCONINJE.

    - Group controls, WECON and VFP tables come through imported decks.

3.  **Validate.** Well rules (Validation layers).

4.  **QC notebook.** Heads against the surveys, wells inside the geo grid, station spacing and dogleg severity; perforations open before a well first flows and, with a geo version, placed in its cells (length outside the layers, tight cells, producers below the OWC or above the GOC of the res model); the volume the deck applies against the measured volume per well and phase (WCONHIST applies volume over producing days for the whole month, so downtime adds volume), missing months, spikes, missing BHP; prediction against the history.

## Deck builder

The deck builder turns your requirement plus four approved models (fluid, geo, res, well) into a validated OPM deck; it never writes keyword syntax freehand.

1.  **Requirement to spec.** A JSON spec: model versions (latest approved by default), start date, end date or years, report frequency, summary vectors. In a study it comes from the study's names and its finished tasks.

2.  **Read approved models** through the data server (deck profile: approved models only), and merge geo and res into one view; the res version must be defined on the deck's geo version.

3.  **Cross-model checks.** The PVT pressure range covers the initial pressure and BHP limits; region counts match the table sets; the well and res models were built on the deck's geo version.

4.  **Resolve completions.** MD completions are sampled every 0.5 m along the trajectory and placed in grid cells.

5.  **Render** RUNSPEC to SCHEDULE in Python: cell arrays and the grid as INCLUDE files, keywords without a model home (from imported decks) re-emitted as passthrough, and an RPTRST so ResInsight gets restart files.

6.  **Validate** with the OPM parser (EclipseState, Schedule, SummaryConfig) in a separate process, and store the deck as validated or failed.

7.  **Initialisation view.** The deck copied with its SUMMARY replaced by the fluids-in-place vectors and its SCHEDULE by one 1e-4 day step without wells, run in the release Flow into init_views/\<deck\>\_deck\<id\>/. Restart step 0 is the equilibrated initial state (PRESSURE, SWAT, SGAS, RS/RV); the summary at time 0 gives the fluids in place per field and FIPNUM region. Checks per EQLNUM: water below the OWC, no free gas below the GOC. It never fails the build and is not a run; SPE9 and Norne equal their source decks initialised the same way.

8.  **The initialisation gate.** The full run waits until a person accepts the initial state, through Studio’s bound decision dialog, at a terminal (arsnt review accept-init) or on the reviewer server (accept_init_view, reject_init_view). Decisions go into init_reviews, append-only, with the view they were made on; a rejection is also filed as review feedback on the model named. Auto-approve accepts only when every check passes. run_simulation, arsnt run and arsnt study run refuse a deck that isn't accepted, and a study's deck task completes only after it. Import round trips are exempt.

## Run agent

The run agent runs validated decks with the release OPM Flow and stores the results.

1.  **Run.** `run_simulation` starts OPM Flow as a background process in its own run folder, capped by `max_parallel`, and records it in `runs`.

2.  **Progress.** From Flow's log: report step, simulated date, percent of simulated time and time left. `job_status` and `arsnt runs watch` follow it, warn after 2 minutes without new output, and show the last log lines if Flow exits early.

3.  **Store and compare.** Summary vectors go to `results` (run, vector, time), to query and compare runs.

4.  **Study compare.** For a study rebuilt from a deck: the generated deck against the source deck (parsed, no run), then the runs (static, initial state, every summary vector).

Runs always use the release Flow (`[paths] flow_bin`); a config whose `flow_bin` points at the Debug build is refused, because a Debug build is many times slower. The Debug build is only for debug mode.

### Debug mode

With `debug`, the run agent doesn't run the deck: it opens VS Code on your OPM source tree with a ready debug configuration that runs a Debug build of OPM Flow on that deck. You press F5 and step through the OPM code as it processes the deck.

**What the agent does**

1.  Copies the deck and its include files into a debug folder (`<file_store>/debug/<deck>/`) so the original stays untouched.

2.  Writes `.vscode/launch.json` in your OPM workspace: program = your Debug `flow` binary, args = the deck path plus `--output-dir` in the debug folder, single process (no MPI) and one thread, so stepping is predictable.

3.  Adds gdb break commands for the stop point you choose:

    - `parse`: keyword parsing of the deck (`Opm::Parser::parseFile`).

    - `state`: building grid, properties and PVT from the deck (`Opm::EclipseState` constructor).

    - `schedule`: processing the SCHEDULE section (`Opm::Schedule` constructor).

    - `custom`: any function or `file:line` you give.

4.  Opens VS Code (`code <opm workspace>`) and tells you which configuration to start.

The agent cannot press F5 or drive the debugger; you debug interactively. The symbol names above are starting points to confirm against your OPM version.

**Requirements**

- OPM built from source (opm-common, opm-grid, opm-simulators) with `CMAKE_BUILD_TYPE=Debug` or `RelWithDebInfo`. The packaged `flow` has no debug symbols.

- VS Code with the C/C++ extension, and gdb.

- The agent must run on the same machine as VS Code. From a cloud session it can only prepare the folder and launch config for you to open.

**Config:** `opm_source_root`, `opm_debug_flow` (path to the Debug binary), `vscode_bin`.

## Results viewer

The results viewer opens a case in ResInsight: a finished run (by run id, study or case path), a geo version's static view (`--geo`) or a deck's initialisation view (`--deck --init`); a view that is missing or out of date is made again first. ResInsight lives outside any workspace: the configured `[viewer] resinsight_bin`, else on PATH, else `/opt/ResInsight`, else `~/.local/opt/ResInsight` (where `tools/install_resinsight.sh` puts it). On a Wayland desktop it sets `QT_QPA_PLATFORM=xcb`, because the bundled Qt has only the X11 plugin; without a desktop session it says so rather than failing silently. `arsnt results open --study | --run | --case | --geo | --deck --init` does the same from a terminal.

## History matcher

The history matcher compares a finished run with the measured history, well by well, and searches for parameter changes that bring them together. It never edits a model: it proposes, the engineer decides, and the owning modelers build new versions ([<u>design</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/docs/design/history-match.md)).

**Pipeline**

1.  **Observations and misfit.** Measured rates and pressures come from `data_production` (or the deck's `W*H` vectors, or another run). Misfit is computed per well and quantity; quantities the history control honours (month by month) are reported but not counted.

2.  **Setup.** Parameters are checked against the deck's models (`hm_targets`): PERMX/PERMZ/PORO multipliers by zone or layer, MULTFLT, Corey parameters per SATNUM, aquifer volume and PI. A parameter whose keyword the deck's passthrough rewrites is refused.

3.  **Base case and sensitivity.** Variant decks render the approved deck with values applied in memory; they write no model, deck or run. Variants run in Flow in parallel within `[hm]` capacity, after memory and free-disk checks; jobs can be stopped and restarted, and no case runs twice.

4.  **Optimise and propose.** Bounded least squares with a parallel finite-difference Jacobian; `hm_propose` rounds values to what a modeler types and runs the proposal as its own case.

5.  **Review.** The engineer accepts or rejects (`arsnt review hm`); acceptance raises requests to each parameter's model owner.

6.  **Confirm.** After the new versions are approved and the deck rebuilt and run, `hm_confirm` checks that run equals the proposal. The optional study task `match` completes only with a confirmed proposal, or is skipped when there is no history.

### Prediction

Scenario base selection uses the latest confirmed history-match proposal's confirmation run or the study's run. An in-progress or blocked match without a confirmed proposal prevents fallback. The end date must exceed the base deck's end. Fluid, geo and res versions are fixed; new approved well versions may add wells and alter prediction controls, while preserving base definitions, trajectories, economic limits, group hierarchy and history-period completions/events/group controls. A verbatim schedule remains intact before its base deck end. Initial-state carry-over is conditional. See [<u>scenarios.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/forecast/scenarios.py#L54-L365).

A prediction is a run of the matched deck past the end of the history: the well model's prediction events (from the controls table) follow the history events in the SCHEDULE, and the run agent runs and stores it like any other run. In a study it is the optional `forecast` task, the run agent's: forecast scenarios on the base deck (`arsnt scenario create | build | run | compare`, the simulation server's `scenario_*` tools) run to the study's end date and are compared. There is no separate forecast-results approval gate; the usual model and initialization gates still apply. The end-to-end study test (-m e2e) and forecast scenario checks cover the documented path.

## Agents' condition (doctor)

`arsnt doctor` checks the prerequisites (config, Java, NeqSim, OPM parser, Flow, database) and then each agent in the workspace: its definition file names its MCP servers, its skill is the repo's current version, each server is in `.mcp.json` with a working command and approved by Claude Code (`--deep` starts each one and lists its tools), its last write and failed writes in the last 24 hours (`audit_log`), and its work (study tasks, open requests, models waiting for review, runs, runs whose Flow process is gone). It fails if the reviewer server is in the agents' `.mcp.json`. Read only. The `opm-doctor` skill runs it from Claude Code and names the fix for each problem.
