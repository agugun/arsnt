## Reservoir simulation

Reservoir simulation predicts how oil, gas and water move through a reservoir and into the wells over time. The reservoir is split into a grid of cells; each cell holds its rock properties and fluids, and the simulator solves the flow between cells, time step by time step, under the wells' controls. Engineers use it to plan field development, test injection and well strategies, and forecast production. For a general definition, see [Reservoir simulation](https://en.wikipedia.org/wiki/Reservoir_simulation) on Wikipedia; the open-source [OPM Flow manual](https://opm-project.org/?page_id=955) gives the model equations that Flow solves.

A study takes field data to a forecast in eleven steps, listed in order in the table below. For each step it shows which model it belongs to, its usual name in the reservoir simulation workflow, and what this application does in it. The static model describes the rock; the dynamic model adds the fluids, the rock-fluid behaviour and the wells, and is then run. History matching loops back: when the run doesn't match, the model changes and runs again. [Reservoir modeling](https://en.wikipedia.org/wiki/Reservoir_modeling) covers building the model from the data; history matching (adjusting the model until the simulation reproduces the field's past performance) is part of [Reservoir simulation](https://en.wikipedia.org/wiki/Reservoir_simulation).

| Step | Model | Reservoir simulation workflow | In this application |
| --- | --- | --- | --- |
| 1 | Data | Data gathering | You put the data in the study inbox; the data manager loads it and says what each modeler is missing |
| 2 | Static | Structure and grid | The geo modeler builds surfaces from the well tops and a corner-point grid with layers per zone on vertical pillars (faults come only from an existing deck or an imported grid), or imports a grid made in other software |
| 3 | Static | Rock properties | The geo modeler fills porosity, permeability and NTG from the LAS logs; you review its QC report and approve |
| 4 | Dynamic | Fluid (PVT) | The fluid modeler tunes a NeqSim EOS to the lab report and writes black-oil tables (PVTO, PVDG, PVTW, DENSITY); you approve |
| 5 | Dynamic | Rock-fluid and initial conditions | On the geo grid, the res modeler sets relative permeability and capillary pressure per SATNUM, rock compressibility, contacts and initial pressure, regions and aquifers; you approve |
| 6 | Dynamic | Wells | The well modeler builds trajectories, perforations, production and injection history and prediction controls; you approve |
| 7 | Dynamic | Simulation deck | The deck builder joins the four approved models into one OPM deck and checks it with the OPM parser |
| 8 | Dynamic | Initialisation | You accept the deck's initial state |
| 9 | Dynamic | Simulation run | The run agent runs the history in OPM Flow |
| 10 | Dynamic | History match | The history matcher tunes geo, SCAL and aquifer parameters to the observed data and proposes new model versions (back to steps 3 to 6); you accept |
| 11 | Dynamic | Prediction | The forecast run; results in ResInsight |

## OPM Flow: the simulation engine

OPM Flow is the open-source reservoir simulator of the [Open Porous Media (OPM) project](https://opm-project.org). Flow needs many inputs before it can run: the grid and its rock properties (the static model), the fluid PVT tables, relative permeability and capillary pressure, rock compressibility, contacts and initial pressure, regions and aquifers, and the wells with their history and controls. All of these are written into one text file, the **deck** (`.DATA`), in fixed keyword sections (RUNSPEC, GRID, PROPS, REGIONS, SOLUTION, SUMMARY, SCHEDULE). Every piece must agree with the others: the same grid, the same unit system, completions in cells that exist. Flow also initialises the deck: a short step at time zero gives the initial pressures, saturations and fluids in place, which you look at and accept before the full run. Building and keeping that deck consistent is most of the work in a study.

Each input in the deck comes from a mature open-source tool (pandas, lasio, GSTools, NeqSim, Jupyter, the OPM parser, SciPy, ResInsight), or from ARSNT's own code where no tool exists. The Developer Guide (Open-source tools) says what each one does.

## An agentic AI approach

A large language model (LLM), such as Claude, reads and writes text: it can read a lab report, a log header or an error message, and explain or reformat what it finds. On its own it answers one prompt and stops. **Agentic AI** puts the model in a loop that works toward a goal: it plans the next step, calls tools, reads what they return and decides again, until the goal is met or it needs a person. Anthropic describes this pattern, and when to use it, in [Building effective agents](https://www.anthropic.com/research/building-effective-agents). The tools an agent may call are exposed through the [Model Context Protocol (MCP)](https://modelcontextprotocol.io/docs/getting-started/intro), an open standard for connecting AI models to data and tools. This system serves its agents' tools with the [MCP Python SDK](https://modelcontextprotocol.io/), and each agent sees only the servers and tools of its own job. [Claude Code](https://code.claude.com/docs/en/overview) runs such agents, each with its own instructions and tools ([subagents](https://code.claude.com/docs/en/sub-agents)).

**What it means for you and the business.** For the engineer, the agents take the routine work around each step: reading and renaming field data, finding what is missing, writing the QC reports, and rebuilding after a review comment. Your time goes to the decisions only you can make, at the points where the system stops for them. For the business, a study becomes traceable and repeatable. Every model version has its QC report and the reason for each change, every write and decision is in the audit log, and the same steps run the same way from one study to the next. Missing data and inputs that disagree show up at the start, not when a run fails.

## How it fits together

**The objective.** ARSNT runs this workflow on free and open-source software and its own custom logic, with agentic AI as the integrator and orchestrator. The open-source tools and ARSNT's code do the engineering and every calculation; the agents join them into one workflow and do the coordination around them; you make the decisions. No commercial simulator or licence is needed.

The parts above meet in one product. The workflow in the table has eleven steps, and Flow needs every input from them to agree with the others (OPM Flow: the simulation engine). Most of a study's effort is therefore coordination, not computing: finding which data is missing, reformatting tables, chasing who owns a change, re-running QC and writing down why. That is the judgement work agents do well (An agentic AI approach): they read messy field data, decide what comes next, explain findings and act on review comments. They also join the open-source tools into one chain from the inbox to a run (above, and Developer Guide › Open-source tools). The calculations stay in those tools and deterministic code, and you approve every model.

The OPM agent suite (`arsnt`) automates the workflow above: it takes you from raw field data to a validated, simulated and history-matched OPM Flow deck. Work goes through a **study**: one simulation activity with a specific goal, worked through by all the agents in order. How it is built and run is in the [ARSNT — Developer Guide](Developer-Guide).

**The agents.** Ten agents, one per job. Each reaches the system only through its MCP servers: its own profile of the data server, so it sees only its own tools, and for some agents a calculation server.

| Workflow step | Agent | MCP servers | What it does |
| --- | --- | --- | --- |
| 1 Data gathering | Data manager | Data | Loads the inbox into the database and says what each modeler is missing |
| 2–3 Static model | Geo modeler | Data | Builds the surfaces, the corner-point grid and the rock properties (faults only when the geo model comes from an existing deck or is imported), or imports a grid made in other software (GRDECL, EGRID, RESQML) |
| 4 Fluid (PVT) | Fluid modeler | Data, PVT (NeqSim) | Tunes the EOS and writes the black-oil tables |
| 5 Rock-fluid and initial conditions | Res modeler | Data | SCAL, rock compressibility, contacts, regions and aquifers on the geo grid |
| 6 Wells | Well modeler | Data | Wells, surveys, perforations, history and controls |
| 7 Simulation deck | Deck builder | Data | Joins the approved models into one validated OPM deck |
| 7 (from a deck) | Deck importer | Data, simulation | Turns an existing deck into models for review and checks the round trip |
| 8–9 Initialisation and run | Run agent | Data, simulation (OPM Flow) | Runs the deck, stores and compares the results |
| 10 History match | History matcher | Data, history match | Measures the misfit, runs variants and proposes new model versions |
| 11 Prediction | Results viewer | Data | Opens the runs in ResInsight |

**Your decisions.** The application gives each step in the table to an agent and stops at the decisions that are yours: starting each study, approving each model, accepting the deck's initial state, and accepting a history-match proposal. Nothing reaches a deck, a run or a model change without them.

Everything is stored in one SQLite database with a file store beside it, and every write is in its audit log. You make the approvals yourself, at a terminal (Approving a model), so no agent can approve its own work.

**In scope**

- Black-oil models: oil, gas and water, built from a PVT lab report
- Corner-point grids from well tops and LAS logs
- Analytical aquifers (Fetkovich and Carter-Tracy)
- History matching of geo, SCAL and aquifer parameters
- Importing existing OPM or Eclipse black-oil decks as a study

**Out of scope (this version)**

- Compositional, thermal, solvent, polymer, foam and brine models
- CO2 and hydrogen storage, and biofilm models

The deck importer stops when a deck uses one of these, and says which feature it found.

## Data and privacy

**ARSNT sends nothing anywhere.** The database, the file store, the tools the agents call (MCP servers) and the review workbench all run on your machine. The workbench answers only your own computer (`127.0.0.1`). ARSNT connects out only when you ask it to: `arsnt samples fetch` downloads the sample data from its sources, and an upgrade downloads the new release.

**An AI tool sees what its agents read.** When you work with an AI tool, what an agent reads goes to that tool's provider: your messages, the results of the tools it calls, and the files it opens. That happens under your plan's terms.

| AI tool | Provider |
| --- | --- |
| Claude Code | Anthropic |
| GitHub Copilot | GitHub (Microsoft) |
| Codex CLI | OpenAI |
| Antigravity CLI | Google |

Before you give an agent confidential data (a field's logs, reports or production), check your company's AI policy and the data terms of your plan. A company plan's terms often differ from a personal one's.

**For confidential data, work in the terminal.** Every step has an `arsnt` command (Command reference), and the terminal needs no AI tool: nothing leaves your machine. You can also switch in the middle of a study: both ways work on the same database.

QC reports exported as HTML load display scripts (MathJax, require.js) from a public CDN when you open them. That sends no data, but offline they don't display fully.

## Can you trust the results?

Every number comes from OPM Flow, NeqSim or ARSNT's tested Python, never from the AI. To check ARSNT on your own machine, run its test cases on the sample data with `arsnt verify all` (Check it yourself). Each release's own report is attached to the release, and the Test Cases document describes each case and its references.

ARSNT supports engineering work; it doesn't replace engineering judgement. A qualified engineer should check its results before they are used for a decision. ARSNT comes with no warranty (sections 15 and 16 of the GPL).

## What it costs

ARSNT and the engines it runs (OPM Flow, NeqSim, ResInsight) are free and open source. The only cost is the AI tool, if you use one: a Claude plan or API account, or your company's Copilot, ChatGPT or Google plan. The terminal needs none.

## Credits and licences

ARSNT is free software under the GNU General Public License v3.0 or later, the same terms as OPM. You may use, change and share it. Anything you distribute that builds on it must be under the same licence, with its source.

It is built on open-source software only:

- OPM Flow and opm-common (GPL-3.0)
- NeqSim (Apache-2.0), on OpenJDK (GPL-2.0 with the Classpath exception)
- ResInsight (GPL-3.0)
- lasio (MIT)
- GSTools and segyio (LGPL-3.0)
- numpy, scipy, pandas, Jupyter, Plotly and the MCP SDK (BSD, MIT or Apache-2.0)

The sample data is downloaded from its sources and never redistributed by ARSNT, and each set keeps its own terms. `arsnt samples list -v` shows each one's licence and credit.

| Data | Licence | Credit |
| --- | --- | --- |
| SPE1, SPE3, SPE9, SPE10 Model 2 and Norne decks (opm-tests) | ODbL (SPE10's properties: public domain) | OPM, the Open Porous Media initiative; SPE10: Christie and Blunt, SPE 72469 |
| Volve's deck and raw data (from Equinor's share on Databricks, with your own login) | Equinor Open Data Licence (based on CC BY 4.0): credit required, may not be sold | Equinor and the former Volve licence partners (ExxonMobil Exploration & Production Norway AS, Bayerngas Norge AS) |

ARSNT uses only sample data with clear terms, so each test case's input can be shared with its credit and its result reproduced (Case folders, in Learn with sample data). Anything you derive from Norne and share stays under the ODbL. If you publish work based on Volve, credit Equinor and the partners.

Eclipse and Petrel are trademarks of SLB, named only to say which files ARSNT reads and writes. ARSNT is not affiliated with SLB, Equinor or the OPM initiative.
