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

## Open-source tools before the deck

Flow runs the deck, but each input in it comes from its own discipline, and each discipline has a mature open-source tool. The system builds on these tools rather than replacing them.

**[pandas](https://pandas.pydata.org/)** and **[openpyxl](https://openpyxl.readthedocs.io/)** read the tables that arrive as CSV or Excel: tops, the well table, surveys, perforations, controls and production history, and the PVT lab report and SCAL workbooks. The data manager recognises each table by its content and maps its column names (WELL, EASTING, TVDSS …) to one standard before loading it. A name may carry its unit ("Oil (Sm3)", "Gas \[Sm3\]"): it matches on the name, and the unit is kept with the table's source. A table it can't place is a warning naming the closest kind of table and the columns it lacks.

**[lasio](https://lasio.readthedocs.io/)** reads LAS well logs. The data manager uses it to recognise each LAS file in the inbox and catalogue its curves; the geo modeler uses it to read porosity, permeability and shale volume at each well before upscaling them to the well's cells.

**[GSTools](https://geostat-framework.readthedocs.io/projects/gstools/)** does geostatistics. The geo modeler krigs each surface through the well tops with it (ordinary kriging, or inverse distance with fewer than 3 wells), then krigs porosity, permeability and NTG between the wells. Its QC report checks how well the wells predict each other (leave one well out).

**[segyio](https://segyio.readthedocs.io/)** reads SEG-Y files. The data manager uses it to catalogue each seismic file with its number of traces, samples and sample interval; a file it can't read is still kept, and a warning says why.

**[NeqSim](https://equinor.github.io/neqsim/)** is a fluid-thermodynamics library from Equinor. The fluid modeler uses it, through the PVT server, to turn a PVT lab report into black-oil tables. It splits the heavy fraction into pseudo-components, tunes an equation of state (Peng-Robinson by default, or PR78 or SRK, with a volume shift) until the saturation pressure matches the lab within tolerance and, when the default viscosity model misses the lab's oil viscosity, fits the LBC viscosity model's coefficients to it, then simulates the oil, gas and water properties over the pressure range and writes PVTO, PVDG, PVTW and DENSITY. When the lab's differential liberation shows the oil's Bo or Rs outside tolerance, it also regresses the equation of state to it: the methane / heavy-fraction interaction, the heavy fraction's molar mass and the pseudo-components' critical temperature and pressure, within bounds, each listed in the model's assumptions. With no DL, a measured separator GOR and Bo at the bubble point take its place: the light ends are recombined with the oil until the GOR matches, then the equation of state is regressed the same way if the GOR or Bo still misses.

**arsnt's own code** covers the steps that have no open-source tool. It builds the corner-point grid (each zone split into its layers on vertical pillars), the res model (Corey SCAL tables, contacts, regions and aquifers on the geo grid) and the well model (trajectories and perforations placed in grid cells, with the history and the controls). Like the tools, it is deterministic, and each model's QC report checks what it built.

**[Jupyter](https://jupyter.org/)** is where QC happens. Every fluid, geo, res and well version gets a QC notebook, run without a person and exported to the HTML report you review; your approval is tied to that exact report. A modeler can also write an investigation notebook to dig into one finding. The notebooks' charts are [Plotly](https://plotly.com/python/), so they are interactive, and the review workbench draws its views with it too.

**The [OPM parser](https://opm-project.org/)** (opm.io) is the same parser Flow uses. The deck builder parses every deck it writes, so a deck is stored as validated only if Flow will read it. The deck importer uses it to read an existing OPM or Eclipse deck into models, and the run agent and history matcher use it to read a run's summary vectors.

**[SciPy](https://scipy.org/)** is Python's scientific library. The history matcher uses its bounded least-squares search to find the parameter values that bring a run closest to the measured history, within the ranges you set.

**[ResInsight](https://resinsight.org/)** is OPM's 3D viewer. The results viewer opens a geo version's static view, a deck's initial state or a finished run in it, with the run's summary vectors beside the grid.

None of these tools talks to the others. Each has its own inputs, units and conventions, and getting one tool's output into the next one's input, on the same grid and in the same units, is usually done by hand and checked by eye. That joining is the work the agents take over (How it fits together). The numbers still come from these tools, never from the agents.

## An agentic AI approach

A large language model (LLM), such as Claude, reads and writes text: it can read a lab report, a log header or an error message, and explain or reformat what it finds. On its own it answers one prompt and stops. **Agentic AI** puts the model in a loop that works toward a goal: it plans the next step, calls tools, reads what they return and decides again, until the goal is met or it needs a person. Anthropic describes this pattern, and when to use it, in [Building effective agents](https://www.anthropic.com/research/building-effective-agents). The tools an agent may call are exposed through the [Model Context Protocol (MCP)](https://modelcontextprotocol.io/docs/getting-started/intro), an open standard for connecting AI models to data and tools. This system serves its agents' tools with the [MCP Python SDK](https://modelcontextprotocol.io/), and each agent sees only the servers and tools of its own job. [Claude Code](https://code.claude.com/docs/en/overview) runs such agents, each with its own instructions and tools ([subagents](https://code.claude.com/docs/en/sub-agents)).

**What it means for you and the business.** For the engineer, the agents take the routine work around each step: reading and renaming field data, finding what is missing, writing the QC reports, and rebuilding after a review comment. Your time goes to the decisions only you can make, at the points where the system stops for them. For the business, a study becomes traceable and repeatable. Every model version has its QC report and the reason for each change, every write and decision is in the audit log, and the same steps run the same way from one study to the next. Missing data and inputs that disagree show up at the start, not when a run fails.

## How it fits together

**The objective.** ARSNT runs this workflow on free and open-source software and its own custom logic, with agentic AI as the integrator and orchestrator. The open-source tools and ARSNT's code do the engineering and every calculation; the agents join them into one workflow and do the coordination around them; you make the decisions. No commercial simulator or licence is needed.

The parts above meet in one product. The workflow in the table has eleven steps, and Flow needs every input from them to agree with the others (OPM Flow: the simulation engine). Most of a study's effort is therefore coordination, not computing: finding which data is missing, reformatting tables, chasing who owns a change, re-running QC and writing down why. That is the judgement work agents do well (An agentic AI approach): they read messy field data, decide what comes next, explain findings and act on review comments. They also join the open-source tools into one chain from the inbox to a run (Open-source tools before the deck). The calculations stay in those tools and deterministic code, and you approve every model.

The OPM agent suite (`arsnt`, version 0.5.0) automates the workflow above: it takes you from raw field data to a validated, simulated and history-matched OPM Flow deck. Work goes through a **study**: one simulation activity with a specific goal, worked through by all the agents in order. How it is built and run is in the [ARSNT — Developer Guide](Developer-Guide).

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

**Your decisions.** The application gives each step in the table to an agent and stops at the decisions that are yours: approving each model, accepting the deck's initial state, and accepting a history-match proposal. Nothing reaches a deck, a run or a model change without them.

Everything is stored in one SQLite database with a file store beside it, and every write is in its audit log. Approvals go through a separate reviewer server that only your own review session has, so no agent can approve its own work.

**In scope (version 0.5.0)**

- Black-oil models: oil, gas and water, built from a PVT lab report
- Corner-point grids from well tops and LAS logs
- Analytical aquifers (Fetkovich and Carter-Tracy)
- History matching of geo, SCAL and aquifer parameters
- Importing existing OPM or Eclipse black-oil decks as a study

**Out of scope (this version)**

- Compositional, thermal, solvent, polymer, foam and brine models
- CO2 and hydrogen storage, and biofilm models

The deck importer stops when a deck uses one of these, and says which feature it found.

## Terminal or Claude

Every step works from the terminal alone; Claude adds the reading, writing and judgement around the steps. In the terminal you prepare each input yourself and move the study along; with Claude the agents do that, and you review and decide.

| Step | In the terminal: you prepare | With Claude: the agent does |
| --- | --- | --- |
| Load the data | `arsnt data check`, `arsnt data load`. You put the files in the inbox and fix what is missing. | The data manager finds files by the name you say, explains what is missing and why, and answers the modelers' data requests. |
| Fluid model | `arsnt fluid template`, `arsnt study build fluid`. You type the lab report into the template and choose the options. | The fluid modeler chooses the options from your description, investigates each QC finding, and answers your comments in its next version. |
| Geo and res models | `arsnt study build geo` / `res`. You write `geo.json` and `res.json`. | The geo and res modelers write the spec from your words, reply in the review workbench, preview a change and propose it for you to accept. |
| Well model | `arsnt study build well`. You prepare the well, survey, perforation and control tables. | The well modeler builds from your description, and turns a review comment about the wells into a data request. |
| Review | `arsnt review list`, `open`, `comment`, `approve`, `reject`. Comments wait until you act on them. | The modelers answer your comments in threads, with views and investigation notebooks. |
| Deck and run | `arsnt study build deck`, `arsnt study run`, `arsnt runs`. | The deck builder and run agent build, run, watch and compare, and explain what they find. |
| History matching | `arsnt hm …`. You choose the parameters, ranges and cases. | The history matcher sets it up, runs the sensitivities, reads them and proposes a match for you to accept. |
| The study | `arsnt study status`, `arsnt study task`. You hand each task on. | The `study` skill gives each agent its ready task. |

**What stays the same.** Every number comes from ARSNT's tools, never from the AI. Only you approve or reject a model: the database refuses an agent. Agents read back before changing data or starting a run, and wait for your yes. Both ways use the same database and files, so you can switch between them in the middle of a study.

## AI tools

The agents run in Claude Code by default. Three other AI tools run them too, each with a personal plan signed in with your own account: add `--client copilot`, `--client codex` or `--client antigravity` to `arsnt workspace create` (repeat it, or comma-separate, for several), or to `arsnt workspace update` for a workspace you already have. Setup writes that tool's files beside Claude Code's, and a later update refreshes them. ARSNT aims at personal plans; company setups (Copilot Business or Enterprise, Vertex AI) aren't tested.

**Choosing a tool.** Use the one you already have a plan for: Claude (Claude Code), GitHub Copilot, ChatGPT (through Codex CLI) or Google (through Antigravity CLI). One is enough; each runs the whole workflow on its own, and you can add another later with `arsnt workspace update --client`. Copilot's model picker also offers models from several companies, depending on your Copilot plan.

| AI tool | Plan | What setup writes | Each role kept to its own servers |
| --- | --- | --- | --- |
| Claude Code | a Claude plan, or an Anthropic API account | `.mcp.json`, `.claude/agents`, `.claude/skills`, `CLAUDE.md` | yes |
| GitHub Copilot in VS Code (agent mode) | Copilot Free or Pro, signed in with GitHub | `.mcp.json`, `.github/agents`, `.agents/skills`, `AGENTS.md` | yes |
| Codex CLI | a ChatGPT plan (`codex login`) | `.codex/config.toml`, `.codex/agents`, `.agents/skills`, `AGENTS.md` | no: every role sees every server |
| Antigravity CLI (`agy`) | a personal Google account | `.agents/mcp_config.json`, `.agents/agents`, `.agents/skills`, `AGENTS.md` | no: every role sees every server |

**Installing the tool.** Install it and sign in with your own account before the first start:

- **Copilot:** VS Code with the GitHub Copilot Chat extension; sign in to GitHub in VS Code.
- **Codex:** Node.js 20 or newer, then `npm install -g @openai/codex` and `codex login` with your ChatGPT account. If Codex refuses its default model on your plan, choose another with `/model`.
- **Antigravity:** the installer from antigravity.google (read it before you run it), then start `agy` and sign in with your Google account.
- **On Windows (WSL):** install the CLIs inside Ubuntu, not in Windows: a Windows copy runs outside WSL and can't start ARSNT's servers. For Copilot, use VS Code on Windows with its WSL extension, and open the workspace from the Ubuntu terminal with `code <workspace>`, so the servers run in WSL.

**One set of rules.** `AGENTS.md` holds the same rules as `CLAUDE.md`, and each tool gets one agent per role, as Claude Code does. Where a tool can't keep a role to its own servers, the role's instructions name them. What matters most doesn't depend on the tool: no agent can approve or reject a model (the reviewer server is never in the workspace, and `arsnt review approve` needs a person at a terminal), numbers come only from ARSNT's tools, and agents read back before changing data.

**The first start.** Each tool asks once before it uses the workspace:

- **Copilot:** open the workspace folder in VS Code, trust it, and allow the MCP servers when Chat asks. The roles are in Chat's agent list.
- **Codex:** start `codex` in the workspace and trust the folder (or `codex --trust`): Codex loads a workspace's servers only from a trusted folder. Setup lets Codex's sandbox use the network in this workspace (`.codex/config.toml`), since the QC notebooks hang without it; commands Codex runs there can then reach the internet.
- **Antigravity:** start `agy` in the workspace and trust it. It asks the first time each server's tools are used: allow them for the project.

**Not supported.** Gemini CLI no longer takes a personal Google sign-in and sends its users to Antigravity CLI: use `--client antigravity`. ChatGPT on the web or desktop and Microsoft 365 Copilot can't run local MCP servers, so the agents' data would have to be put online.

**Your review session.** Approve and reject from your own session with the reviewer server (`reviewer-mcp.json`, never in the workspace), or with `arsnt review` in a terminal. Setup prints how to add the reviewer server to each tool.

**What it costs.** The terminal needs no AI service and keeps everything on your machine. With an AI tool, what the agents read (tool results, the documents they open) goes to that tool's company: Anthropic for Claude, GitHub for Copilot, OpenAI for Codex, Google for Antigravity. Each tool needs its own plan (see AI tools).
