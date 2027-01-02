Source review (1.1.0, 11 December 2026): selected implementation claims checked against main commit 215df66. Legacy demo commands are retired (internal synthetic test fixtures may still be used); agent verification runs clients concurrently; missing INCLUDE files are refused by name. See [<u>CHANGELOG 1.1.0</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/CHANGELOG.md).

ARSNT Core manages workspace data, task dependencies and review rules. The CLI, Studio and optional AI agents use the same underlying workflow. NeqSim supports fluid calculations, OPM Flow runs the simulation and ResInsight displays the selected outputs. Engineers own model decisions and initial-state acceptance. This guide covers development, testing, installation, releases and operations. Earlier source reviews, including 215df66, retain their original scope. Using it as a reservoir engineer is in the [User Guide](User-Guide).

**Integration responsibilities. Core coordinates the tools. An AI client may request work through role-specific tools, and Studio lets the engineer inspect evidence and submit review decisions.**

| Part | Job | What it is |
|----|----|----|
| Free and open-source software | Does the engineering | OPM Flow (simulation), the OPM parser (deck checks), NeqSim (PVT), lasio and GSTools (geomodelling), segyio (the SEG-Y catalog), Jupyter, nbclient and Plotly (QC reports), ResInsight (viewing) |
| Custom logic | Fills the gaps between the tools | The `arsnt` package: corner-point grid, deck builder and importer, validators and QC checks, history matching, the study database and its approval rules |
| Agentic AI | Integrates and orchestrates | Claude Code, Codex CLI and Antigravity CLI are the tested clients. GitHub Copilot (setup only, VS Code Chat) is also available. Agents read messy field data, choose the next step and tool, call them through MCP, hand results along, and explain findings. ARSNT tools perform the calculations. |
| The engineer | Decides | Starts each study; approves models, initial states and history-match changes |

A new capability is an open-source engine if one does the job, custom logic if none does, and an agent's tool and skill so it can be orchestrated; never a calculation inside an agent's instructions.

**Scope:** black-oil models in OPM Flow. Compositional and CO2 storage come later.

**Design principles**

- **The database is the hub.** Agents can coordinate through versioned records and requests in the workspace database.

- **The LLM interprets, code computes.** Agents can turn descriptions into structured specifications. Check those inputs before relying on calculations from NeqSim or OPM Flow.

- **Validation depends on the operation.** The data server checks model submissions. Passing a validator does not establish that the assumptions represent the field.

- **Review is manual by default.** Normal agent profiles exclude reviewer tools. Configured auto-approval can approve eligible models and accept eligible initial states when the required checks pass. Local permissions still matter.

- **Trace model versions.** Use the deck’s model version references to identify its inputs. For models reconstructed from a deck, the deck can be the earliest available source.

**Companion documentation**

[User Guide](User-Guide) — user workflows and engineering review.

[Test Cases](Test-Cases) — benchmark evidence, reference values, tolerances and coverage.

Project repository: [<u>github.com/agugun/arsnt</u>](https://github.com/agugun/arsnt). Use the documentation and test report corresponding to your installed release.

## Open-source tools

Flow runs the deck, but each input in it comes from its own discipline, and each discipline has a mature open-source tool. The system builds on these tools rather than replacing them.

[**<u>pandas</u>**](https://pandas.pydata.org/) and [**<u>openpyxl</u>**](https://openpyxl.readthedocs.io/) read the tables that arrive as CSV or Excel: tops, the well table, surveys, perforations, controls and production history, and the PVT lab report and SCAL workbooks. The data manager recognises each table by its content and maps its column names (WELL, EASTING, TVDSS …) to one standard before loading it. A name may carry its unit ("Oil (Sm3)", "Gas \[Sm3\]"): it matches on the name, and the unit is kept with the table's source. A table it can't place is a warning naming the closest kind of table and the columns it lacks.

[**<u>lasio</u>**](https://lasio.readthedocs.io/) reads LAS well logs. The data manager uses it to recognise each LAS file in the inbox and catalogue its curves; the geo modeler uses it to read porosity, permeability and shale volume at each well before upscaling them to the well's cells.

[**<u>GSTools</u>**](https://geostat-framework.readthedocs.io/projects/gstools/) does geostatistics. The geo modeler krigs each surface through the well tops with it (ordinary kriging, or inverse distance with fewer than 3 wells), then krigs porosity, permeability and NTG between the wells. Its QC report checks how well the wells predict each other (leave one well out).

[**<u>segyio</u>**](https://segyio.readthedocs.io/) reads SEG-Y files. The data manager uses it to catalogue each seismic file with its number of traces, samples and sample interval; a file it can't read is still kept, and a warning says why.

[**<u>NeqSim</u>**](https://equinor.github.io/neqsim/) is a fluid-thermodynamics library from Equinor. The fluid modeler uses it, through the PVT server, to turn a PVT lab report into black-oil tables. It splits the heavy fraction into pseudo-components, tunes an equation of state (Peng-Robinson by default, or PR78 or SRK, with a volume shift) until the saturation pressure matches the lab within tolerance and, when the default viscosity model misses the lab's oil viscosity, fits the LBC viscosity model's coefficients to it, then simulates the oil, gas and water properties over the pressure range and writes PVTO, PVDG, PVTW and DENSITY. When the lab's differential liberation shows the oil's Bo or Rs outside tolerance, it also regresses the equation of state to it: the methane / heavy-fraction interaction, the heavy fraction's molar mass and the pseudo-components' critical temperature and pressure, within bounds, each listed in the model's assumptions. With no DL, a measured separator GOR and Bo at the bubble point take its place: the light ends are recombined with the oil until the GOR matches, then the equation of state is regressed the same way if the GOR or Bo still misses.

**arsnt's own code** covers the steps that have no open-source tool. It builds the corner-point grid (each zone split into its layers on vertical pillars), the res model (Corey SCAL tables, contacts, regions and aquifers on the geo grid) and the well model (trajectories and perforations placed in grid cells, with the history and the controls). Like the tools, it is deterministic, and each model's QC report checks what it built.

[**<u>Jupyter</u>**](https://jupyter.org/) runs notebook-based QC reports. Models reconstructed from a deck can instead have HTML reports generated directly from the imported data. Inspect the report for the specific model version before deciding. Some reports use [<u>Plotly</u>](https://plotly.com/python/) for interactive charts.

**The [<u>OPM parser</u>](https://opm-project.org/)** (opm.io) is the same parser Flow uses. The deck builder parses every deck it writes, so a deck is stored as validated only if Flow will read it. The deck importer uses it to read an existing OPM or Eclipse deck into models, and the run agent and history matcher use it to read a run's summary vectors.

[**<u>SciPy</u>**](https://scipy.org/) is Python's scientific library. The history matcher uses its bounded least-squares search to find the parameter values that bring a run closest to the measured history, within the engineer's ranges.

[**<u>ResInsight</u>**](https://resinsight.org/) is OPM's 3D viewer. The results viewer opens a geo version's static view, a deck's initial state or a finished run in it, with the run's summary vectors beside the grid.

ARSNT coordinates tools with different input formats, units and conventions. Check the grid, units and assumptions at each handoff. An optional AI client can help organize this work (User Guide › How it fits together).

## Architecture

![Developer Guide illustration 1](images/developer-guide-001-63c91af040e2.png)

*Figure D-1. Agent and service architecture.*

![System architecture by workflow stage · 8 stages, 10 agents, 1 database, human gates at stages 3 and 6](images/developer-guide-002-44d060443d79.png)

*Figure D-2. Historical overview of the workflow stages. The current workflow also includes initial-state acceptance before the full simulation.*

System architecture by workflow stage · 8 stages, 10 agents, 1 database, human gates at stages 3 and 6

The architecture follows the eight stages of a simulation study. Each agent exists to solve one stage's problem: it decides what to do (which data, which tool, what to ask), and deterministic code and engines compute the result. Everything lands in one SQLite database and file store, which is the only way agents share work. By default, the engineer approves model versions at stage 3, accepts the deck's initial state before a full run, and decides on history-match proposals at stage 6. Database lifecycle checks enforce valid state transitions; restricted reviewer tools and workspace permissions separate normal agent actions from review. Auto-approve is an explicit alternative for qualifying model versions and initial states. The deck importer enters at stage 1 when the study starts from an existing deck, and the results viewer opens runs from stages 5 and 8 in ResInsight.

<table>
<colgroup>
<col style="width: 12%" />
<col style="width: 28%" />
<col style="width: 15%" />
<col style="width: 43%" />
</colgroup>
<thead>
<tr>
<th>Stage</th>
<th>Problem it solves</th>
<th>Agent</th>
<th>Why an agent, not only a script</th>
</tr>
<tr>
<th>1. Prepare data</th>
<th>Raw files arrive in many forms, with gaps</th>
<th>Data manager (deck importer for an existing deck)</th>
<th>Recognises files by content, explains gaps per modeler, raises requests</th>
</tr>
<tr>
<th>2. Build models</th>
<th>Data must become fluid, geo, res and well models</th>
<th>Fluid, geo, res, well modelers</th>
<th>Choose methods and parameters from the data, explain QC findings, answer review comments</th>
</tr>
<tr>
<th>3. Review and approve</th>
<th>Only sound models may reach a deck</th>
<th>You (reviewer)</th>
<th>A human decision by design</th>
</tr>
<tr>
<th>4. Build deck</th>
<th>Four approved models must become one valid deck</th>
<th><p>Deck builder</p>
<p>Source-verified boundary. Database triggers require four approved versions, res and well units matching geo units, matching geo references where required, and immutable deck references. The builder converts fluid properties to geo units and checks datum pressure/BHP within PVT range and constant region IDs within available tables; imported/deck-derived models retain these as warnings. OPM Parser, EclipseState, Schedule and SummaryConfig run in a separate process (300-second timeout). Validated status means parsing succeeded, not physical correctness or convergence. See <a href="https://github.com/agugun/arsnt/blob/98fd33c3453bdb62a03f4629b2ab4dddedd4a591/arsnt/deck/build.py#L33-L168"><u>build.py</u></a> and <a href="https://github.com/agugun/arsnt/blob/98fd33c3453bdb62a03f4629b2ab4dddedd4a591/arsnt/core/schema.sql#L675-L749"><u>schema.sql</u></a>.</p></th>
<th>Writes the deck spec from the study requirement; reads cross-model checks</th>
</tr>
<tr>
<th>5. Run history period</th>
<th>Simulate the produced period</th>
<th><p>Run agent</p>
<p>Source-verified execution. SimService checks validated status, accepted initialization and max_parallel (default 2); stores PID/log/SMSPEC and forwards study options. <a href="https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/sim/runner.py"><u>runner.py</u></a> prefers Flow and falls back to opm.simulators if the executable is missing; the fallback takes no binary options. It copies DATA, links sibling inputs, logs stdout/stderr and flags a possible stall after 120 s without output. wait returns still running on timeout. Normal tracked execution requires return code 0 and SMSPEC. When recovering a run after restart, Core verifies process identity and checks the Flow log for completion. A partial run is recorded as failed, with its last progress in the run note. The memory guard for automatic views uses 3,000 bytes per cell versus Linux MemAvailable, excluding swap, and is bypassed when memory cannot be read; not a full-run guarantee. See <a href="https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/servers/sim_server.py#L50-L193"><u>sim_server.py</u></a>, runner.py and <a href="https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/sim/memory.py"><u>memory.py</u></a>.</p></th>
<th>Runs, watches progress, diagnoses failures, compares runs</th>
</tr>
<tr>
<th>6. History match</th>
<th>Simulated and measured history differ</th>
<th>History matcher</th>
<th>Picks parameters, plans sensitivities, judges proposals before you see them</th>
</tr>
<tr>
<th>7. Confirm the match</th>
<th>Prove the rebuilt deck reproduces the proposal</th>
<th>History matcher</th>
<th>Coordinates the modelers' new versions and the confirming run</th>
</tr>
<tr>
<th>8. Predict</th>
<th>Forecast under future controls</th>
<th>Run agent, results viewer</th>
<th>Runs the forecast and presents it; no gate yet</th>
</tr>
</thead>
<tbody>
</tbody>
</table>

**Workflow terminology**

The eight architecture stages group the eleven engineering steps in the User Guide: data preparation; construction of the geo, fluid, reservoir and well models; review and approval; deck building and initialization; history run; history matching; prediction; and results delivery. The two descriptions are different views of the same workflow, not separate pipelines. Model dependencies determine which work can proceed; reservoir modeling depends on the approved geo grid. This description does not promise automatic parallel scheduling.

## Code structure and framework

The system is one Python package (`arsnt`, Python 3.11+) with four MCP servers. Client profiles expose role-specific tools. Local users can also invoke the `arsnt` CLI. Review workspace and shell permissions separately from the MCP profiles.

![Code structure · 6 layers, AI above the tool boundary, code below](images/developer-guide-003-44bb901ac16a.png)

*Figure D-3. Code structure · 6 layers, AI above the tool boundary, code below*

Code structure · 6 layers, AI above the tool boundary, code below

Read top to bottom: you talk to agents in Claude Code; agents call tools; tools call the package; the package uses the engines and stores everything in SQLite and the file store.

**Framework choices**

| Concern | Framework or tool | Why |
|----|----|----|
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
|----|----|
| `arsnt/core/` | Schema (base and generated triggers), db, config, errors, files, models, review, studies |
| `arsnt/data/` | Inbox loading, checks, file formats, the study data store with checksums, deck and study input |
| `arsnt/fluid/`, `geo/`, `res/`, `well/`, `pvt/` | One pipeline per model kind; NeqSim engine |
| `arsnt/validators/` | Fluid, geo, res and well rules, run by the agent and again by the data server |
| `arsnt/deck/` | Renderer, builder, initialisation view, importer, round trip, deck comparison |
| `arsnt/sim/`, `arsnt/hm/` | Flow runner and progress; history matching |
| `arsnt/servers/` | `data_server`, `pvt_server`, `sim_server`, `hm_server` |
| `arsnt/notebooks/`, `reports/` | QC notebook templates and check libraries, HM report; static reports |
| `arsnt/cli.py`, `setup.py`, `workspace.py`, `doctor.py`, `viewer.py`, `maintenance.py`, `release.py` | CLI, workspace setup and management, health check, ResInsight launcher, backup and clean, which release or channel is installed |
| `arsnt/skills/` | One `SKILL.md` per agent, plus `study`, `opm-doctor` |
| `tests/`, `testing/` | pytest suite; engineer-facing scenarios |
| `tools/` | Install and upgrade (`get.sh`, `install.sh`, `upgrade.sh`), the `arsnt` launcher, `release.sh`, workspace, ResInsight, open data and schema scripts; `deb/` builds, signs and checks the apt package |
| `.github/workflows/` | `tests.yml` (every pull request and push to `main`), `pr-issue.yml` (the issue check), `release.yml` (the GitHub release for each `vX.Y.Z` tag), `wiki.yml` (wiki publication), docs-publication.yml (guide conversion), install-ubuntu.yml and install-windows.yml (installation checks) |
| `docs/` | `releasing.md` and the design notes in `design/` |

**How an agent is put together.** `arsnt setup` writes, for each agent, a definition file naming its data-server profile and any engine server, and copies its skill. The skill says how to do the stage's job; the profile decides which tools it can call; the database triggers decide what it may change. Adding an agent therefore means: a skill, a profile in `servers/data_server.py`, an entry in `setup.py`, its pipeline and validator in the package, and its tests.
