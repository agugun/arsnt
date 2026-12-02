Four servers expose fixed tools. Each agent gets only its own data-server profile, and the approve tool is never given to an agent.

| Server | Tools | Used by |
| --- | --- | --- |
| PVT engine (`opm-pvt`, NeqSim) | characterize, saturation\_pressure, simulate\_separator, simulate\_cce, simulate\_dl, simulate\_viscosity, tune, generate\_black\_oil | Fluid modeler |
| Data server (`opm-data-<profile>`) | One profile per agent: models, study board, study data, review feedback, QC notebooks (profiles below) | Every agent; the reviewer profile only in your own client |
| Simulation (`opm-sim`) | run\_simulation, job\_status, wait, store\_results, query\_results, compare\_runs, list\_runs, resolve\_run, resolve\_deck, debug\_simulation | Run agent, deck importer |
| History matching (`arsnt-hm`) | hm\_observations, hm\_misfit, hm\_report, hm\_targets, hm\_setup, hm\_resolve, hm\_base, hm\_sensitivity, hm\_status, hm\_stop, hm\_cases, hm\_case, hm\_match\_report, hm\_optimise, hm\_propose, hm\_proposal, hm\_confirm | History matcher |

`submit_for_review` re-runs the validator server-side and only then moves a version to `qc_ready` (or approves it at once when auto-approve is on).

## Server architecture

![MCP server architecture · 2 clients, 3 servers, 3 resources](images/mcp-server-architecture-2-clients-3-servers-3-resources.png)

The PVT server only computes, the simulation server runs OPM Flow and stores results, and the data server is the only way to write models; the reviewer profile runs only in your own client.

## Server design

All four servers are Python processes on the official MCP Python SDK (`mcp` 2.x, `MCPServer`), launched over stdio by the client and sharing one core package. Engine servers compute; only the data server, the simulation server and the history-matching server (its own hm\_\* tables) write to the database.

**Package layout**

```
arsnt/
  core/         schema (base + generated triggers), db, config, models, review, studies
  data/         study data: inbox load, checks, store (checksums), deck and study input
  validators/   fluid, geo, res, well rules
  servers/      data_server, pvt_server, sim_server, hm_server (MCP)
  pvt/          NeqSim engine
  fluid/ geo/ res/ well/   the modelers' pipelines; geo/static_view (the static model for ResInsight)
  deck/         renderer, builder, init_view (time zero), importer, round trip, deck comparison
  notebooks/    QC notebook templates (fluid, geo, res, well) and the HM report, check libraries, headless runner
  reports/      static QC pages, model views of deck data
  sim/          Flow runner and progress
  hm/           history matching: observations, misfit, parameters, variant jobs, proposals
  hello/        demo models
  doctor.py  setup.py  viewer.py  maintenance.py (backup, clean)  cli.py
skills/         one SKILL.md per agent, plus study, hello, opm-doctor
tools/          install.sh, create_workspace.sh, install_resinsight.sh, fetch_open_data.sh
testing/        scenarios to follow by hand or by script
```

**Permission profiles.** The data server registers only the tools of the profile it was started with, so an agent cannot even see tools outside its role.

| Profile | Tools visible | Started by |
| --- | --- | --- |
| fluid, geo, well | Writer tools on its own kind (register\_file, create\_version, update\_draft, write\_tables, run\_validator, submit\_for\_review, return\_to\_draft); study board; study data (read only); review feedback; QC notebooks | Each modeler |
| res | As the modelers, QC notebooks included; also reads geo models, the grid it builds on | Res modeler |
| import | Writer tools for all four kinds (imported drafts) | Deck importer |
| data | load\_study\_data, load\_deck\_data, load\_study\_input; study data; study board | Data manager |
| deck | Read approved models, create\_deck, add\_deck\_file, set\_deck\_status, init\_study; study board | Deck builder |
| run, view | Read decks; study board | Run agent, results viewer |
| hm | Read models and decks, init view, study data; study board (its `match` task). Requests to the modelers are raised only when the engineer accepts a proposal | History matcher |
| reviewer | list\_pending\_reviews, get\_qc\_report, approve, reject, add\_review\_comment, accept/reject the initial state, review feedback, study data; accepts or rejects match proposals (`arsnt review hm`) | Your own client only, never in an agent's config |

**Conventions**

- **Large data never travels in tool messages.** Arrays and include files are written to the file store; tools pass file ids and paths.
- **Structured errors.** Tools return `{code, message, details}`, e.g. `VALIDATION_FAILED` with the list of failed rules, so the agent can fix and retry.
- **Engines don't persist.** The PVT server returns tables; the fluid modeler passes them to the data server's `write_tables`. Swapping NeqSim later touches one server.
- **PVT server state.** The JVM starts once per process; characterised fluids are cached by a `fluid_handle` so tuning steps don't rebuild them.
- **Simulation jobs.** Each run is an OPM Flow subprocess, capped by `max_parallel` in config. Status, log paths and summary vectors go to `runs` and `results` tables.
- **Audit.** Every write tool call is logged to an `audit_log` table (tool, profile, arguments hash, time); approvals also stay in their append-only table.

**Config (`arsnt.toml`):** `[paths]` database, file store, `flow_bin` (a release Flow); `[defaults]` unit system and EOS options; `[tolerances]`; `[simulation] max_parallel`; `[debug]` OPM source root, Debug flow and VS Code; `[study] auto_approve`; `[viewer] resinsight_bin`; `[qc] report` (notebook or html) and `timeout_s`.

**Runtime:** Ubuntu, Python 3.11+ in a venv made from the system Python, Java 17+ for NeqSim, OPM Flow from the OPM Ubuntu packages, a Jupyter kernel of the same venv for the QC notebooks, ResInsight for viewing. The test suite runs against scratch databases and never sees the user's default workspace; with the open decks it also runs the SPE1, SPE9 and Norne round trips.

**Install and folders.** A release installs with `tools/get.sh` (into `~/arsnt`), a clone with `tools/install.sh`; both make the install's `.venv` and put the `arsnt` launcher in `~/.local/bin`. `arsnt workspace create` makes a workspace, and `arsnt workspace update` refreshes one after an upgrade, keeping its config and data. Code and data live apart, following the XDG folders: the install and its `.venv`; `~/.local/bin/arsnt`; `~/.local/opt/ResInsight`; `~/.local/share/arsnt/open-data` and `backups`; `~/.config/arsnt` (the default workspace link, the known workspaces, the modes); the workspace (`~/opm-agents`: config, database, file store, `.mcp.json`, `.claude/`, `CLAUDE.md`). The workspace's MCP servers run its install's venv by absolute path. Its `.claude/settings.json` allows `arsnt` and the workspace's servers, asks before `arsnt clean`, `arsnt workspace` and `arsnt mode`, and never includes the reviewer. Details are in Installation details, under System details.

**Upkeep.** `arsnt backup` puts a consistent copy of the database (SQLite online backup), the config and a manifest in one archive, with `--files` for the file store. `arsnt clean` lists, then with `--yes` removes, three things, and only inside the file store: failed runs' outputs (their rows stay), older imports with no approved model, and the views (remade when opened).
