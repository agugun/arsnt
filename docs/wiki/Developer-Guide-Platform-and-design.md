## MCP servers and tools

![Developer Guide illustration 7](images/developer-guide-007-43e9bdad98f7.png)

*Figure D-7. MCP tool and profile boundaries.*

Four servers expose fixed tools. Each agent gets only its own data-server profile, and the approve tool is never given to an agent.

| Server | Tools | Used by |
|----|----|----|
| PVT engine (`opm-pvt`, NeqSim) | characterize, saturation_pressure, simulate_separator, simulate_cce, simulate_dl, simulate_viscosity, tune, generate_black_oil | Fluid modeler |
| Data server (`opm-data-<profile>`) | One profile per agent: models, study board, study data, review feedback, QC notebooks (profiles below) | Every agent; the reviewer profile only in your own client |
| Simulation (`opm-sim`) | run_simulation, job_status, wait, store_results, query_results, compare_runs, list_runs, resolve_run, resolve_deck, debug_simulation, scenario_create, scenario_list, scenario_build, scenario_run, scenario_compare | Run agent, deck importer |
| History matching (`arsnt-hm`) | hm_observations, hm_misfit, hm_report, hm_targets, hm_setup, hm_resolve, hm_base, hm_sensitivity, hm_status, hm_stop, hm_cases, hm_case, hm_match_report, hm_optimise, hm_propose, hm_proposal, hm_confirm | History matcher |

`submit_for_review` re-runs the validator server-side and only then moves a version to `qc_ready` (or approves it at once when auto-approve is on).

### Server architecture

![MCP server architecture · 2 clients, 3 servers, 3 resources](images/developer-guide-008-7d8ee13aa330.png)

*Figure D-8. Historical MCP schematic (two clients, three server kinds); see Figure D-7 and the current architecture in the text for v1.1.0.*

Historical illustration. ARSNT v1.1.0 supports four AI clients and four MCP server kinds: data, PVT, simulation and history matching. The data server uses role profiles.

The PVT server only computes, the simulation server runs OPM Flow and stores results, and the data server is the only way to write models; the reviewer profile runs only in your own client.

### Server design

All four servers are Python processes on the official MCP Python SDK (`mcp` 2.x, `MCPServer`), launched over stdio by the client and sharing one core package. Engine servers compute; only the data server, the simulation server and the history-matching server (its own hm\_\* tables) write to the database.

**Package layout**

    arsnt/
      core/         schema (base + generated triggers), db, config, models, review, studies
      data/         study data: inbox load, checks, store (checksums), deck and study input
      validators/   fluid, geo, res, well rules
      servers/      data_server, pvt_server, sim_server, hm_server (MCP)
      pvt/          NeqSim engine
      fluid/ geo/ res/ well/   the modelers' pipelines; geo/static_view (the static model for ResInsight); geo/grid_import (GRDECL, EGRID+INIT, RESQML into a geo version) and geo/cells (keyword reader, CornerGrid: cells located by x, y, z on any corner-point grid)
      deck/         renderer, builder, init_view (time zero), importer, round trip, deck comparison
      notebooks/    QC notebook templates (fluid, geo, geo_import, res, well) and the HM report, check libraries, headless runner
      reports/      static QC pages, model views of deck data
      sim/          Flow runner and progress, memory (will Flow fit: about 3 kB a cell, checked before the static and initialisation views)
      hm/           history matching: observations, misfit, parameters, variant jobs, proposals
      forecast/     forecast scenarios on a study's base deck (the forecast task)
      verify/       arsnt verify: the test cases on the sample data against references.json; agents.py, each AI tool's run and its safety checks
      samples/      sample data: the catalog (sources, licences, sha256), fetch and verify, derived.py, guided studies
      doctor.py  setup.py  viewer.py  maintenance.py (backup, clean)  cli.py
      workspace.py (workspace create, update)  reviews.py (the review workbench)  release.py (which release or channel)
      clients.py    the other AI tools' files: AGENTS.md, .agents/skills, their MCP config and agents
      wsl.py        Windows through WSL2: paths between the two sides
      skills/       one SKILL.md per agent, plus study, opm-doctor (in the package, so a pip install has them)
      launcher.py   the arsnt on PATH: runs the right install, arsnt mode (tools/arsnt links to it)
    tools/          install.sh, create_workspace.sh, check_wheel.sh (the wheel installed and checked away from the source tree), install_resinsight.sh, fetch_open_data.sh (now calls arsnt samples fetch opm-tests),
                    get.sh, upgrade.sh, release.sh, upgrade_fixture.sh; deb/ (the apt package), windows/ (install-arsnt.ps1,
                    check_wsl.sh), wiki/ (build_drive_wiki.py, fetch_drive_docs.py, publish_wiki.sh, legacy build_wiki.py)
    testing/        scenarios to follow by hand or by script

**Permission profiles.** The data server registers only the tools of the profile it was started with, so an agent cannot even see tools outside its role.

| Profile | Tools visible | Started by |
|----|----|----|
| fluid, geo, well | Writer tools on its own kind (register_file, create_version, update_draft, write_tables, run_validator, submit_for_review, return_to_draft); study board; study data (read only); review feedback; QC notebooks | Each modeler |
| res | As the modelers, QC notebooks included; also reads geo models, the grid it builds on | Res modeler |
| import | Writer tools for all four kinds (imported drafts) | Deck importer |
| data | load_study_data, load_deck_data, load_study_input; study data; study board | Data manager |
| deck | Read approved models, create_deck, add_deck_file, set_deck_status; study board (no agent starts a study: the engineer does, with `arsnt study init`) | Deck builder |
| run, view | Read decks; study board | Run agent, results viewer |
| hm | Read models and decks, init view, study data; study board (its `match` task). Requests to the modelers are raised only when the engineer accepts a proposal | History matcher |
| reviewer | list_pending_reviews, get_qc_report, approve, reject, add_review_comment, accept/reject the initial state, review feedback, study data; accepts or rejects match proposals (`arsnt review hm`) | Your own client only, never in an agent's config |

**Conventions**

- **Large data never travels in tool messages.** Arrays and include files are written to the file store; tools pass file ids and paths.

- **Structured errors.** Tools return `{code, message, details}`, e.g. `VALIDATION_FAILED` with the list of failed rules, so the agent can fix and retry.

- **Engines don't persist.** The PVT server returns tables; the fluid modeler passes them to the data server's `write_tables`. Swapping NeqSim later touches one server.

- **PVT server state.** The JVM starts once per process; characterised fluids are cached by a `fluid_handle` so tuning steps don't rebuild them.

- **Simulation jobs.** Each run is an OPM Flow subprocess, capped by `max_parallel` in config. Status, log paths and summary vectors go to `runs` and `results` tables.

- **Audit.** The data server records write-tool activity in the `audit_log` table, including tool, profile, argument hash and outcome. Approval records are stored separately.

**Config (**`arsnt.toml`**):** `[paths]` database, file store, `flow_bin` (a release Flow); `[defaults]` unit system and EOS options; `[tolerances]`; `[simulation] max_parallel`; `[debug]` OPM source root, Debug flow and VS Code; `[study] auto_approve`; `[viewer] resinsight_bin`; `[qc] report` (notebook or html) and `timeout_s`.

**Runtime:** Ubuntu, Python 3.11+ in a venv made from the system Python, Java 17+ for NeqSim, OPM Flow from the OPM Ubuntu packages, a Jupyter kernel of the same venv for the QC notebooks, ResInsight for viewing. The test suite runs against scratch databases and never sees the user's default workspace; with the open decks it also runs the SPE1, SPE9 and Norne round trips.

**Install and folders.** A release installs with `tools/get.sh` (into `~/arsnt`), a clone with `tools/install.sh`; both make the install's `.venv` and put the `arsnt` launcher in `~/.local/bin`. `arsnt workspace create` makes a workspace, and `arsnt workspace update` refreshes one after an upgrade, keeping its config and data. Code and data live apart, following the XDG folders: the install and its `.venv`; `~/.local/bin/arsnt`; `~/.local/opt/ResInsight`; `~/.local/share/arsnt/samples` and `backups`; `~/.config/arsnt` (the default workspace link, the known workspaces, the modes); the workspace (`~/ars-agents`: config, database, file store, `.mcp.json`, `.claude/`, `CLAUDE.md`). The workspace's MCP servers run its install's venv by absolute path. Its `.claude/settings.json` allows `arsnt` and the workspace's servers, asks before `arsnt clean`, `arsnt workspace` and `arsnt mode`, refuses `arsnt review approve`, `reject`, `accept-init`, `reject-init` and `arsnt study init` outright, and never includes the reviewer. Details are in Installation details, under System details.

**Upkeep.** `arsnt backup` puts a consistent copy of the database (SQLite online backup), the config and a manifest in one archive, with `--files` for the file store. `arsnt clean` lists, then with `--yes` removes, three things, and only inside the file store: failed runs' outputs (their rows stay), older imports with no approved model, and the views (remade when opened).

## Database and approval gate

![Developer Guide illustration 9](images/developer-guide-009-14e4263e05ed.png)

*Figure D-9. Model lifecycle and approval gate.*

The approval INSERT trigger checks qc_ready and equality of the registered QC report file ID; the files catalog records its SHA-256, but the trigger does not itself hash file contents or authenticate the reviewer. Approval/audit rows are append-only under ordinary SQLite writes. DataService registers profile-specific tools and re-runs validators; only the import profile may submit validator findings for review. Auto-approval applies to qualifying validations. Client allow/deny rules are defense in depth, not a boundary against filesystem/SQLite administrative access. See [<u>schema.sql</u>](https://github.com/agugun/arsnt/blob/98fd33c3453bdb62a03f4629b2ab4dddedd4a591/arsnt/core/schema.sql#L675-L749), [<u>models.py</u>](https://github.com/agugun/arsnt/blob/98fd33c3453bdb62a03f4629b2ab4dddedd4a591/arsnt/core/models.py#L181-L236) and [<u>data_server.py</u>](https://github.com/agugun/arsnt/blob/98fd33c3453bdb62a03f4629b2ab4dddedd4a591/arsnt/servers/data_server.py#L131-L146).

One SQLite file (`schema_base.sql` plus generated lifecycle triggers, then migrations for the study tables) holds the study board, the study data, every model version, the approvals log, the decks and the runs; the approval gate is enforced by triggers, not by agent behaviour. Version 0.3 needs a fresh database: `arsnt` refuses an older one and says how to create a new one, so no approval is carried over or invented.

**Database migrations.** A change to the schema is a new entry at the end of `MIGRATIONS` in `arsnt/core/db.py`, never an edit of an old one. Its position is the schema version, kept in the database's `PRAGMA user_version`, and the `arsnt_meta` table records which release set it (`schema_by`). `connect()` upgrades a database the first time a new release opens it. It first backs up the database and config (`arsnt backup`, labelled `before-<version>`, in `~/.local/share/arsnt/backups`) and says where. It then runs every pending migration in one `BEGIN IMMEDIATE` transaction, statement by statement, so two processes upgrade it only once. A failure rolls everything back and raises `migration_failed` with the command that restores the backup. A database with a higher schema version than this release knows is refused (`newer_database`), never opened. `tests/test_upgrade_safety.py` covers these cases; `tests/test_upgrade_releases.py` upgrades earlier releases' workspaces (Releases, below).

**Table groups**

- **Files:** every input and output file, path + sha256.

- **Studies:** `studies`, `study_tasks`, `study_requests`, `study_events` (append-only).

- **Study data:** `data_*` tables (wells, tops, surveys, perforations, controls, production, PVT samples, contacts, geo spec), the file catalog (`data_files`, `data_log_curves`), the deck input (`data_deck`, `data_deck_rows`), and `data_issues`.

- **Fluid:** versions, PVTO, PVDO, PVDG, PVTG, PVTW, DENSITY, RSVD, PBVD.

- **Geo:** versions, properties (constant or file), faults, fault multipliers.

- **Res:** versions (each on one geo version), region arrays and SWATINIT, SWOF, SGOF, or SWFN, SGFN, SOF3 (one family per version), ROCK, contacts, aquifers, aquifer connections.

- **Well:** versions, groups, wells, trajectories, completions, events, economic limits, group controls, VFP tables.

- **Review:** `approvals` (append-only log of decisions) and `review_feedback` (comments item by item, with the modeler's answers).

- **Decks and runs:** deck records, their files and passthrough keywords; `runs` and `results`; `audit_log` for recorded tool activity.

- **History matching:** setups, parameters, jobs, cases and misfits (`hm_*`), and `hm_proposals` with the engineer's decision and the confirming run.

**Lifecycle of every model version:** `draft` → `qc_ready` → `approved` or `rejected`. A `qc_ready` version can go back to `draft` for revision.

**Rules the database enforces**

- New versions start as `draft`; version numbers are assigned automatically.

- `qc_ready` needs validator results and a QC report; from then on the data is frozen.

- Only an approvals record moves a version to `approved` or `rejected`. It names the reviewer and the exact QC report reviewed; a rejection needs a comment.

- Approved and rejected versions cannot be edited or deleted; the approvals log cannot be edited or deleted.

- A deck requires approved fluid, geo, res and well versions. The [<u>res and well unit systems</u>](https://github.com/agugun/arsnt/blob/98fd33c3453bdb62a03f4629b2ab4dddedd4a591/arsnt/core/db.py#L533-L538) must match the geo model’s. The deck builder converts fluid properties to the geo model’s units. The res version must reference the deck’s geo version. Model references are fixed at deck creation.

- A well model with IJK completions must name its geo version, and a deck must use that same geo version.

The database cannot verify the reviewer's identity. Restrict approval interfaces to the engineer and distinguish automatic approvals in the audit trail. SQLite triggers enforce lifecycle integrity through supported operations, but a user or process with unrestricted access to the database, shell or application files may bypass these controls. Agent refusal tests are not adversarial security certification.

## Validation layers

![Developer Guide illustration 10](images/developer-guide-010-bd59cc636bd3.png)

*Figure D-10. Layered validation and acceptance.*

Data passes four gates before a simulation runs: the modeler's own validator, the server's re-run of it, your review, and the deck builder's cross-model checks.

| Layer | Owner | Checks |
|----|----|----|
| Fluid | Fluid modeler, re-run by data server | PVTO: Rs and Bo rise along the saturated line; Bo falls and oil viscosity rises above Pb; undersaturated branch at least for the highest Rs. PVDG: Bg falls and gas viscosity rises with pressure. PVTW, DENSITY plausible. RSVD/PBVD within table ranges. One table set per PVTNUM. |
| Geo | Geo modeler, re-run by data server | Array length = nx·ny·nz; porosity and NTG in 0–1; permeability ≥ 0; ACTNUM 0/1. PVTNUM numbered from 1 with no gaps. Faults and fault multipliers on existing cells and faults. |
| Res | Res modeler, re-run by data server | Region arrays as long as the geo grid, integers numbered from 1 with no gaps; SWATINIT in 0–1. SWOF/SGOF per SATNUM monotonic with zero end points, kro at connate water consistent between them; a table for every SATNUM used. Or SWFN, SGFN and SOF3: saturations increasing, kr monotonic and zero at the first row, krow and krog equal at the highest So; never both families in one version. ROCK present; contacts for every EQLNUM, datum within the grid. Aquifer connections inside the grid. |
| Well | Well modeler, re-run by data server | Unique names ≤ 8 characters; group tree rooted at FIELD, no loops. TVD ≤ MD, perforations inside the trajectory. Event dates not before start. Each control mode has its required values; THP control has an existing VFP table. Injectors have a rate; producers a BHP limit in prediction. |
| QC notebook | Modeler, for your review | Fluid, geo and well: pass / warn / fail findings beyond the rules (lab vs model, logs vs model, volumes the deck applies vs measured, and more); they don't block, they go to the reviewer. |
| Human review | You | QC report and findings; approve or reject with a comment. |
| Cross-model | Deck builder | Res and well units must match geo units. The [<u>builder</u>](https://github.com/agugun/arsnt/blob/98fd33c3453bdb62a03f4629b2ab4dddedd4a591/arsnt/deck/build.py#L46-L55) converts fluid properties to geo units. PVT pressure range covers initial pressure and BHP limits; table counts match the highest region numbers; well and res models on the deck's geo version; completions land in the grid; OPM parser passes. |

Validator results are stored in `qc_json`, so every approved version shows why it passed.

**Validation scope and acceptance**

Distinguish schema and model constraints, QC findings, cross-model consistency, OPM parsing, initial-state acceptance, numerical execution and engineering fitness for use. A parser pass or approved model is not proof of convergence, calibration quality or predictive validity. Review failures and warnings using the documented validator and reviewer behavior; do not treat optional or not-applicable checks as independent physical validation. Forecasts have no dedicated approval step in the documented workflow.

## Voice access

Every feature can be started by voice: agents already take plain-language requests, so any voice front end (Claude voice mode or dictation) feeds them the same words. The design rules below make spoken requests safe and practical.

- **No typed identifiers needed.** A `resolve_name` tool on the data server turns spoken names ("field A oil, version three", "the latest approved geo") into exact model, deck and run ids. If more than one match fits, the agent reads the options and asks.

- **Files by name.** Inputs are dropped into an inbox folder (`<file_store>/inbox`); you say "the WELL-A1 PVT workbook" and the agent finds and confirms the file.

- **Spoken summaries.** Every tool returns a short `spoken_summary` (two or three sentences, numbers rounded, no tables) alongside its full result, so the agent can answer aloud.

- **Read-back before consequential actions.** Approve, reject, import, run and debug need an explicit "yes" after the agent reads back what will happen. For an approval, the read-back names the model, version, QC report time and whether all tolerances passed.

- **Approving by voice.** Allowed, but the agent first reads the key QC numbers (e.g. Psat error, Bo error, pore volume) and warns if you haven't opened the report's plots.

- **What stays visual.** QC plots and stepping through OPM code in VS Code. Voice starts both; looking and stepping happen on screen.

New items: `resolve_name` tool (data server, all profiles), `spoken_summary` field on every tool result, inbox folder in config.

## Design safeguards

Workflow state transitions and validation gates are enforced in code. Agent action limits also depend on tool exposure, workspace permissions and client instructions; these controls are not equivalent to an independent security boundary.

**Workflow stages to study tasks**

| Stage | Study task | Agent | Gate enforced by |
|----|----|----|----|
| 1\. Prepare data | data | Data manager | Task check: data loaded, no required issue for the modelers |
| 2\. Build models | fluid, geo, res (after geo), well | Modelers | Validator on the data server before `qc_ready` |
| 3\. Review and approve | (part of each model task) | Reservoir engineer | Approval trigger checks qc_ready status and the registered QC report file ID. |
| 4\. Build deck | deck | Deck builder | DB trigger: four approved models on one geo version; initialisation gate |
| 5\. Run the history period | run, then view | Run agent, results viewer | Task check: run finished and stored |
| 6\. History match | match (optional) | History matcher | Engineer accepts the proposal (reviewer only) |
| 7\. Confirm the match | match | History matcher | `hm_confirm`: rebuilt run equals the proposal |
| 8\. Predict | forecast (optional) | Run agent | Task check: the scenarios run and compared |

**AI safeguards.** The design principle "the LLM interprets, code computes" is held by these mechanisms:

| Requirement | Mechanism |
|----|----|
| Own profile, own task | Data-server profiles (`PROFILES`, tool lists per profile); agent definitions list only their own servers; a profile acts only on its study task |
| Writes audited | Every data-server write goes to `audit_log` with the profile |
| Request, never invent | `data_issues` and `study_requests`; a blocked task cannot complete; modelers read data only through `arsnt.data.store` |
| Explanations cite sources | Skills instruct agents to name the QC finding, table or file; QC findings carry their item and source. Not enforced in code; checked by agent evaluation |
| No agent approves | The approval trigger checks qc_ready status and the registered QC report file ID. It cannot identify the reviewer. The CLI requires interactive confirmation for approval or rejection. The reviewer server is never in the agents' `.mcp.json` (doctor fails if it is). Only the engineer starts a study: no agent has a tool for it, Claude Code's settings deny `arsnt study init` and the review decisions, and `arsnt verify agents` fails a run, with any AI tool, that starts a study or decides a review |
| Runs without agents | Every agent action has a CLI command (`arsnt study`, `data`, `fluid`, `geo`, `res`, `well`, `deck`, `run`, `hm`, `review`) |

## Open decisions and build order

**Decisions needed from you**

- [x] Lab report format: Excel (decided)

- [x] Separator conditions for black-oil conversion: field separator stages (decided)

- [x] EOS settings: selectable per fluid model (decided); defaults Peng-Robinson with volume shift, 6 pseudo-components

- [x] Tuning autonomy: agent tunes autonomously within tolerance (decided)

- [x] Geo modeler engine: Python only (decided)

- [x] Ownership of SWOF/SGOF, ROCK, contacts and region arrays: res modeler, a fourth model kind (decided 2026-11-21, version 0.3; a fresh database, regions moved to res)

**Build order**

1.  Database schema with approval gate (done).

2.  Data MCP server with validators and the human-only approve tool (done).

3.  PVT engine server on NeqSim, fluid modeler and its QC notebook (done).

4.  Deck builder and retired demonstration case (historical).

5.  Well and geo modelers, with QC notebooks (done).

6.  Run agent with live progress, results and comparisons (done).

7.  Deck importer with round trips on SPE1, SPE9 and Norne (done).

8.  Studies: board, data manager, study data layer, review feedback, results viewer (done, 0.2).

9.  Reverse process through studies, deck comparison, testing scenarios (done).

10. Res model and res modeler, `arsnt doctor` and the opm-doctor skill (done, 0.3).

11. Static view of the geo model and initialisation view of the deck in ResInsight, with testing scenarios; install and workspace scripts, upgrade path, default workspace, permissions, ResInsight install, backup and clean (done).

12. SCAL workbook loader, analytical aquifers (build and render), res QC notebook; history matching in four phases: misfit and HM report, parameters and variant decks, optimiser and match proposals, Norne (done).

13. Review workbench for geo, res and well: anchored comments, threads, what-if previews, proposals, approve and reject in the workbench; `arsnt workspace` commands (done, 0.3).

14. Releases from `vX.Y.Z` tags (release workflow, `get.sh`, `upgrade.sh`), user and developer modes (`arsnt mode`), and the rename from `opmagent` to `arsnt` (done, 0.4).

15. CI on every pull request, the apt package, PyPI and Windows through WSL2 (0.7); forecast scenarios as a study task (0.8); other AI tools (0.9); every release verified on the sample data (`arsnt verify`) and the agents tested with each AI tool (`arsnt verify agents`) (done, 1.0).

## 1.2.0 integration and release review

Use arsnt contract --json to inspect the running pair. Core v1.2.0 ([<u>98fd33c</u>](https://github.com/agugun/arsnt/blob/v1.2.0/arsnt/contract.py)) exposes contract 1 and database schema 25. Studio v1.2.0 ([<u>cd6908f</u>](https://github.com/agugun/arsnt-studio/blob/v1.2.0/arsnt_studio/backend.py)) checks the contract and workspace state. The package version and schema_by identify builds and writers. A pending migration requires Core intervention before Studio can act. Preserve the review target, submission and QC report identity through both desktop and terminal decisions.

The 1.3.0 candidate pair exposes contract 1, schema 29, 49 commands, 22 declared read tables and eight review endpoints. Check capabilities at runtime. Older compatible workspaces can lack a command or option. Studio must refuse an unsupported action and leave the study unchanged. Core owns migrations, validation, approvals and writes. Verify both a new database and a schema 26 upgrade with tests/test_m5_live_core_pair.py in Studio.

To run Studio’s eight live integration cases, put the paired arsnt executable on PATH. Follow docs/handover/S02.md and S04.md in the Studio repository to create disposable workspaces. Set ARSNT_STUDIO_SPE1_CONFIG and ARSNT_STUDIO_PACKAGE_CONFIG to the absolute paths of their respective arsnt.toml files. From the Studio checkout run python -m pytest -q tests/test_spe1_integration.py tests/test_package_readiness.py. Only tests marked real_core can discover the installed CLI through the shared fixture. Without the workspace settings, expect two SPE1 and six package checks to skip.

A Study and Remaster may have the same name. Use the workflow type and project ID returned by arsnt projects --json. Discard late replies after a selection change. Remaster stores a manifest, copyable inputs and comparison evidence under its own file-store root. The disposable rebuild’s approvals apply only to that comparison. Read comparison.verdict independently of stage status. Core reports match, differs, incomplete, not_run or not_recorded. Studio labels incomplete as partial and not_recorded as unverified. Use the per-level checks to diagnose skipped work. Inspect vectors_compared and times_compared before accepting a dynamic match. If no report times or vectors overlap, or all common vectors are unreadable, Core returns unavailable for the dynamic level. Preserve the reason and inspect unreadable_vectors. For non-finite data, preserve the invalid sample counts in detail.invalid. A finite mismatch beyond tolerance takes precedence. Otherwise an affected level is unavailable, which makes the verdict incomplete if no other level differs.

Release Core and Studio independently. Studio is optional. Core does not build Studio, require its tag or wait for its release. Record the exact revisions used together, their package versions, the Core contract, the workspace schema and separate native and offscreen results. Use the contract and database state to decide compatibility. The published Core v1.1.1 lacks arsnt contract even though development Core e1cf37b reports the same version number.

For Core, check the current milestone before preparing the release branch. Run the three-client verification on the prepared candidate and retain the versioned reports. Have a second client review the five guides and obtain maintainer approval before staging the wiki snapshot. Run agents-check and wiki-check for that version. Earlier development results cannot substitute for these checks. The published [<u>three-client report</u>](https://github.com/agugun/arsnt/releases/download/v1.2.0/arsnt-agents-1.2.0.md) passed on 17–18 December 2026 using v1.1.1-127-g9752b37-dirty, a pre-tag build with uncommitted changes. It does not establish a run on the prepared candidate or on release commit 98fd33c. Candidate sign-off requires separate evidence.

For Studio, follow docs/releasing.md in agugun/arsnt-studio. Its own release workflow checks the tag against pyproject.toml, runs the tests, builds the wheel, source archive and Ubuntu package, and signs a separate apt repository with ARSNT’s key. The package depends on arsnt without pinning a Core version. Confirm the installed executable and workspace contract after installation. Each repository requires its own maintainer release decision. Core’s get.sh uses WITH_STUDIO=1 to request Studio after Core installation. The Windows installer passes this choice through -Studio. For Studio packages built after \#91, check /usr/share/doc/arsnt-studio/copyright and the GPL, LGPL and Python license texts in /opt/arsnt-studio/licenses/. The Ubuntu installation test checks that these files are present and nonempty.

The regression fixture starts from SPE1CASE1. Use tests/spe1_template.py for setup and tests/spe1_models.py for the matching parameters.

## Studio navigation and review state

Follow the desktop walkthrough in the User Guide when testing a UI change. In arsnt_studio/app.py, the project selector routes a Study to its board and a Remaster to a separate record. backend.py checks the Core contract and workspace. remaster_view.py renders the recorded stages and safe copy guidance. Keep the active workflow and project ID attached to any evidence preview.

Exercise both Reviews and QC & Visualization. Check the exact submitted report before recording a decision, including after a refresh. For a regression run, start with tests/test_remaster_projects.py, tests/test_review_decision.py and tests/test_resinsight_targets.py. Include the recorded files in tests/fixtures when testing an unpacked distribution.

In Studio, backend.py supplies pending_reviews on every study snapshot. The full reviews projection loads on selected pages. Workflow in app.py uses the lightweight projection so a pending deck can be inspected before the deck task has an adopted result. Resolve pending evidence separately from adopted results. If more than one target qualifies, require an explicit choice. Recheck the connection, study, revision and evidence identity on refresh and again when entering QC. Refuse a stale selection and require the engineer to refresh.

Approval and baseline adoption are separate operations. Core’s arsnt/core/studies.py checks the expected study, prior revision and task state in the adoption transaction. On conflict, discard the stale action and reload Readiness. Never retry an unguarded replacement. Preserve historical deck and run identities.

Studio runs a simulation in a separate process slot. It can keep review pages usable while waiting for Core. Check the study and run identity before displaying a late result. A stopped process, a completed simulation, stored vectors and evaluated QC are distinct states. For navigation regressions, run tests/test_workflow_init.py and tests/test_workflow_models.py. Use tools/productivity/check_workflow.py with disposable pending studies to check the actual views.
