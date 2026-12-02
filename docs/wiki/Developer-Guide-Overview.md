Ten agents turn your data and descriptions into approved simulation inputs, then into OPM Flow decks, runs and ResInsight views, working through one **study** at a time. No model reaches a deck until a human approves it (or you switch on auto-approve). This guide is for developing and running the system: its architecture and internals, the development setup, tests, releases, and the IT side (installation, monitoring, backup, troubleshooting). It describes version 0.4.0 as built (ARSNT, the command `arsnt`). Using it as a reservoir engineer is in the [User Guide](User-Guide).

**Objective.** Run the reservoir simulation workflow on free and open-source software and ARSNT's own custom logic, with agentic AI as the integrator and orchestrator. Each part has one job, and new work goes where its job is:

| Part | Job | What it is |
| --- | --- | --- |
| Free and open-source software | Does the engineering | OPM Flow (simulation), the OPM parser (deck checks), NeqSim (PVT), lasio and GSTools (geomodelling), Jupyter, nbclient and Plotly (QC reports), ResInsight (viewing) |
| Custom logic | Fills the gaps between the tools | The `arsnt` package: corner-point grid, deck builder and importer, validators and QC checks, history matching, the study database and its approval rules |
| Agentic AI | Integrates and orchestrates | Claude Code agents: read messy field data, choose the next step and tool, call them through MCP, hand results along, explain findings; they never compute a number |
| The engineer | Decides | Approves models, initial states and history-match changes |

A new capability is an open-source engine if one does the job, custom logic if none does, and an agent's tool and skill so it can be orchestrated; never a calculation inside an agent's instructions.

**Scope:** black-oil models in OPM Flow. Compositional and CO2 storage come later.

**Design principles**

- **The database is the hub.** Agents never talk to each other; each reads and writes versioned records in one SQLite database.
- **The LLM interprets, code computes.** Agents turn descriptions into structured specs. Deterministic scripts and engines (NeqSim, OPM) do every number.
- **Validation is code, enforced twice.** Each agent runs its validator; the data server runs it again before anything is frozen for review.
- **Humans approve, agents propose.** Only an approval record written by a person moves a model to approved.
- **Everything is traceable.** Every deck names the exact fluid, geo, res and well versions it used, and every version names its source files.
