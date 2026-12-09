Ten agents turn your data and descriptions into approved simulation inputs, then into OPM Flow decks, runs and ResInsight views, working through one **study** at a time. No model reaches a deck until a human approves it (or you switch on auto-approve). This guide is for developing and running the system: its architecture and internals, the development setup, tests, releases, and the IT side (installation, monitoring, backup, troubleshooting). It describes version 1.0.0 as built (ARSNT, the command `arsnt`). Using it as a reservoir engineer is in the [User Guide](User-Guide).

**Objective.** Run the reservoir simulation workflow on free and open-source software and ARSNT's own custom logic, with agentic AI as the integrator and orchestrator. Each part has one job, and new work goes where its job is:

| Part | Job | What it is |
| --- | --- | --- |
| Free and open-source software | Does the engineering | OPM Flow (simulation), the OPM parser (deck checks), NeqSim (PVT), lasio and GSTools (geomodelling), segyio (the SEG-Y catalog), Jupyter, nbclient and Plotly (QC reports), ResInsight (viewing) |
| Custom logic | Fills the gaps between the tools | The `arsnt` package: corner-point grid, deck builder and importer, validators and QC checks, history matching, the study database and its approval rules |
| Agentic AI | Integrates and orchestrates | Agents in Claude Code (or GitHub Copilot CLI, Codex CLI or Antigravity): read messy field data, choose the next step and tool, call them through MCP, hand results along, explain findings; they never compute a number |
| The engineer | Decides | Starts each study; approves models, initial states and history-match changes |

A new capability is an open-source engine if one does the job, custom logic if none does, and an agent's tool and skill so it can be orchestrated; never a calculation inside an agent's instructions.

**Scope:** black-oil models in OPM Flow. Compositional and CO2 storage come later.

**Design principles**

- **The database is the hub.** Agents never talk to each other; each reads and writes versioned records in one SQLite database.
- **The LLM interprets, code computes.** Agents turn descriptions into structured specs. Deterministic scripts and engines (NeqSim, OPM) do every number.
- **Validation is code, enforced twice.** Each agent runs its validator; the data server runs it again before anything is frozen for review.
- **Humans approve, agents propose.** Only an approval record written by a person moves a model to approved.
- **Everything is traceable.** Every deck names the exact fluid, geo, res and well versions it used, and every version names its source files.

## Open-source tools

Flow runs the deck, but each input in it comes from its own discipline, and each discipline has a mature open-source tool. The system builds on these tools rather than replacing them.

**[pandas](https://pandas.pydata.org/)** and **[openpyxl](https://openpyxl.readthedocs.io/)** read the tables that arrive as CSV or Excel: tops, the well table, surveys, perforations, controls and production history, and the PVT lab report and SCAL workbooks. The data manager recognises each table by its content and maps its column names (WELL, EASTING, TVDSS …) to one standard before loading it. A name may carry its unit ("Oil (Sm3)", "Gas \[Sm3\]"): it matches on the name, and the unit is kept with the table's source. A table it can't place is a warning naming the closest kind of table and the columns it lacks.

**[lasio](https://lasio.readthedocs.io/)** reads LAS well logs. The data manager uses it to recognise each LAS file in the inbox and catalogue its curves; the geo modeler uses it to read porosity, permeability and shale volume at each well before upscaling them to the well's cells.

**[GSTools](https://geostat-framework.readthedocs.io/projects/gstools/)** does geostatistics. The geo modeler krigs each surface through the well tops with it (ordinary kriging, or inverse distance with fewer than 3 wells), then krigs porosity, permeability and NTG between the wells. Its QC report checks how well the wells predict each other (leave one well out).

**[segyio](https://segyio.readthedocs.io/)** reads SEG-Y files. The data manager uses it to catalogue each seismic file with its number of traces, samples and sample interval; a file it can't read is still kept, and a warning says why.

**[NeqSim](https://equinor.github.io/neqsim/)** is a fluid-thermodynamics library from Equinor. The fluid modeler uses it, through the PVT server, to turn a PVT lab report into black-oil tables. It splits the heavy fraction into pseudo-components, tunes an equation of state (Peng-Robinson by default, or PR78 or SRK, with a volume shift) until the saturation pressure matches the lab within tolerance and, when the default viscosity model misses the lab's oil viscosity, fits the LBC viscosity model's coefficients to it, then simulates the oil, gas and water properties over the pressure range and writes PVTO, PVDG, PVTW and DENSITY. When the lab's differential liberation shows the oil's Bo or Rs outside tolerance, it also regresses the equation of state to it: the methane / heavy-fraction interaction, the heavy fraction's molar mass and the pseudo-components' critical temperature and pressure, within bounds, each listed in the model's assumptions. With no DL, a measured separator GOR and Bo at the bubble point take its place: the light ends are recombined with the oil until the GOR matches, then the equation of state is regressed the same way if the GOR or Bo still misses.

**arsnt's own code** covers the steps that have no open-source tool. It builds the corner-point grid (each zone split into its layers on vertical pillars), the res model (Corey SCAL tables, contacts, regions and aquifers on the geo grid) and the well model (trajectories and perforations placed in grid cells, with the history and the controls). Like the tools, it is deterministic, and each model's QC report checks what it built.

**[Jupyter](https://jupyter.org/)** is where QC happens. Every fluid, geo, res and well version gets a QC notebook, run without a person and exported to the HTML report the engineer reviews; the approval is tied to that exact report. A modeler can also write an investigation notebook to dig into one finding. The notebooks' charts are [Plotly](https://plotly.com/python/), so they are interactive, and the review workbench draws its views with it too.

**The [OPM parser](https://opm-project.org/)** (opm.io) is the same parser Flow uses. The deck builder parses every deck it writes, so a deck is stored as validated only if Flow will read it. The deck importer uses it to read an existing OPM or Eclipse deck into models, and the run agent and history matcher use it to read a run's summary vectors.

**[SciPy](https://scipy.org/)** is Python's scientific library. The history matcher uses its bounded least-squares search to find the parameter values that bring a run closest to the measured history, within the engineer's ranges.

**[ResInsight](https://resinsight.org/)** is OPM's 3D viewer. The results viewer opens a geo version's static view, a deck's initial state or a finished run in it, with the run's summary vectors beside the grid.

None of these tools talks to the others. Each has its own inputs, units and conventions, and getting one tool's output into the next one's input, on the same grid and in the same units, is usually done by hand and checked by eye. That joining is the work the agents take over (User Guide › How it fits together). The numbers still come from these tools, never from the agents.

## Architecture

![System architecture by workflow stage · 8 stages, 10 agents, 1 database, human gates at stages 3 and 6](images/system-architecture-by-workflow-stage-8-stages-10-agents-1-database-human-gates.png)

The architecture follows the eight stages of a simulation study. Each agent exists to solve one stage's problem: it decides what to do (which data, which tool, what to ask), and deterministic code and engines compute the result. Everything lands in one SQLite database and file store, which is the only way agents share work. You decide at stage 3 (approve each model version) and stage 6 (accept a match proposal); the database refuses those decisions from an agent. The deck importer enters at stage 1 when the study starts from an existing deck, and the results viewer opens runs from stages 5 and 8 in ResInsight.

| Stage | Problem it solves | Agent | Why an agent, not only a script |
| --- | --- | --- | --- |
| 1. Prepare data | Raw files arrive in many forms, with gaps | Data manager (deck importer for an existing deck) | Recognises files by content, explains gaps per modeler, raises requests |
| 2. Build models | Data must become fluid, geo, res and well models | Fluid, geo, res, well modelers | Choose methods and parameters from the data, explain QC findings, answer review comments |
| 3. Review and approve | Only sound models may reach a deck | You (reviewer) | A human decision by design |
| 4. Build deck | Four approved models must become one valid deck | Deck builder | Writes the deck spec from the study requirement; reads cross-model checks |
| 5. Run history period | Simulate the produced period | Run agent | Runs, watches progress, diagnoses failures, compares runs |
| 6. History match | Simulated and measured history differ | History matcher | Picks parameters, plans sensitivities, judges proposals before you see them |
| 7. Confirm the match | Prove the rebuilt deck reproduces the proposal | History matcher | Coordinates the modelers' new versions and the confirming run |
| 8. Predict | Forecast under future controls | Run agent, results viewer | Runs the forecast and presents it; no gate yet |

## Code structure and framework

The system is one Python package (`arsnt`, Python 3.11+) behind four MCP servers, driven by agents defined for Claude Code. The split is strict: agents reach the system only through MCP tools or the `arsnt` CLI, so every number is computed by tested code and every write passes the same checks.

![Code structure · 6 layers, AI above the tool boundary, code below](images/code-structure-6-layers-ai-above-the-tool-boundary-code-below.png)

Read top to bottom: you talk to agents in Claude Code; agents call tools; tools call the package; the package uses the engines and stores everything in SQLite and the file store.

**Framework choices**

| Concern | Framework or tool | Why |
| --- | --- | --- |
| Agent runtime | Claude Code subagents (`.claude/agents/*.md`), skills (`SKILL.md`), `CLAUDE.md` | One agent per workflow role; its `tools:` list limits it to its own MCP servers. `arsnt setup --client copilot\|codex\|antigravity` writes the same agents, skills and servers for those tools (`arsnt/clients.py`, `AGENTS.md`) |
| Agent-to-system interface | Model Context Protocol, official Python SDK (`mcp` 2.x, `MCPServer`), stdio transport | Fixed, typed tools; one server process per client; no network service to run |
| Command line | `argparse` CLI `arsnt` (entry points in `pyproject.toml`) | Every agent action can be run and scripted without agents |
| Storage | SQLite with `schema_base.sql` and lifecycle triggers generated by `tools/gen_triggers.py`; file store with sha256 | Single-file database, rules enforced in the database itself |
| Fluid engine | NeqSim (Java 17 through the `neqsim` package) | EOS characterisation, lab simulations, black-oil tables |
| Grid and logs | numpy, pandas, lasio, gstools (kriging) | Corner-point grid and property modelling |
| Simulation | OPM parser (`opm.io`), OPM Flow (`flow` binary or `opm.simulators`) | Deck validation, initialisation, runs, HM variants |
| QC reports | Jupyter notebooks run headless (nbclient, ipykernel), exported with nbconvert; plotly, jinja2 | Reproducible, re-runnable QC per version |
| Viewer | ResInsight | 3D grid, properties over time, summary vectors |
| Tests | pytest; scenario scripts in `testing/` | See Testing, under Development |

**Repository layout**

| Folder | Holds |
| --- | --- |
| `arsnt/core/` | Schema (base and generated triggers), db, config, errors, files, models, review, studies |
| `arsnt/data/` | Inbox loading, checks, file formats, the study data store with checksums, deck and study input |
| `arsnt/fluid/`, `geo/`, `res/`, `well/`, `pvt/` | One pipeline per model kind; NeqSim engine |
| `arsnt/validators/` | Fluid, geo, res and well rules, run by the agent and again by the data server |
| `arsnt/deck/` | Renderer, builder, initialisation view, importer, round trip, deck comparison |
| `arsnt/sim/`, `arsnt/hm/` | Flow runner and progress; history matching |
| `arsnt/servers/` | `data_server`, `pvt_server`, `sim_server`, `hm_server` |
| `arsnt/notebooks/`, `reports/` | QC notebook templates and check libraries, HM report; static reports |
| `arsnt/cli.py`, `setup.py`, `workspace.py`, `doctor.py`, `viewer.py`, `maintenance.py`, `release.py` | CLI, workspace setup and management, health check, ResInsight launcher, backup and clean, which release or channel is installed |
| `arsnt/skills/` | One `SKILL.md` per agent, plus `study`, `hello`, `opm-doctor` |
| `tests/`, `testing/` | pytest suite; engineer-facing scenarios |
| `tools/` | Install and upgrade (`get.sh`, `install.sh`, `upgrade.sh`), the `arsnt` launcher, `release.sh`, workspace, ResInsight, open data and schema scripts; `deb/` builds, signs and checks the apt package |
| `.github/workflows/` | `tests.yml` (every pull request and push to `main`), `pr-issue.yml` (the issue check), `release.yml` (the GitHub release for each `vX.Y.Z` tag), `wiki.yml` (the docs again) |
| `docs/` | `releasing.md` and the design notes in `design/` |

**How an agent is put together.** `arsnt setup` writes, for each agent, a definition file naming its data-server profile and any engine server, and copies its skill. The skill says how to do the stage's job; the profile decides which tools it can call; the database triggers decide what it may change. Adding an agent therefore means: a skill, a profile in `servers/data_server.py`, an entry in `setup.py`, its pipeline and validator in the package, and its tests.
