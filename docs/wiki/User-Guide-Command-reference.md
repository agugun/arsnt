Every `arsnt` command, in two groups, Setup and health and Workflow (by stage): what it does, its parameters, an example, the output it prints, and what to ask Claude instead. Outputs are from real runs of version 0.3.0 (0.4.0 prints the same with the arsnt names) (paths shortened to `~/opm-agents`); where a command needs the OPM Flow binary or ResInsight, which the capture machine didn't have, that is said instead of an output.

**How to read an entry.** Parameters in `<angle brackets>` are positional and required unless marked optional; `--options` are optional unless marked required. Every command also takes `--config <path>` (which workspace; default: `--config`, then `ARSNT_CONFIG`, then `./arsnt.toml`, then `~/.config/arsnt/arsnt.toml`) and `-h` for its help. Commands that print JSON exit with code 0 on success and 2 when something needs you.

**Asking Claude instead.** In the workspace session the agents run these for you; each entry gives a sample prompt. Approvals are the exception: you make them yourself, in a terminal or your review session.

## Setup and health

### arsnt workspace create

Create the agents' workspace in one step: its files (as `arsnt setup`), the default workspace link, the `$OPWS` shell variables, then the doctor check and hello. The folder must be new or empty. `tools/create_workspace.sh` does the same with the repo's own environment.

| Parameter | Required | Description |
| --- | --- | --- |
| `<workspace>` | optional | folder to create (default `~/opm-agents`) |
| `--auto-approve` |  | approve models that pass their validator (`[study] auto_approve = true`); default: you approve |
| `--resinsight` |  | the ResInsight launcher, if it isn't on PATH, in `/opt/ResInsight` or `~/.local/opt/ResInsight` |
| `--approve-servers` |  | pre-approve the workspace's MCP servers for Claude Code (`.claude/settings.local.json`) |
| `--no-default` |  | don't make it the default workspace |
| `--no-opws` |  | don't add `$OPWS` and its folder variables to the shell's startup file |
| `--skip-hello` |  | don't run hello (the end-to-end check) |
| `--client TOOL` |  | also set up this AI tool: copilot, codex or antigravity (repeat or comma-separate); Claude Code is always set up |

**Example**

```bash
arsnt workspace create ~/opm-agents --approve-servers
```

**Output** (the doctor's lines shortened)

```plain
== Workspace: ~/opm-agents
ok   config ~/opm-agents/arsnt.toml, database ~/opm-agents/data/opm.db
ok   MCP servers (13) in .mcp.json; agents and skills in .claude/; rules in CLAUDE.md
ok   MCP servers pre-approved for Claude Code: opm-data-data, opm-data-deck, …, opm-pvt, opm-sim
ok   default workspace: ~/.config/arsnt/arsnt.toml -> ~/opm-agents/arsnt.toml (arsnt works on it from any folder)
ok   OPWS=~/opm-agents and its folders (OPWS_INBOX, OPWS_STUDIES, OPWS_QC, OPWS_RUNS, OPWS_DECKS) added to ~/.bashrc:
     open a new terminal (or: source ~/.bashrc), then e.g. cd $OPWS, ls $OPWS_RUNS

== Check (arsnt doctor)
…
All agents are ready.

== End-to-end check (arsnt hello)
[pass] fluid model (NeqSim): HELLO_FLUID v1, Psat 132 bar
[pass] geo model: HELLO_GEO v1
[pass] res model: HELLO_RES v1
[pass] well model: HELLO_WELLS v1
[wait] your approval: waiting for fluid HELLO_FLUID v1, geo HELLO_GEO v1, res HELLO_RES v1, well HELLO_WELLS v1
     The four hello models wait for your review. …

Workspace ready: ~/opm-agents
```

**Ask Claude:** "How do I create the agents' workspace?" Claude gives you the command; you run it in a terminal.

### arsnt workspace update

After an upgrade (`~/arsnt/tools/upgrade.sh` runs it for you; after apt upgrade, run it yourself): refresh the workspace's agents, skills, MCP servers and `CLAUDE.md`, and add or refresh the `$OPWS` shell variables. Keeps `arsnt.toml`, the database and the data; a 0.3 workspace's `opmagent.toml` becomes `arsnt.toml`. With no folder it updates the current workspace: `$OPWS`, else the default workspace. Restart Claude Code in the workspace afterwards.

| Parameter | Required | Description |
| --- | --- | --- |
| `<workspace>` | optional | the workspace (default: the current one) |
| `--approve-servers` |  | pre-approve the workspace's MCP servers for Claude Code |
| `--no-opws` |  | don't add or refresh the `$OPWS` shell variables |
| `--client TOOL` |  | also set up this AI tool (copilot, codex, antigravity); those already set up in the workspace are refreshed anyway |

**Example**

```bash
arsnt workspace update
```

**Output**

```plain
== Update workspace: ~/opm-agents
ok   config ~/opm-agents/arsnt.toml, database ~/opm-agents/data/opm.db
ok   MCP servers (13) in .mcp.json; agents and skills in .claude/; rules in CLAUDE.md
ok   OPWS=~/opm-agents and its folders (OPWS_INBOX, OPWS_STUDIES, OPWS_QC, OPWS_RUNS, OPWS_DECKS) in ~/.bashrc

== Check (arsnt doctor)
…

Workspace updated: ~/opm-agents (agents, skills, MCP servers, CLAUDE.md; arsnt.toml and the data kept).
Restart Claude Code in it so the agents pick up the new skills and tools.
```

**Ask Claude:** "How do I refresh the workspace after an upgrade?"

### arsnt workspace switch

Make another workspace the current one, when you keep more than one: the default workspace link and `$OPWS` (with its folder variables) point to it. Open a new terminal, or `source ~/.bashrc`, so this terminal's `$OPWS` follows.

| Parameter | Required | Description |
| --- | --- | --- |
| `<workspace>` | yes | the workspace to make current |

**Example**

```bash
arsnt workspace switch ~/opm-agents-fieldb
```

**Output**

```plain
ok   default workspace: ~/.config/arsnt/arsnt.toml -> ~/opm-agents-fieldb/arsnt.toml (was ~/opm-agents)
ok   OPWS=~/opm-agents-fieldb (was ~/opm-agents) and its folders in ~/.bashrc: open a new terminal (or: source ~/.bashrc)
```

An OPWS you set by hand in the startup file is left as it is; the command says so.

**Ask Claude:** "Which workspace am I on?" Claude can tell you; switching is yours to run.

### arsnt workspace show

Which workspace is current, and where `$OPWS` in this terminal, the startup file and the default link point. If they differ (a terminal opened before a switch), it says so.

No parameters besides `--config`.

**Example**

```bash
arsnt workspace show
```

**Output**

```plain
Current workspace: ~/opm-agents-fieldb  (from $OPWS)
  $OPWS here      ~/opm-agents-fieldb
  ~/.bashrc  ~/opm-agents-fieldb
  default link    ~/opm-agents-fieldb  (~/.config/arsnt/arsnt.toml)
```

### arsnt workspace list

Every workspace this machine knows: the ones created, updated or switched to here, and any the default link or `$OPWS` points to. The current one is starred; a workspace whose folder is gone is flagged, with the command that forgets it. Known workspaces are kept in `~/.config/arsnt/workspaces.json`.

No parameters besides `--config`.

**Example**

```bash
arsnt workspace list
```

**Output**

```plain
3 workspace(s); * is the current one
  * ~/opm-agents  2 studies
    ~/opm-agents-fieldb  1 studies
    ~/opm-agents-old  missing (folder gone: arsnt workspace remove ~/opm-agents-old forgets it)
```

**Ask Claude:** "Which workspaces do I have?"

### arsnt workspace remove

Forget a workspace. With `--delete`, also delete its folder: its database, data, runs and QC reports. You type the folder's name to confirm, at a terminal, and it can't be undone, so back it up first if you may need it (`arsnt backup --files`, run in that workspace). The current workspace is never removed: switch to another first. A folder without `arsnt.toml` is never deleted.

| Parameter | Required | Description |
| --- | --- | --- |
| `<workspace>` | yes | the workspace to forget |
| `--delete` |  | also delete its folder (you type its name to confirm) |

**Example**

```bash
arsnt workspace remove ~/opm-agents-fieldb --delete
```

**Output**

```plain
Delete ~/opm-agents-fieldb: its database, data, runs and QC reports. This can't be undone. Type 'opm-agents-fieldb' to confirm: opm-agents-fieldb
ok   deleted ~/opm-agents-fieldb (its database, data and runs)
ok   forgot ~/opm-agents-fieldb
```

**Ask Claude:** "How do I delete an old workspace?" Claude gives you the command; deleting is yours to run.

### arsnt setup

Create a local agents workspace for Claude Code (MCP servers, agents, skills), and for the other AI tools named with `--client` (see AI tools). Usually run for you by `arsnt workspace create`. Safe to run again: it merges into an existing `.mcp.json` unless `--force`, and refreshes the AI tools already set up there.

| Parameter | Required | Description |
| --- | --- | --- |
| `<workspace>` | optional | folder to create (default `~/opm-agents`) |
| `--force` |  | overwrite .mcp.json instead of merging |
| `--client TOOL` |  | also set up this AI tool: copilot, codex or antigravity (repeat or comma-separate; see AI tools). Claude Code is always set up |

**Example**

```bash
arsnt setup ~/opm-agents
```

**Output**

```text
Workspace ready: ~/opm-agents
  config      ~/opm-agents/arsnt.toml
  database    ~/opm-agents/data/opm.db
  inbox       ~/opm-agents/data/files/inbox
  MCP servers opm-data-data, opm-data-deck, opm-data-fluid, opm-data-geo, opm-data-hm, opm-data-import, opm-data-res, opm-data-run, opm-data-view, opm-data-well, opm-hm, opm-pvt, opm-sim  (.mcp.json)
  agents      .claude/agents/  skills .claude/skills/  rules CLAUDE.md

Reviewer (YOUR client only): add the server in ~/opm-agents/reviewer-mcp.json
  Claude desktop: merge it into claude_desktop_config.json; Claude Code: `claude mcp add-json opm-reviewer '<json>'`
  in a session you use yourself, never in the agents workspace.

Next: cd ~/opm-agents && arsnt --config ~/opm-agents/arsnt.toml doctor && arsnt --config ~/opm-agents/arsnt.toml hello
```

### arsnt init-db

Create the SQLite database and file store. For a new or moved-aside database; `setup` already does it.

No parameters besides `--config`.

**Example**

```bash
arsnt init-db
```

### arsnt doctor

Check prerequisites and the condition of each agent in the workspace.

| Parameter | Required | Description |
| --- | --- | --- |
| `--workspace` |  | the agents workspace (default: the folder of the config, if setup made it) |
| `--deep` |  | also start each MCP server over stdio and list its tools |
| `-v, --verbose` |  | every check, and each agent's tasks, requests, reviews, runs |
| `--json` |  | the agents report as JSON |
| `--client TOOL` |  | also check this AI tool's files (copilot, codex, antigravity), even if it isn't set up; those set up are always checked: their servers, roles, AGENTS.md and skills |

**Example**

```bash
arsnt doctor          # add -v for every check, --deep to start each MCP server
```

**Output**

```text
[ok]   config: database=~/opm-agents/data/opm.db  (~/opm-agents/arsnt.toml, from this folder)
[ok]   java: openjdk version "21.0.13"
[ok]   neqsim: importable
[ok]   opm parser (opm.io): importable
[ok]   OPM simulator: opm.simulators Python bindings (flow binary not on PATH; optional)
[warn] ResInsight: not found (optional, to view runs): install it in /opt/ResInsight, or set [viewer] resinsight_bin
[ok]   database: exists

Agents in ~/opm-agents
[ok]   fluid-modeler    last write 11-23 16:36 nothing waiting
[ok]   geo-modeler      last write 11-23 16:36 nothing waiting
…
[ok]   history-matcher  no writes yet          nothing waiting
[ok]   workspace reviewer: not in the agents' workspace
All agents are ready.
```

**Ask Claude:** "How are the agents?"

### arsnt hello

End-to-end demo: models, approval, deck, run. Exits 2 while it waits for you; run it again after each approval.

| Parameter | Required | Description |
| --- | --- | --- |
| `--clean` |  | remove demo versions still in draft or under review (approved ones stay) |
| `--json` |  | also print the full result as JSON |

**Example**

```bash
arsnt hello
```

**Output**

```text
[pass] fluid model (NeqSim): HELLO_FLUID v1, Psat 132 bar
[pass] geo model: HELLO_GEO v1
[pass] res model: HELLO_RES v1
[pass] well model: HELLO_WELLS v1
[pass] your approval: all four demo models approved
[pass] deck build + OPM parse: ~/opm-agents/data/files/decks/HELLO/HELLO.DATA
[wait] initial state: waiting for you to accept it (arsnt results open --deck 1 --init to look)
The hello deck is built and initialises. Look at its initial state, then say accept hello, or run: arsnt review approve-hello. Then run hello again.
```

**Ask Claude:** "Run hello."

### arsnt backup

Back up the database (a consistent copy) and the config, into one archive.

| Parameter | Required | Description |
| --- | --- | --- |
| `--out` |  | the folder for the archive (default: \~/.local/share/arsnt/backups) |
| `--files` |  | also the file store (without the views: remade when opened) |

**Example**

```bash
arsnt backup           # add --files for the file store too
```

**Output**

```text
Backup: ~/.local/share/arsnt/backups/opm-agents-20261123-202655.tar.gz (50.1 KB)
  database ~/opm-agents/data/opm.db; 1 studies, 1 decks, 33 files, 4 approvals, 2 fluid_model_versions, 1 geo_model_versions, 1 res_model_versions, 1 well_model_versions
  the file store (~/opm-agents/data/files) is not in it: add --files
```

**Ask Claude:** "Back up the workspace."

### arsnt clean

List (and with --yes remove) failed runs' files, older unapproved imports, views.

| Parameter | Required | Description |
| --- | --- | --- |
| `--runs` |  | only the output folders of failed runs |
| `--imports` |  | only older imports none of whose models are approved |
| `--views` |  | only initialisation and static views (remade when opened) |
| `--yes` |  | remove them (without it: only list them) |

**Example**

```bash
arsnt clean            # list; add --yes to remove
```

**Output**

```text
File store ~/opm-agents/data/files: qc 49.5 MB, studies 102.5 KB, models 67.2 KB, decks 6.7 KB, debug 0 B, imports 0 B, inbox 0 B, runs 0 B
Nothing to clean (runs, imports, views).
```

**Ask Claude:** "What can be cleaned up?"

## Workflow

The commands of a study, in the order its work runs: the study itself, its data, the four models, your review, the deck, runs and results, and history matching.

### Studies

#### arsnt study init

Start a study: folder, study.json, task chain (deck builder).

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name (letters, digits, \_ -) |
| `--requirement` | yes | what the simulation should answer |
| `--years` |  | simulation length in years |
| `--end-date` |  | or an end date (YYYY-MM-DD) |
| `--start-date` |  | simulation start (YYYY-MM-DD; default: the first of the current month) |
| `--report` |  | report frequency: `monthly` (default), `quarterly`, `yearly` |
| `--unit-system` |  | `METRIC` (default) or `FIELD`: the units of the study's data where a file doesn't say its own (FIELD: ft, stb, Mscf, psia), converted to METRIC on loading; the study's models are METRIC |
| `--summary` |  | summary vectors, comma separated (default set if omitted) |

**Example**

```bash
arsnt study init FieldA_WF --requirement "Waterflood with 2 injectors, 20 years" \
    --years 20 --start-date 2026-01-01 --report quarterly
```

**Output**

```text
Study FieldA_WF created: ~/opm-agents/data/files/studies/FieldA_WF
Put its raw data in ~/opm-agents/data/files/studies/FieldA_WF/inbox; the data manager is next.
```

**Ask Claude:** "Start a study FieldA\_WF: waterflood with 2 injectors, 20 years from January 2026, quarterly reports."

#### arsnt study list

All studies.

No parameters besides `--config`.

**Example**

```bash
arsnt study list
```

**Output**

```text
  HELLO_RB                 active    0/9 tasks done  updated 2026-11-23 20:27:17
  FieldA_WF                active    5/9 tasks done  updated 2026-11-23 20:26:38
```

**Ask Claude:** "Which studies are there?"

#### arsnt study status

Tasks, open requests and what is next.

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt study status FieldA_WF
```

**Output**

```text
Study FieldA_WF: 5 of 9 tasks done; ready: deck (deck-builder).
  data   data-manager    done        {"loaded": {"pvt": 1, "tops": 12, "logs": 4, "geo_spec": 1, "contacts": 1, "wells": 2, "surveys": 4, "perforations": 2, "controls": 2, "files": 9}}
  fluid  fluid-modeler   done        {"version_id": 1, "model": "FieldA_WF_Oil", "version": 1}
  geo    geo-modeler     done        {"version_id": 1, "model": "FieldA_WF_Geo", "version": 1}
  res    res-modeler     done        {"version_id": 1, "model": "FieldA_WF_Res", "version": 1}
  well   well-modeler    done        {"version_id": 1, "model": "FieldA_WF_Wells", "version": 1}
  deck   deck-builder    ready
  run    run-agent       waiting
  view   results-viewer  waiting
  match  history-matcher waiting
```

**Ask Claude:** "Where is FieldA\_WF?"

#### arsnt study events

The study's history.

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `--limit` |  | how many events (default 50) |

**Example**

```bash
arsnt study events FieldA_WF --limit 20
```

**Output**

```text
  2026-11-23 20:25:53  -      created    root     {"requirement": "Waterflood with 2 injectors, 20 years", "start_date": "2026-01-01", "report": "quarterly", "unit_system": "METRIC", "models": {"fluid
  2026-11-23 20:25:56  data   loaded     data     {"pvt": 1, "tops": 12, "logs": 4, "geo_spec": 1, "contacts": 1, "wells": 2, "surveys": 4, "perforations": 2, "controls": 2, "files": 9}
  2026-11-23 20:25:57  data   completed  root     {"loaded": {"pvt": 1, "tops": 12, "logs": 4, "geo_spec": 1, "contacts": 1, "wells": 2, "surveys": 4, "perforations": 2, "controls": 2, "files": 9}}
  2026-11-23 20:25:57  fluid  ready      root
  2026-11-23 20:25:57  geo    ready      root
  2026-11-23 20:25:57  well   ready      root
  2026-11-23 20:26:19  fluid  completed  root     {"version_id": 1, "model": "FieldA_WF_Oil", "version": 1}
  2026-11-23 20:26:19  geo    completed  root     {"version_id": 1, "model": "FieldA_WF_Geo", "version": 1}
…
```

**Ask Claude:** "What has happened in FieldA\_WF?"

#### arsnt study period

The study's start and end dates; with `--start` or `--end`, change them. The deck starts at the start, from equilibrium; the well model takes the history, controls and perforations up to the end. Load the data again afterwards, so its checks use the new period.

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `--start` |  | the new start date (YYYY-MM-DD) |
| `--end` |  | the new end date (YYYY-MM-DD); replaces the study's years |

**Example**

```bash
arsnt study period VOLVE --start 2008-02-01 --end 2011-01-01
```

#### arsnt study wells

The wells the study takes; with no option, prints them. Its well tables (wells, surveys, perforations, controls, history) keep only those wells' rows, so an export holding other platforms' wells loads as exported; the load says, file by file, how many rows of which wells it left out. Tops and logs of other wells are kept: they still shape the surfaces. Load the data again afterwards; built models keep their wells until rebuilt. Ask Claude to do it and the data manager uses `set_study_wells`.

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `--only` |  | the wells to keep: names or patterns (`15/9-F-*`), comma-separated or the option given again |
| `--leave-out` |  | wells to leave out, the same way; applied after `--only` |
| `--all` |  | every well in the data again |

**Example**

```bash
arsnt study wells VOLVE --only "15/9-F-*"
```

#### arsnt study task

Start or complete a study task from a terminal. Agents use their own `start_task` / `complete_task` tools; this is the terminal equivalent. Completing checks the result (an approved model, a validated deck, a finished run) and prints the updated study as JSON.

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `<task>` | yes | the task (`data`, `fluid`, `geo`, `res`, `well`, `deck`, `run`, `view`, `match`) |
| `<action>` | yes | `start` or `complete`, or `reopen`: a done task ready again, to rebuild its model; the tasks built on it wait for it again (reopening geo reopens well too) |
| `--result` |  | the task result as JSON, e.g. '{"version\_id": 12}' |

**Example**

```bash
arsnt study task FieldA_WF geo complete --result '{"version_id": 1}'
```

#### arsnt study build

Build a model or the deck from the study's data in the database, with the study's model names. Res needs the geo task done first; the deck needs all four. Status is `qc_ready` (waiting for you) unless auto-approve is on.

| Parameter | Required | Description |
| --- | --- | --- |
| `<what>` | yes | what to build (`fluid`, `geo`, `res`, `well`, `deck`) |
| `<name>` | yes | study name |
| `--complete` |  | start the task first and complete it with the result (a model only once it is approved) |
| `--from-proposal` |  | geo or res: build an accepted review proposal instead (the base version's data and spec, with its changes) |
| `--eos`, `--volume-shift` / `--no-volume-shift`, `--pseudo-components` |  | fluid: the EOS options, as for `arsnt fluid build` |
| `--allow-default-stages`, `--accept-tolerance-miss` |  | fluid, only once you've said so: the default 2-stage separator when the lab report has none, and writing the model although Bo, Rs or viscosity miss tolerance (after `needs_decision`). Both are recorded in the model's assumptions. |

**Example**

```bash
arsnt study build res FieldA_WF
```

**Output** (auto-approve on)

```text
{
  "ok": true,
  "status": "approved",
  "version_id": 1,
  …
  "spoken_summary": "Res model FieldA_WF_Res version 1 passed its validator and was approved automatically (approval is disabled): 1 saturation region(s), 1 equilibration region(s), datum 2000 m at 200 bar on geo FieldA_WF_Geo v1."
}
```

**Ask Claude:** "Build the res model for FieldA\_WF."

#### arsnt study view

Each model's QC report (plots of what it holds), before any simulation. Prints one line per model with its QC report path ("not built yet" until it is); `--open` opens them in the browser.

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `<kinds>` | optional | which models (default all four) (`fluid`, `geo`, `res`, `well`) |
| `--open` |  | open the reports in the browser |

**Example**

```bash
arsnt study view HELLO_RB fluid geo --open
```

**Ask Claude:** "Show me the models of HELLO\_RB."

#### arsnt study compare

Study from a deck: is the study's deck the source deck again (decks, then runs)? Prints the same report as `deck compare`, for the study's source deck and the deck it generated. Only for a study started from a deck (`data from-deck`); otherwise it says "this study's data didn't come from a deck".

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `--deck-only` |  | compare the two decks only (no simulation; needs the deck task, not the run) |

**Example**

```bash
arsnt study compare SPE9_RB --deck-only
```

**Ask Claude:** "Is SPE9\_RB the same deck as SPE9?"

#### arsnt study run

Run the study's deck in Flow, store the results, complete the run task.

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `--timeout` |  | seconds to wait for the run (default 3600) |

**Example**

```bash
arsnt study run FieldA_WF
```

**Output:** *Needs the OPM Flow binary; not captured. Shows the same live progress as `arsnt run`, then stores the results and completes the run task.*

**Ask Claude:** "Run study FieldA\_WF."

#### arsnt study report

The study report: one HTML and Word document from the database, every number traced to its record (Study report in Working in a study). The summary and discussion are left for you to write; in Claude, the results viewer can draft them.

| Parameter | Meaning |
| --- | --- |
| `<name>` | The study |
| `--open` | Open the HTML report in the browser |

**Example**

```bash
arsnt study report TROLL_WEST --open
```

**Output** (Troll West after TC-08 and its forecast scenarios, on 2026-12-06; the path shortened)

```plain
Study report of TROLL_WEST: ~/arsnt-ws/data/files/studies/TROLL_WEST/report/report_20261206_162218.html (and the Word file report_20261206_162218.docx beside it), 77 numbers from the database, each traced in report_20261206_162218_trace.json. The summary and discussion are left for the engineer to write.
```

**Ask Claude:** "Write the study report for TROLL\_WEST."

### Data

#### arsnt data check

Report what the inbox holds and what is missing (writes nothing).

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt data check FieldA_WF
```

**Output**

```text
All four modelers have what they need.  (check only: nothing was written)
  pvt                 1 rows
  tops               12 rows  wells: A, B, C, D
  logs                4 files  wells: A, B, C, D  curves: PERM, PHIE, VSH
  geo_spec            1 rows
  contacts            1 rows
  scal                0 rock types
  wells               2 rows  wells: I1, P1
  surveys             4 rows  wells: I1, P1
  perforations        2 rows  wells: I1, P1
  controls            2 rows  wells: I1, P1
  history             0 rows
  files               9 files
  deck                0 rows
  fluid: ready
  geo: ready
  res: ready
  well: ready
    fluid [warning] CCE: no CCE data: the model can't be checked against it
    fluid [warning] DL: no DL data: the model can't be checked against it
    fluid [warning] Viscosity: no Viscosity data: the model can't be checked against it
  not recognised (left in the inbox): mystery.bin
```

**Ask Claude:** "What is in the FieldA\_WF inbox, and what is missing?"

#### arsnt data load

Convert the study inbox into the study data tables for the modelers. Same report as `check`, and the data is written.

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `--json` |  | print the result as JSON |
| `--complete` |  | once all four modelers are ready, start the study's data task and complete it (already done: says how to rebuild the models on the new data) |

**Example**

```bash
arsnt data load FieldA_WF
```

**Output**

```text
All four modelers have what they need.
  pvt                 1 rows
  tops               12 rows  wells: A, B, C, D
  logs                4 files  wells: A, B, C, D  curves: PERM, PHIE, VSH
  …
  not recognised (left in the inbox): mystery.bin
```

**Ask Claude:** "Load the FieldA\_WF data."

#### arsnt data show

What is loaded; with a dataset, its rows (logs: per-curve statistics; files: catalog).

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `<dataset>` | optional | without it, the summary. One of: wells, tops, surveys, perforations, controls, history, logs, files, deck, sources, issues, log\_curves, pvt\_samples, scal (the SCAL workbook's rock types), contacts (datum, OWC and GOC, with their source) |
| `--well` |  | only this well |
| `--limit` |  | rows to print (default 200) |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt data show FieldA_WF files
```

**Output**

```text
  documents  document   ok      notes.txt
  logs       las        ok      A.las  (A)
  logs       las        ok      B.las  (B)
  logs       las        ok      C.las  (C)
  logs       las        ok      D.las  (D)
  pvt        lab_report ok      PVT lab report WELL-A.xlsx
  specs      json       ok      grid.json
  tables     table      ok      picks.csv
  tables     table      ok      well data.xlsx
```

Other datasets print their rows as JSON, for example `logs` gives per-curve samples, depth range and min/mean/max per well.

**Ask Claude:** "Which files are loaded for FieldA\_WF?"

#### arsnt data verify

Check the filed originals are still the files that were loaded.

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt data verify FieldA_WF
```

**Output**

```text
All 9 files are as loaded.
```

**Ask Claude:** "Are the FieldA\_WF files still the ones we loaded?"

#### arsnt data from-deck

Reverse: read an existing deck into the study's data, so the study rebuilds it.

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `<deck>` | yes | the .DATA file (absolute, or relative to the study inbox) |
| `--check` |  | report only, write nothing |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt data from-deck HELLO_RB decks/HELLO.DATA
```

**Output**

```text
Read HELLO.DATA: grid 10 by 10 by 3 (300 active), 2 wells, 99 table rows; schedule model.
  fluid  pvto 55, pvdg 13, pvtw 1, density 1, rsvd 2
  geo
  res    rock 1, swof 9, sgof 10, contacts 1
  well   wells 2, well_completions 2, well_events 2
  coverage: {'regenerated': 11, 'mapped': 90, 'passthrough': 26}  period 2026-01-01 to 2031-01-01
    data  [warning] passthrough: 26 keyword(s) have no model home and are carried verbatim by the deck builder
    data  [warning] period: the study period comes from the deck: 2026-01-01 to 2031-01-01 (the study said 2026-11-01)
```

**Ask Claude:** "Make a study HELLO\_RB that rebuilds decks/HELLO.DATA."

#### arsnt data from-study

Take the input another study read from a deck (no new read of the deck). Copies the tables and files (checksums checked) and prints the same report as `from-deck`.

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | study name |
| `<source>` | yes | the study whose input to take |
| `--check` |  | report only, write nothing |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt data from-study SPE9_B SPE9_RB
```

**Ask Claude:** "Rebuild SPE9\_B from SPE9\_RB's input."

### Fluid

#### arsnt fluid template

Write the Excel lab report template.

| Parameter | Required | Description |
| --- | --- | --- |
| `<out>` | yes | the .xlsx file to write |
| `--example` |  | fill in the built-in demo oil |
| `--unit-system` |  | METRIC (default: °C, bar, sm3/sm3, kg/m3) or FIELD (°F, psia, scf/stb, rb/stb, lb/ft3); a FIELD workbook is converted to METRIC when it's read |

**Example**

```bash
arsnt fluid template lab.xlsx --example
```

**Output**

```text
template written: lab.xlsx
```

**Ask Claude:** "Give me the lab report template."

#### arsnt fluid build

Build a fluid model from an Excel lab report and submit it for review. With `--check` it only lists gaps. Exit 0: the model waits for review (`qc_ready`). If Bo, Rs or viscosity miss tolerance nothing is written and the result says `needs_decision`.

| Parameter | Required | Description |
| --- | --- | --- |
| `--input` | yes | the Excel lab report (from `fluid template`) |
| `--name` |  | model name, e.g. FieldA\_Oil |
| `--description` |  | free text stored with the version |
| `--eos` |  | equation of state for NeqSim: `PR` (default), `PR78`, `SRK` |
| `--volume-shift, --no-volume-shift` |  | Peneloux volume shift on or off (default on) |
| `--pseudo-components` |  | number of pseudo-components the C7+ fraction is lumped into (default 6) |
| `--origin` |  | `built` (a real model, default) or `demo` (kept apart from real models) |
| `--allow-default-stages` |  | use default separator stages when the lab report has none |
| `--accept-tolerance-miss` |  | write the model even if Bo, Rs or viscosity miss tolerance (otherwise it stops with `needs_decision`) |
| `--no-eos-regression` |  | keep the equation of state as characterised and tuned to the saturation pressure: Bo and Rs are only checked, not regressed to the lab's differential liberation, nor, with no DL, to the measured GOR and Bo (also on `arsnt study build fluid`) |
| `--no-recombination` |  | with no DL: keep the composition as given, the light ends not recombined to the measured GOR (it is still checked) (also on `arsnt study build fluid`) |
| `--check` |  | only read the workbook and list gaps |

**Example**

```bash
arsnt fluid build --input lab.xlsx --check
arsnt fluid build --input lab.xlsx --name FieldB_Oil
```

**Output** (of the second command)

```text
{
  "ok": true,
  "status": "qc_ready",
  "version_id": 2,
  "version": 1,
  "qc_report": "~/opm-agents/data/files/qc/fluid_FieldB_Oil_v1/fluid_qc.html",
  "qc_notebook": "~/opm-agents/data/files/qc/fluid_FieldB_Oil_v1/fluid_qc.ipynb",
  "qc_findings": {
    "pass": 14,
    "warn": 0,
    "fail": 0,
    "n/a": 5
  },
  "qc_overall": "pass",
…
```

**Ask Claude:** "Build a fluid model FieldB\_Oil from lab.xlsx."

#### arsnt fluid review

Open a fluid version in the review workbench: its QC report, your comments on its findings, and (from a terminal) approve or reject. The same as `arsnt review open fluid <version_id>`; see that entry for the output.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the fluid version id |
| `--port` |  | port on 127.0.0.1 (default: any free one) |
| `--no-open` |  | print the link only (e.g. for the Claude desktop browser pane) |

**Example**

```bash
arsnt fluid review 1
```

**Ask Claude:** "How do I review fluid version 1?" Claude gives you the command; it never starts the workbench itself.

#### arsnt fluid qc

Re-run the standard QC notebook for a draft version (after `return_to_draft`); prints the new report's file id. Then resubmit.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the draft version id |

**Example**

```bash
arsnt fluid qc 12
```

#### arsnt fluid investigate

Start an investigation notebook for a fluid version. Writes a starter notebook under the version's `investigations/` folder and prints its path.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the version to investigate |
| `--purpose` | yes | what to look into, e.g. "C7+ MW sensitivity on the CVD match" |
| `--open` |  | open it in VS Code (\[debug\] vscode\_bin) |

**Example**

```bash
arsnt fluid investigate 12 --purpose "C7+ MW sensitivity on the DL match" --open
```

**Ask Claude:** "Open an investigation on fluid version 12: C7+ MW sensitivity on the DL match."

#### arsnt fluid run-notebook

Execute an investigation notebook headlessly and export it to HTML next to it.

| Parameter | Required | Description |
| --- | --- | --- |
| `<path>` | yes | the investigation notebook (.ipynb) |

**Example**

```bash
arsnt fluid run-notebook data/files/qc/fluid_<model>_v<N>/investigations/01_<purpose>.ipynb
```

### Geo

#### arsnt geo build

Build a corner-point geo model from tops, logs and a spec. In a study use `study build geo` instead.

| Parameter | Required | Description |
| --- | --- | --- |
| `--tops` | yes, unless --from-proposal | tops table (well\_name, surface, x, y, tvd) |
| `--logs` |  | LAS or CSV log files |
| `--surveys` |  | deviation surveys (to convert LAS MD to TVD) |
| `--spec` | yes, unless --from-proposal | geo spec JSON (surfaces, layers, areal, contacts, petro, scal) |
| `--name` | yes, unless --from-proposal | model name, e.g. FieldA\_Geo |
| `--description` |  | free text stored with the version |
| `--from-proposal` |  | build an accepted review proposal: the base version's tops, logs and spec with its changes; takes no other option but --surveys |

**Example**

```bash
arsnt geo build --tops tops.csv --logs *.las --spec geo.json --name FieldX_Geo
arsnt geo build --from-proposal 1
```

**Output** (from `study build geo FieldA_WF` with auto-approve on, otherwise `qc_ready`; no Flow binary, so no static view)

```text
{
  "ok": true,
  "status": "approved",
  "version_id": 1,
  "qc_report": "~/opm-agents/data/files/qc/geo_FieldA_WF_Geo_v1/geo_qc.html",
  "qc_findings": {"pass": 17, "warn": 0, "fail": 0, "n/a": 0},
  "static_view_error": "the static view needs the OPM Flow binary ([paths] flow_bin = flow is not on PATH)",
  "grid": "10 x 10 x 5",
  …
}
```

**Ask Claude:** "Build the geo model from tops.csv, the LAS files and geo.json."

#### arsnt geo import

Import a grid made in other software as a geo model version: GRDECL, EGRID with its INIT, or RESQML 2.0.1 (see Importing a grid made in other software). In a study use `study build geo <study> --import` instead.

| Parameter | Description |
| --- | --- |
| `files` | The grid's files: the GRDECL geometry and property files, an `.egrid` and its `.init`, or an `.epc` (its `.h5` beside it) |
| `--name` | The geo model's name (required) |
| `--units` | `METRES` or `FEET`, for a file that doesn't say its units |
| `--as` | `METRIC` or `FIELD`: the unit system to convert to (default METRIC) |
| `--grid` | A RESQML package's grid, by title, when it holds more than one |
| `--kv-kh` | PERMZ = kv/kh × PERMX when the files have no PERMZ (default 0.1) |
| `--minpv`, `--pinch` | MINPV and the PINCH threshold for the deck |
| `--surveys` | Well surveys (CSV: well\_name, md, x, y, tvd) to place in the grid for the QC |
| `--description` | A note on the version |

**Example**

```bash
arsnt geo import IRAP_1005.GRDECL ACTNUM_0704.prop FAULT_JUN_05.INC PORO_0704.prop PERM_0704.prop --name NORNE_Geo --units METRIC --minpv 500 --pinch 0.001
```

**Ask Claude:** "Import the Petrel grid in the inbox as the geo model."

#### arsnt geo review

Open a geo version in the review workbench, a page on 127.0.0.1 where you look at it, pin comments, go back and forth with the geo modeler, preview changes and approve or reject (see Reviewing a model). Runs until Ctrl-C. Only a workbench you start from a terminal can approve or reject.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the geo version to open |
| `--port` |  | port on 127.0.0.1 (default: any free one) |
| `--no-open` |  | print the link only, e.g. for the Claude desktop browser pane |

**Example**

```bash
arsnt geo review 4
```

**Output**

```text
Geo review workbench for geo version 4:
  http://127.0.0.1:41333/?version_id=4#token=…
The link holds this session's review token: comments are written as you (gugun). Keep it to yourself. Ctrl-C stops it.
```

**Ask Claude:** "Review session on geo version 4." (the geo modeler waits for your comments; you start the workbench)

#### arsnt geo view

Static view: the geo model as EGRID + INIT (OPM Flow dry run) for ResInsight.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the geo version id |
| `--res` |  | include this res version's region arrays (default: the res on this geo) |
| `--no-res` |  | the geo model alone |
| `--open` |  | open it in ResInsight |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt geo view 7 --open
```

**Output:** *Needs the OPM Flow binary; not captured. Makes EGRID + INIT by a Flow dry run in `data/files/qc/geo_<model>_v<N>/static/`.*

**Ask Claude:** "Show geo version 7 in ResInsight."

#### arsnt geo qc

Re-run the standard QC notebook for a draft version (after `return_to_draft`); prints the new report's file id. Then resubmit.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the draft version id |

**Example**

```bash
arsnt geo qc 12
```

#### arsnt geo investigate

Start an investigation notebook for a geo version. Writes a starter notebook under the version's `investigations/` folder and prints its path.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the version to investigate |
| `--purpose` | yes | what to look into, e.g. "poor porosity fit at B in layer 2" |
| `--open` |  | open it in VS Code (\[debug\] vscode\_bin) |

**Example**

```bash
arsnt geo investigate 12 --purpose "porosity at B in layer 2" --open
```

**Ask Claude:** "Open an investigation on geo version 12: porosity at B in layer 2."

#### arsnt geo run-notebook

Execute an investigation notebook headlessly and export it to HTML next to it.

| Parameter | Required | Description |
| --- | --- | --- |
| `<path>` | yes | the investigation notebook (.ipynb) |

**Example**

```bash
arsnt geo run-notebook data/files/qc/geo_<model>_v<N>/investigations/01_<purpose>.ipynb
```

### Res

#### arsnt res template

Write the SCAL workbook template (rock types: Corey or measured tables).

| Parameter | Required | Description |
| --- | --- | --- |
| `<out>` | yes | the .xlsx file to write |
| `--example` |  | fill in an example: one Corey and one measured rock type |

**Example**

```bash
arsnt res template scal.xlsx --example
```

**Output**

```text
SCAL template written: scal.xlsx  (put it in the study's inbox, then arsnt data load)
```

**Ask Claude:** "Give me the SCAL workbook template."

#### arsnt res build

Build a res model on a geo version from a spec and submit it for review. In a study use `study build res` (after the geo task is done).

| Parameter | Required | Description |
| --- | --- | --- |
| `--spec` | yes, unless --from-proposal | res spec JSON (scal, rock, contacts, regions) |
| `--geo-version` | yes, unless --from-proposal | the geo version id it is defined on |
| `--name` | yes, unless --from-proposal | model name, e.g. FieldA\_Res |
| `--description` |  | free text stored with the version |
| `--scal` |  | a SCAL workbook (arsnt res template): its rock types replace the spec's scal |
| `--from-proposal` |  | build an accepted review proposal: the base version's spec with its changes, on the same geo version; takes no other option |

**Example**

```bash
arsnt res build --spec res.json --geo-version 7 --name FieldX_Res --scal scal.xlsx
arsnt res build --from-proposal 3
```

**Output** (from `study build res FieldA_WF` with auto-approve on)

```text
{
  "ok": true,
  "status": "approved",
  "version_id": 1,
  …
  "spoken_summary": "Res model FieldA_WF_Res version 1 passed its validator and was approved automatically (approval is disabled): 1 saturation region(s), 1 equilibration region(s), datum 2000 m at 200 bar on geo FieldA_WF_Geo v1."
}
```

**Ask Claude:** "Build the res model on geo version 7 with scal.xlsx."

#### arsnt res review

Open a res version in the review workbench: relative permeability and capillary pressure curves, regions, contacts, a contact section and aquifers; comments, threads, proposals, What-if previews of contact, SCAL and rock changes, and approve or reject. Same options as `geo review`.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the res version to open |
| `--port` |  | port on 127.0.0.1 (default: any free one) |
| `--no-open` |  | print the link only |

**Example**

```bash
arsnt res review 1
```

**Output**

```text
Res review workbench for res version 1:
  http://127.0.0.1:45409/?version_id=1#token=…
The link holds this session's review token: comments are written as you (gugun). Keep it to yourself. Ctrl-C stops it.
```

**Ask Claude:** "Review session on res version 1."

#### arsnt res qc

Re-run the standard QC notebook for a draft res version (after `return_to_draft`); prints the new report's file id. Then resubmit.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the draft version id |

**Example**

```bash
arsnt res qc 12
```

#### arsnt res investigate

Start an investigation notebook for a res version. Writes a starter notebook under the version's `investigations/` folder and prints its path.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the version to investigate |
| `--purpose` | yes | what to look into, e.g. "water below the OWC in EQLNUM 2" |
| `--open` |  | open it in VS Code (\[debug\] vscode\_bin) |

**Example**

```bash
arsnt res investigate 12 --purpose "kr end points" --open
```

**Ask Claude:** "Open an investigation on res version 12: kr end points."

#### arsnt res run-notebook

Execute an investigation notebook headlessly and export it to HTML next to it.

| Parameter | Required | Description |
| --- | --- | --- |
| `<path>` | yes | the investigation notebook (.ipynb) |

**Example**

```bash
arsnt res run-notebook data/files/qc/res_<model>_v<N>/investigations/01_<purpose>.ipynb
```

### Well

#### arsnt well build

Build a well model from CSV/Excel inputs and submit it for review.

| Parameter | Required | Description |
| --- | --- | --- |
| `--wells` |  | wells table (well\_name, x, y; type and phase for the completed wells) |
| `--surveys` |  | deviation surveys (well\_name, md and x, y, tvd or inc, azi) |
| `--perforations` |  | perforations (well\_name, date, top\_md, bottom\_md) |
| `--history` |  | production history (CSV/Excel, or the Volve workbook) |
| `--controls` |  | prediction controls (well\_name, date, control, rate, bhp) |
| `--groups` |  | well groups table |
| `--history-format` |  | `standard` (default) or `volve` |
| `--name` | yes | model name, e.g. FieldA\_Wells |
| `--start-date` |  | simulation start (YYYY-MM-DD); events before it are refused |
| `--geo-version` |  | geo version id: perforations are placed in its grid |
| `--unit-system` |  | `METRIC` (default) or `FIELD` |
| `--description` |  | free text stored with the version |
| `--allow-gaps` |  | build even when required inputs are missing |

**Example**

```bash
arsnt well build --wells w.csv --surveys s.csv --perforations p.csv \
    --history h.xlsx --history-format volve --controls c.csv \
    --name FieldX_Wells --geo-version 7 --start-date 2026-11-01
```

**Output** (a refusal: the controls are dated 2026-01-01, before the start date)

```text
{
  "ok": false,
  "status": "draft",
  "validator": {
    "errors": [{"rule": "date", "message": "event before start date 2026-11-01", "where": "well I1 2026-01-01 PREDICTION"}, …]
  },
  "spoken_summary": "Validator found 2 error(s). First: event before start date 2026-11-01. The draft is kept for fixing."
}
```

With a start date of 2026-01-01 the same tables pass: "Well model FieldA\_WF\_Wells version 1 passed its validator … 2 wells, 2 perforation records, 0 monthly history rows. The QC notebook flags 0 fail and 1 warn finding(s) for the reviewer."

**Ask Claude:** "Build the well model from these tables on geo version 7."

#### arsnt well review

Open a well version in the review workbench: the plan, well paths with perforations, perforated cells, history against measured, cumulative volumes and the schedule; comments, threads, and approve or reject. No proposals or previews: a well change is a data edit, which the modeler asks the data manager for. Same options as `geo review`.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the well version to open |
| `--port` |  | port on 127.0.0.1 (default: any free one) |
| `--no-open` |  | print the link only |

**Example**

```bash
arsnt well review 1
```

**Ask Claude:** "Review session on well version 1."

#### arsnt well qc

Re-run the standard QC notebook for a draft version (after `return_to_draft`); prints the new report's file id. Then resubmit.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the draft version id |

**Example**

```bash
arsnt well qc 12
```

#### arsnt well investigate

Start an investigation notebook for a well version. Writes a starter notebook under the version's `investigations/` folder and prints its path.

| Parameter | Required | Description |
| --- | --- | --- |
| `<version_id>` | yes | the version to investigate |
| `--purpose` | yes | what to look into, e.g. "P1 oil volume above measured" |
| `--open` |  | open it in VS Code (\[debug\] vscode\_bin) |

**Example**

```bash
arsnt well investigate 12 --purpose "P1 oil volume above measured" --open
```

**Ask Claude:** "Open an investigation on well version 12: P1 oil volume above measured."

#### arsnt well run-notebook

Execute an investigation notebook headlessly and export it to HTML next to it.

| Parameter | Required | Description |
| --- | --- | --- |
| `<path>` | yes | the investigation notebook (.ipynb) |

**Example**

```bash
arsnt well run-notebook data/files/qc/well_<model>_v<N>/investigations/01_<purpose>.ipynb
```

### Review (you only)

These commands are yours; agents can't run approvals. `approve` and `reject` ask you to type the word to confirm, so they only work at a terminal. `review proposal accept` asks you to type `accept` the same way. The review workbench (`arsnt review open <kind>`, or `arsnt <kind> review`) decides in the page instead, but only when you started it from a terminal.

#### arsnt review list

What is waiting for review: model versions and decks whose initial state waits for you.

No parameters besides `--config`.

**Example**

```bash
arsnt review list
```

**Output**

```text
  deck  id=1    FieldA_WF: initial state waiting (arsnt review accept-init 1)
1 waiting: fluid FieldB_Oil version 1.
  fluid id=2    FieldB_Oil v1  report: ~/opm-agents/data/files/qc/fluid_FieldB_Oil_v1/fluid_qc.html
```

**Ask Claude:** "What is waiting for my review?"

### arsnt review open

Open a model version in the review workbench, a page on 127.0.0.1: its QC report first, then comments with the modeler, then approve or reject (only when you started it from a terminal). Works for all four kinds; fluid shows its QC report, comments and the Decision box, without views or threads. `arsnt <kind> review <version_id>` does the same. Runs until Ctrl-C.

| Parameter | Required | Description |
| --- | --- | --- |
| `<kind>` | yes | `fluid`, `geo`, `res` or `well` |
| `<version_id>` | yes | the version id |
| `--port` |  | port on 127.0.0.1 (default: any free one) |
| `--no-open` |  | print the link only (e.g. for the Claude desktop browser pane) |

**Example**

```bash
arsnt review open fluid 1
```

**Output**

```plain
Fluid review workbench for fluid version 1:
  http://127.0.0.1:34435/?version_id=1#token=...
The link holds this session's review token: comments are written as you (<you>). Keep it to yourself. Ctrl-C stops it.
```

**Ask Claude:** "How do I review fluid version 1?" Claude gives you the command; it never starts the workbench itself.

#### arsnt review approve

Approve a model version against its QC report; the approval is tied to the report's sha256.

| Parameter | Required | Description |
| --- | --- | --- |
| `<kind>` | yes | model kind (`fluid`, `geo`, `res`, `well`) |
| `<version_id>` | yes | the version id (from `review list`) |
| `--comment` |  | recorded with the approval |

**Example**

```bash
arsnt review approve fluid 2 --comment 'Psat within 0.03%'
```

**Output**

```text
approve: fluid FieldB_Oil v1 (QC report 2026-11-23 20:26:52, ~/opm-agents/data/files/qc/fluid_FieldB_Oil_v1/fluid_qc.html)
Type 'approve' to confirm: approve
Approved fluid FieldB_Oil version 1.
```

**In your review session:** "Approve fluid FieldB\_Oil version 1." (reviewer tools; never the workspace session)

#### arsnt review reject

Reject a model version; the comment becomes feedback the modeler answers in its next version.

| Parameter | Required | Description |
| --- | --- | --- |
| `<kind>` | yes | model kind (`fluid`, `geo`, `res`, `well`) |
| `<version_id>` | yes | the version id |
| `--comment` | yes | why; becomes review feedback for the modeler |

**Example**

```bash
arsnt review reject geo 7 --comment "OWC should be 2165 m"
```

#### arsnt review comment

Comment on a model version; the modeler answers it in its next version.

| Parameter | Required | Description |
| --- | --- | --- |
| `<kind>` | yes | model kind (`fluid`, `geo`, `res`, `well`) |
| `<version_id>` | yes | the version commented on |
| `<text>` | yes | the comment |
| `--item` |  | what it is about, e.g. 'PERMX layer 3' or 'Psat' |
| `--severity` |  | `change` (default), `question` or `note` |

**Example**

```bash
arsnt review comment fluid 2 "Use the separator test GOR of 82 sm3/sm3" --item GOR
```

**Output**

```text
Comment 1 added to fluid FieldB_Oil v1.
```

**Ask Claude:** "Tell the fluid modeler to use the separator GOR of 82."

#### arsnt review feedback

Review comments and the modelers' answers (open ones unless `--all`).

| Parameter | Required | Description |
| --- | --- | --- |
| `--kind` |  | only this model kind (`fluid`, `geo`, `res`, `well`) |
| `--model` |  | model name |
| `--all` |  | answered comments too (default: open ones only) |

**Example**

```bash
arsnt review feedback --all
```

**Output**

```text
1 comment(s):
  #1    fluid FieldB_Oil v1 (change, GOR) Use the separator test GOR of 82 sm3/sm3
```

**Ask Claude:** "Which review comments are still open?"

#### arsnt review thread

A review comment's thread: your comment, the modeler's replies, proposals and their decisions, and whose turn it is. `--reply` writes in it as you; writing in an answered thread reopens it.

| Parameter | Required | Description |
| --- | --- | --- |
| `<feedback_id>` | yes | the comment's id (`review feedback` lists them) |
| `--reply` |  | your message |

**Example**

```bash
arsnt review thread 1
arsnt review thread 1 --reply "Try a 0.4 cut-off, and give TopRes 4 layers."
```

**Output**

```text
#1 geo GEO_REVIEW_TEST v1 [cell 9,3,2 B PORO] question, addressed
  2026-11-26 15:50:54  gugun: Is B's layer 2 porosity from the logs or the kriging? It looks high.
  2026-11-26 15:50:54  geo modeler [message]: From the logs: the cell holds 0.216 and B's upscaled layer-2 value is the same; the 0.5 Vsh cut-off keeps a shaly interval. (views: well)
  2026-11-26 15:50:55  gugun [message]: Try a 0.4 cut-off, and give TopRes 4 layers.
  2026-11-26 15:50:56  geo modeler [proposal]: Proposal #1 on v1: layers [3, 2] -> [4, 2]; petro.vsh_cutoff 0.5 -> 0.4. as asked Expected: B layer 2 PORO about the same; more NTG contrast
  2026-11-26 15:50:57  gugun [accepted]: Proposal #1 accepted: build it.
  2026-11-26 15:51:02  geo modeler [built]: Built v2 from proposal #1 (qc_ready).
  2026-11-26 15:51:09  geo modeler [answer]: addressed: v2: Vsh 0.4, TopRes in 4 layers
```

**Ask Claude:** "Show me the thread on comment 1."

#### arsnt review proposal

A review proposal (geo or res): show it, accept it (the modeler then builds it with `--from-proposal`) or reject it. Accept asks you to type `accept`; reject needs a comment, which goes into its threads.

| Parameter | Required | Description |
| --- | --- | --- |
| `<action>` | yes | `show`, `accept` or `reject` |
| `<proposal_id>` | yes | the proposal id |
| `--comment` |  | why (required to reject) |

**Example**

```bash
arsnt review proposal show 3
arsnt review proposal accept 3
arsnt review proposal reject 3 --comment "The RFT puts the OWC at 2065 m"
```

**Output** (`show`)

```text
Proposal 3 on res GEO_REVIEW_RES v1: built (built v2)
  changes: contacts.owc_depth 2100.0 -> 2060
  why: RFT pressure gradients
  threads: #3
```

**Ask Claude:** "What does proposal 3 change?"

#### arsnt review approve-hello

Approve the four hello demo models, then (run again) accept the hello deck's initial state. Type `approve` for the models; run it again after the deck initialises to accept the initial state.

No parameters besides `--config`.

**Example**

```bash
arsnt review approve-hello
```

#### arsnt review accept-init

Accept a deck's initial state (the initialisation view) so it can run. Look first: `arsnt results open --deck 1 --init`. Only an accepted initial state can run.

| Parameter | Required | Description |
| --- | --- | --- |
| `<deck_id>` | yes | the deck whose initial state you accept |
| `--comment` |  | recorded with the acceptance |

**Example**

```bash
arsnt review accept-init 1
```

#### arsnt review reject-init

Reject a deck's initial state; the comment goes to the model concerned.

| Parameter | Required | Description |
| --- | --- | --- |
| `<deck_id>` | yes | the deck |
| `--comment` | yes | what is wrong, e.g. 'oil below the OWC in EQLNUM 2' |
| `--to` |  | the model the comment is for: `fluid`, `geo`, `res` (default: contacts, SCAL, regions), `well` |

**Example**

```bash
arsnt review reject-init 1 --comment "oil below the OWC in EQLNUM 2" --to res
```

#### arsnt review hm

A history-match proposal: show it, accept it (raises a request to each parameter's model owner) or reject it.

| Parameter | Required | Description |
| --- | --- | --- |
| `<action>` | yes | `show`, `accept` or `reject` |
| `<proposal_id>` | yes | the match proposal id |
| `--comment` |  | why (required to reject) |

**Example**

```bash
arsnt review hm show 3
arsnt review hm accept 3
arsnt review hm reject 3 --comment "PERMX x 0.1 is not credible"
```

### Deck and import

#### arsnt deck build

Build a deck from a JSON spec. Needs four approved models on one geo version. In a study use `study build deck`.

| Parameter | Required | Description |
| --- | --- | --- |
| `--spec` | yes | deck spec JSON (see the deck-builder skill) |

**Example**

```bash
arsnt deck build --spec spec.json
```

**Output** (from `study build deck FieldA_WF`)

```text
{
  "ok": true,
  "deck_id": 1,
  "path": "~/opm-agents/data/files/decks/FieldA_WF/FIELDA_WF.DATA",
  "status": "validated",
  "init_review": "waiting",
  "models": {"fluid": "FieldA_WF_Oil v1", "geo": "FieldA_WF_Geo v1", "res": "FieldA_WF_Res v1", "well": "FieldA_WF_Wells v1"},
  …
}
```

**Ask Claude:** "Build the deck for FieldA\_WF."

#### arsnt deck init

Initialisation view: the deck at time zero (initial state, fluids in place) for ResInsight.

| Parameter | Required | Description |
| --- | --- | --- |
| `<deck_id>` | yes | the deck id |
| `--open` |  | open it in ResInsight |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt deck init 1 --open
```

**Output:** *Needs the OPM Flow binary; not captured. Runs the deck to time zero and reports fluids in place.*

**Ask Claude:** "Show deck 1 at time zero."

#### arsnt deck compare

Are two decks the same simulation deck? Parsed, not text: grid, tables, arrays, schedule.

| Parameter | Required | Description |
| --- | --- | --- |
| `<original>` | yes | the reference .DATA file |
| `<generated>` | yes | the .DATA file to compare with it |
| `--json` |  | print the full report as JSON |

**Example**

```bash
arsnt deck compare original.DATA rebuilt.DATA
```

**Output**

```text
The decks are the same simulation deck: grid, 99 table rows in 12 tables, 7 cell arrays and the schedule (80 report dates) match.
  grid      same
  tables    same
  arrays    same
  schedule  same
```

**Ask Claude:** "Is rebuilt.DATA the same deck as original.DATA?"

#### arsnt import deck

Import a deck into fluid, geo, res and well drafts for review, with a coverage report of what is regenerated, mapped or carried verbatim.

| Parameter | Required | Description |
| --- | --- | --- |
| `--input` | yes | the .DATA file to import |
| `--name` | yes | name for the imported models |

**Example**

```bash
arsnt import deck --input decks/HELLO.DATA --name HELLO_IMP
```

**Output**

```text
Imported HELLO.DATA as HELLO_IMP: fluid, geo, res and well models are waiting for your review. 26 keywords are carried verbatim; schedule is model.
{
  "name": "HELLO_IMP",
  "coverage": {
    "regenerated": 11,
    "mapped": 90,
    "passthrough": 26
  },
  "schedule_mode": "model",
  "versions": {
    "fluid": 3,
    "geo": 2,
    "res": 2,
    "well": 2
…
```

**Ask Claude:** "Import decks/HELLO.DATA as HELLO\_IMP."

#### arsnt import verify

After approval: rebuild, run both, compare.

| Parameter | Required | Description |
| --- | --- | --- |
| `--name` | yes | the import name |

**Example**

```bash
arsnt import verify --name HELLO_IMP
```

**Output:** *Needs the OPM Flow binary; not captured. Rebuilds the deck from the approved models, runs both and compares them.*

**Ask Claude:** "Verify the HELLO\_IMP round trip."

### Runs and results

#### arsnt run

Run a validated deck whose initial state is accepted, with live progress.

| Parameter | Required | Description |
| --- | --- | --- |
| `--deck` | yes | deck name (the latest validated deck with that name) or id |

**Example**

```bash
arsnt run --deck FieldA_WF
```

**Output:** *Needs the OPM Flow binary; not captured here.* The progress line looks like this (the example given in the README):

```text
running, report step 188/247, 03-Jul-2004, 73.4% of simulated time, 4m00s elapsed, about 1m27s left
```

**Ask Claude:** "Run deck FieldA\_WF."

#### arsnt runs list

Runs started by the run agent.

No parameters besides `--config`.

**Example**

```bash
arsnt runs list
```

**Output**

```text
No runs yet (runs started by the run agent are listed here).
```

**Ask Claude:** "Which runs are there?"

#### arsnt runs watch

Follow a run: report step, date, % done, elapsed, time left, stalls. Ctrl-C stops watching, not the run.

| Parameter | Required | Description |
| --- | --- | --- |
| `<run>` | optional | run id, a run folder or a run.log (default: the latest run) |
| `--interval` |  | seconds between updates (default 2.0) |
| `--once` |  | print the current progress once and exit |

**Example**

```bash
arsnt runs watch 12
```

#### arsnt runs store

```bash
arsnt runs store 12
```

Stores a finished run's results, for a run whose results weren't stored when it ended (its status stays `done`, not `stored`). Values Flow leaves undefined, such as the oil-efficiency ratio (ROEW) of a region that holds no oil, aren't stored; a vector with no defined value at all is named. Storing a run already stored changes nothing.

**Output:** *Needs the OPM Flow binary; not captured.* Same progress line as `run`; warns after 2 minutes without new log output, and prints the last log lines if Flow exits without finishing.

**Ask Claude:** "How is run 12 doing?"

#### arsnt results open

Open a run, a geo static view or a deck's initialisation view in ResInsight.

| Parameter | Required | Description |
| --- | --- | --- |
| `--run` |  | run id (default: the study's run, or the latest run) |
| `--study` |  | the study whose run to open |
| `--case` |  | an EGRID/.DATA path or a run folder |
| `--geo` |  | a geo version id: its static view (grid and properties, no simulation) |
| `--deck` |  | a deck id: its initialisation view (the dynamic model at time zero) |
| `--init` |  | with --deck: the initialisation view (the default for --deck) |
| `--dry-run` |  | print the command, don't start ResInsight |

**Example**

```bash
arsnt results open --study FieldA_WF
arsnt results open --geo 7
arsnt results open --deck 1 --init
```

**Output** (Norne, with ResInsight 2026.11 on a desktop)

```text
$ arsnt results open --run 1
Opening run 1 of deck NORNE_HM in ResInsight: NORNE_HM.EGRID, with its summary vectors.
$ arsnt results open --deck 1 --init
Opening initialisation view of deck 1 (time zero) in ResInsight: INIT_NORNE_HM.EGRID, with its summary vectors.
```

**Output** (a study with no run yet)

```text
Nothing to open: study FieldA_WF has no finished run yet.
```

**Ask Claude:** "Show FieldA\_WF's run in ResInsight."

### History matching

The outputs below are real, captured on 2026-11-24 with OPM Flow: on Norne imported as a study (`observations` to `match-report`, against its own 1997–2006 history) and on the hello box with a synthetic truth (`optimise` to `confirm`: PERMX ×0.5 in layer 1 and Corey nw 3 to recover). Workspace paths are shortened to `~/hm-demo`. The History matching and Prediction sections of Working in a study shows how they fit together, from misfit to confirmation. Four options recur, with the same meaning everywhere:

| Option | Meaning |
| --- | --- |
| `--study` | the study whose measured production (`data_production`) is the observation |
| `--source` | where the observations come from: `auto` (default), `data_production`, `deck_history` (the deck's W\*H vectors) or `run` (another run) |
| `--truth-run` | with `--source run`: the run taken as truth |
| `--objective` | JSON: weights, sigma, period, exclude\_wells, include\_honoured |

#### arsnt hm observations

What can be matched: per well, the quantities with data and the history control.

| Parameter | Required | Description |
| --- | --- | --- |
| `--run` |  | a run: its deck's history and controls |
| `--study`, `--source`, `--truth-run` |  | see above |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt hm observations --run 1
```

**Output** (Norne: 30 wells, the deck's own history)

```text
source deck_history, 1997-12-01 to 2006-11-01, 8424 points
  B-1BH    gas 11/108, oil 11/108, water 7/108  control ORAT/RESV, honoured oil
  B-1H     gas 67/108, oil 67/108, water 35/108  control ORAT/RESV, honoured oil
  B-2H     gas 108/108, oil 108/108, water 41/108  control ORAT/RESV, honoured oil
  B-3H     gas 84/108, oil 84/108, water 58/108  control ORAT/RESV, honoured oil
  B-4BH    gas 19/108, oil 19/108, water 18/108  control ORAT/RESV, honoured oil
  B-4DH    gas 29/108, oil 29/108, water 24/108  control ORAT/RESV, honoured oil
  B-4H     gas 22/108, oil 22/108, water 4/108  control ORAT/RESV, honoured oil
  C-1H     gas_inj 48/108, water_inj 64/108
  …
  F-1H     water_inj 87/108
  K-3H     gas 2/108, oil 2/108, water 2/108  control ORAT/RESV, honoured oil
```

**Ask Claude:** "What can we match in FieldA\_WF?"

#### arsnt hm misfit

Misfit of a finished run per well and quantity, worst terms first.

| Parameter | Required | Description |
| --- | --- | --- |
| `<run>` | yes | the run id |
| `--objective`, `--study`, `--source`, `--truth-run` |  | see above |
| `--terms` |  | how many terms to list (default 20) |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt hm misfit 1 --objective sigma.json --terms 10
```

**Output** (σ for a field: rates 10 % with a floor of 20 sm3/d, gas 5000, BHP 10 bar, in `sigma.json` as `{"sigma": {...}}`)

```text
Run 1 against deck history: misfit 47.39 over 7899 points. D-1CH: cumulative water +545 % (misfit 1547.0); B-3H: cumulative water +57 % (misfit 678.9); E-3AH: cumulative water +507 % (misfit 320.1).
  D-1CH    water     misfit   1547.020  n  108  cum +545.0 %
  B-3H     water     misfit    678.911  n  108  cum +57.0 %
  E-3AH    water     misfit    320.128  n  108  cum +507.5 %
  E-2H     water     misfit    112.936  n  108  cum +79.6 %
  E-3CH    water     misfit    102.015  n  108  cum +3.7 %
  D-2H     water     misfit     92.129  n  108  cum +2.5 %
  E-1H     water     misfit     86.358  n  108  cum +59.2 %
  D-1H     water     misfit     80.067  n  108  cum +26.8 %
  D-3BH    water     misfit     75.763  n  108  cum +729.6 %
  B-1H     water     misfit     45.995  n  108  cum +17.4 %
```

**Ask Claude:** "How well does run 12 match the history?"

#### arsnt hm report

The HM report of a run: a notebook and its HTML, observed against simulated per well.

| Parameter | Required | Description |
| --- | --- | --- |
| `<run>` | yes | the run id |
| `--objective`, `--study`, `--source`, `--truth-run` |  | see above |

**Example**

```bash
arsnt hm report 1 --objective sigma.json
```

**Output**

```text
Run 1 against deck history: misfit 47.39 over 7899 points. D-1CH: cumulative water +545 % (misfit 1547.0); B-3H: cumulative water +57 % (misfit 678.9); E-3AH: cumulative water +507 % (misfit 320.1). Report written.
~/hm-demo/files/hm/report_run1_20261124_081039/hm_report.html
```

**Ask Claude:** "Make the HM report for run 12."

#### arsnt hm targets

What parameters can act on in a deck: zones, layers, faults, SATNUMs, aquifers, with current values.

| Parameter | Required | Description |
| --- | --- | --- |
| `--deck` | yes | the deck id |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt hm targets --deck 1
```

**Output** (Norne: no zones on an imported grid, so parameters target layer ranges)

```text
grid 46 x 112 x 22
  no zones: target layer ranges. Mean per layer:
  layer 1   PERMX    212.8  PERMZ    42.56  PORO 0.1175
  layer 2   PERMX      137  PERMZ    5.481  PORO 0.1112
  layer 3   PERMX     30.5  PERMZ    7.625  PORO 0.09532
  layer 4   PERMX        0  PERMZ        0  PORO      0
  layer 5   PERMX    59.12  PERMZ    7.685  PORO 0.1041
  …
  layer 22  PERMX    452.1  PERMZ    452.1  PORO 0.1139
  fault m_west       MULTFLT 1
  fault BC           MULTFLT 0.1
  fault m_north      MULTFLT 1
  … (61 faults in all)
  SATNUM 1: tabulated
  SATNUM 2: tabulated
kinds: permx_mult, permz_mult, poro_mult, multflt, corey_nw, corey_now, corey_ng, corey_nog, krw_max, krg_max, sorw, swc, aquifer_volume_mult, aquifer_pi_mult
```

**Ask Claude:** "What can a history match change in deck 1?"

#### arsnt hm setup

Check and store a history-match setup; prints the read-back. Nothing runs yet.

| Parameter | Required | Description |
| --- | --- | --- |
| `<name>` | yes | a name for the history match |
| `--deck` | yes | the deck id |
| `--params` | yes | JSON: `[parameters]` or `{"parameters": [...], "objective": {...}}` (a JSON file) |
| `--study`, `--source`, `--truth-run` |  | see above |

Each parameter has a `name`, a `kind` (from `hm targets`), a `target` (`zone`, `layers`, `satnum`, `fault` or `aquifer`) and `low` / `high`:

```json
[{"name": "kx_top", "kind": "permx_mult", "target": {"zone": "TopRes"}, "low": 0.4, "high": 2.5},
 {"name": "kz",     "kind": "permz_mult", "target": {},                 "low": 0.1, "high": 10},
 {"name": "nw",     "kind": "corey_nw",   "target": {"satnum": 1},      "low": 1.5, "high": 4}]
```

**Example**

```bash
arsnt hm setup NORNE_HM --deck 1 --params params.json --source deck_history
```

**Output** (`params.json` holds `{"parameters": [...], "objective": {"sigma": ...}}`: PERMX per formation and four faults)

```text
History match NORNE_HM (revision 1) on deck 1: 8 parameter(s): kx_Garn: permx x 0.3-3 log in layers 1-3 (start 1); kx_Ile: permx x 0.3-3 log in layers 5-11 (start 1); kx_Tofte: permx x 0.3-3 log in layers 12-14 (start 1); kx_Tilje: permx x 0.3-3 log in layers 15-22 (start 1); tf_BC: multflt 0.001-1 log in fault BC (start 0.1); tf_DI: multflt 0.001-1 log in fault DI (start 0.1); tf_C_01: multflt 0.001-1 log in fault C_01 (start 0.01); tf_E_01: multflt 0.001-1 log in fault E_01 (start 0.01). Observations: the deck's history. σ: oil 10% (floor 20), water 10% (floor 20), BHP 10.
hm id 1, revision 1
```

**Ask Claude:** "Set up a match on deck 1: PERMX per zone 0.4 to 2.5, PERMZ 0.1 to 10, Corey nw 1.5 to 4."

#### arsnt hm base

The base case's misfit (runs the base deck if it has no finished run).

| Parameter | Required | Description |
| --- | --- | --- |
| `<hm>` | yes | history match name or id |

**Example**

```bash
arsnt hm base NORNE_HM
```

**Output** (the deck's own run is the base case: nothing runs)

```text
job 1: 1 case(s), 3 at a time
Job 1 (base) is done: 1 of 1 case(s) done, 0 running, 0 failed; best misfit 47.4 (case 0).
```

#### arsnt hm sensitivity

Each parameter at its low and high end, run in parallel within `[hm]` capacity; prints the tornado.

| Parameter | Required | Description |
| --- | --- | --- |
| `<hm>` | yes | history match name or id |

**Example**

```bash
arsnt hm sensitivity NORNE_HM
```

**Output** (17 Norne cases, 3 at a time, about 5 min each)

```text
job 2: 17 case(s), 3 at a time
  case 1: done in 323 s
  case 2: done in 329 s
  case 3: done in 342 s
  …
Job 2 (sensitivity) is done: 17 of 17 case(s) done, 0 running, 0 failed; best misfit 40.8 (case 16). Most improving: tf_E_01 at its high end (-6.63), kx_Tofte at its low end (-6.08), kx_Ile at its high end (-3.68). No effect: kx_Garn, tf_BC.
   1. tf_E_01          low      65.44  high      40.76  best reduction 6.627
   2. kx_Tofte         low       41.3  high      67.54  best reduction 6.083
   3. kx_Ile           low      72.73  high      43.71  best reduction 3.679
   4. kx_Tilje         low      45.93  high      73.42  best reduction 1.459
   5. tf_DI            low      47.58  high      46.68  best reduction 0.7099
   6. kx_Garn          low      47.45  high      47.25  best reduction 0.1352
   7. tf_C_01          low       50.3  high      50.96  best reduction 0
   8. tf_BC            low       47.4  high       47.4  best reduction 0
```

**Ask Claude:** "Run the sensitivity for FA\_HM1."

#### arsnt hm status

A history-match job's progress or result.

| Parameter | Required | Description |
| --- | --- | --- |
| `<job>` | yes | the job id (printed when a job starts) |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt hm status 2
```

**Output**

```text
Job 2 (sensitivity) is done: 17 of 17 case(s) done, 0 running, 0 failed; best misfit 40.8 (case 16). Most improving: tf_E_01 at its high end (-6.63), kx_Tofte at its low end (-6.08), kx_Ile at its high end (-3.68). No effect: kx_Garn, tf_BC.
```

**Ask Claude:** "How is the sensitivity going?"

#### arsnt hm stop

Stop a job; started again, it continues where it stopped.

| Parameter | Required | Description |
| --- | --- | --- |
| `<job>` | yes | the job id |
| `--now` |  | kill the running cases |

**Example**

```bash
arsnt hm stop 4
```

**Ask Claude:** "Stop the sensitivity."

#### arsnt hm cases

The evaluated cases, best first.

| Parameter | Required | Description |
| --- | --- | --- |
| `<hm>` | yes | history match name or id |
| `--order` |  | `misfit` (best first, default) or `case` |
| `--limit` |  | how many (default 20) |
| `--json` |  | print the result as JSON |

**Example**

```bash
arsnt hm cases NORNE_HM --limit 6
```

**Output**

```text
  case  16 done    misfit      40.76  tf_E_01 high  [kx_Garn=1, kx_Ile=1, kx_Tofte=1, kx_Tilje=1, tf_BC=0.1, tf_DI=0.1, tf_C_01=0.01, tf_E_01=1]
  case   5 done    misfit       41.3  kx_Tofte low  [kx_Garn=1, kx_Ile=1, kx_Tofte=0.3, kx_Tilje=1, tf_BC=0.1, tf_DI=0.1, tf_C_01=0.01, tf_E_01=0.01]
  case   4 done    misfit      43.71  kx_Ile high  [kx_Garn=1, kx_Ile=3, kx_Tofte=1, kx_Tilje=1, tf_BC=0.1, tf_DI=0.1, tf_C_01=0.01, tf_E_01=0.01]
  case   7 done    misfit      45.93  kx_Tilje low  [kx_Garn=1, kx_Ile=1, kx_Tofte=1, kx_Tilje=0.3, tf_BC=0.1, tf_DI=0.1, tf_C_01=0.01, tf_E_01=0.01]
  case  12 done    misfit      46.68  tf_DI high  [kx_Garn=1, kx_Ile=1, kx_Tofte=1, kx_Tilje=1, tf_BC=0.1, tf_DI=1, tf_C_01=0.01, tf_E_01=0.01]
  case   2 done    misfit      47.25  kx_Garn high  [kx_Garn=3, kx_Ile=1, kx_Tofte=1, kx_Tilje=1, tf_BC=0.1, tf_DI=0.1, tf_C_01=0.01, tf_E_01=0.01]
```

**Ask Claude:** "Which cases are best so far?"

#### arsnt hm case

One case in detail (JSON).

| Parameter | Required | Description |
| --- | --- | --- |
| `<hm>` | yes | history match name or id |
| `<case>` | yes | the case number |

**Example**

```bash
arsnt hm case NORNE_HM 16
```

**Output**

```text
{
  "id": 17,
  "hm_id": 1,
  "job_id": 2,
  "case_no": 16,
  "values_key": "{\"kx_Garn\": 1.0, \"kx_Ile\": 1.0, \"kx_Tilje\": 1.0, \"kx_Tofte\": 1.0, \"tf_BC\": 0.1, \"tf_C_01\": 0.01, \"tf_DI\": 0.1, \"tf_E_01\": 1.0}",
  "label": "tf_E_01 high",
  "status": "done",
  "run_id": null,
  "run_dir": "~/hm-demo/files/hm/NORNE_HM_r1/case_16",
  "smspec_path": "~/hm-demo/files/hm/NORNE_HM_r1/case_16/run/NORNE_HM.SMSPEC",
  "pid": null,
  "returncode": 0,
  "misfit": 40.7598517535471,
  "points": 7899,
  "wall_s": 253.9,
  "error": null,
  "started_at": "2026-11-24T08:04:53",
  "finished_at": "2026-11-24T08:09:07",
  "values": {
    "kx_Garn": 1.0,
    "kx_Ile": 1.0,
    "kx_Tofte": 1.0,
    "kx_Tilje": 1.0,
    "tf_BC": 0.1,
    "tf_DI": 0.1,
    "tf_C_01": 0.01,
    "tf_E_01": 1.0
  },
  "terms": [
    {
      "well": "D-1CH",
      "quantity": "water",
      "n": 108,
      "misfit": 1473.1672971125313,
      "sum_sq": 159102.06808815338,
      "in_total": true,
      "cum_obs": 266497.80274391174,
      "cum_sim": 1689148.4205810279,
      "cum_error_pct": 533.8320253260014,
      "weight": 1.0,
    …  (one entry per well and quantity, worst first)
```

#### arsnt hm match-report

The HM report of a history match: best and base case, tornado.

| Parameter | Required | Description |
| --- | --- | --- |
| `<hm>` | yes | history match name or id |

**Example**

```bash
arsnt hm match-report NORNE_HM
```

**Output**

```text
History match NORNE_HM: best case 16 (tf_E_01 high) misfit 40.8, base 47.4. Report written.
~/hm-demo/files/hm/NORNE_HM_r1/report_20261124_081047/hm_report.html
```

**Ask Claude:** "Show me the match report."

#### arsnt hm optimise

Bounded least squares from the best case so far (foreground, restartable).

| Parameter | Required | Description |
| --- | --- | --- |
| `<hm>` | yes | history match name or id |
| `--start` |  | `best` (from the best case so far, default) or `start` (from the setup values) |
| `--budget-runs` |  | stop after this many Flow runs (default 200) |
| `--budget-hours` |  | stop after this many hours |
| `--target` |  | stop at this misfit |

**Example**

```bash
arsnt hm optimise SYN --start start --budget-runs 100
```

**Output** (hello, from the start values; the truth is kx\_L1 0.5, nw 3)

```text
job 1: least squares, up to 100 case(s), 4 at a time
  case 1: done in 2 s
  case 2: done in 2 s
  case 3: done in 1 s
  …
  case 16: done in 1 s
  case 17: done in 1 s
Job 1 (optimise) is done: 18 of 18 case(s) done, 0 running, 0 failed; best misfit 3.04e-11 (case 15).
  stopped because xtol after 6 iteration(s), 18 case(s); best case 15 misfit 3.036e-11 (base 1.204)
    kx_L1 = 0.500001
    nw = 2.99999
```

**Ask Claude:** "Optimise FA\_HM1 from the best case."

#### arsnt hm propose

A match proposal from the best case: values rounded, run as its own case, for your review.

| Parameter | Required | Description |
| --- | --- | --- |
| `<hm>` | yes | history match name or id |
| `--case` |  | propose this case instead of the best |
| `--note` |  | a note for the reviewer |
| `--digits` |  | significant figures of the proposed values (default 3) |

**Example**

```bash
arsnt hm propose SYN --note "synthetic truth"
```

**Output**

```text
Proposal 1 for SYN: misfit 0 (base 1.2). geo: PERMX and PERMY x 0.5 in layers 1. res: Corey nw 3 in SATNUM 1 (was 2). The engineer reviews it with: arsnt review hm show 1.
```

Then, as the engineer:

```bash
arsnt review hm show 1
```

```text
Proposal 1 for history match SYN (revision 1, deck 1): proposed
  misfit 0 (base 1.204), case 18
  geo: PERMX and PERMY x 0.5 in layers 1
  res: Corey nw 3 in SATNUM 1 (was 2)
  report: ~/hm-demo/files/hm/SYN_r1/report_20261124_073634/hm_report.html
  decide: arsnt review hm accept 1   or   arsnt review hm reject 1 --comment '...'
```

```bash
arsnt review hm accept 1
```

```text
Proposal 1 accepted.
  No study: give these changes to the modelers yourself:
    geo: PERMX and PERMY x 0.5 in layers 1
    res: Corey nw 3 in SATNUM 1 (was 2)
```

**Ask Claude:** "Propose the best case."

#### arsnt hm proposal

A match proposal (JSON).

| Parameter | Required | Description |
| --- | --- | --- |
| `<proposal_id>` | yes | the proposal id |

**Example**

```bash
arsnt hm proposal 1
```

**Output** (before the decision)

```text
{
  "id": 1,
  "hm_id": 1,
  "case_id": 19,
  "note": "synthetic truth",
  "status": "proposed",
  "reviewer": null,
  "comment": null,
  "report_path": "~/hm-demo/files/hm/SYN_r1/report_20261124_073634/hm_report.html",
  "confirm_run_id": null,
  "confirm_json": null,
  "created_at": "2026-11-24 04:36:34",
  "decided_at": null,
  "values": {
    "kx_L1": 0.5,
    "nw": 3.0
  },
  "flags": {
    "at_bound": [],
    "wells_worse": [],
    "from_case": 15,
    "from_case_misfit": 3.0360346264018556e-11,
    "digits": 3
  },
  "requests": {
    "changes": {
      "geo": [
        "PERMX and PERMY x 0.5 in layers 1"
      ],
      "res": [
        "Corey nw 3 in SATNUM 1 (was 2)"
      ]
    }
  },
  "confirm": null,
  "hm": {
    "id": 1,
    "name": "SYN",
    "revision": 1,
    "study": null,
    "deck_id": 1
  },
  "case_no": 18,
  "misfit": 0.0,
  "base_misfit": 1.2043894615260846
}
```

#### arsnt hm confirm

Does a run of the rebuilt deck equal the proposal's case? A confirmed proposal is what lets the study's `match` task complete.

| Parameter | Required | Description |
| --- | --- | --- |
| `<proposal_id>` | yes | the proposal id |
| `--run` | yes | the run of the deck built from the modelers' new versions |

**Example**

```bash
arsnt hm confirm 1 --run 3
```

**Output** (run 3: the deck rebuilt from geo, res and well versions with PERMX ×0.5 in layer 1 and nw 3)

```text
Proposal 1 confirmed: run 3 equals case 18 on 720 monthly values (largest difference 0.0e+00).
```

**Ask Claude:** "Does run 15 confirm proposal 3?"

### Forecast scenarios

Forecast cases of a study, from its base (the confirmed history match, else the study's run); see Forecast scenarios in Working in a study. The outputs below are real, captured on 2026-12-06 with OPM Flow on the Troll West study (TC-08), with a water injector added down-dip (`testing/forecast_check.py`). Workspace paths are shortened to `~/arsnt-ws`.

#### arsnt scenario create

Make a scenario: its well model version (from the data folder, or the base's) and, once that version is approved, its deck. The initial state is carried over from the base deck when the fluids in place are the same.

| Parameter | Meaning |
| --- | --- |
| `<study>` `<name>` | The study, and the scenario's name (letters, digits, - and \_) |
| `--end <date>` | The scenario's end date, YYYY-MM-DD, after the base deck's |
| `--data <folder>` | CSV or Excel tables: wells, surveys, perforations (MD, or cells i, j, k1, k2) for new wells; controls from a date for any well. Without it, the base wells run on to the end date |
| `--description <text>` | What the scenario tries |
| `--json` | The full result as JSON |

**Example**

```bash
arsnt scenario create TROLL_WEST injw --end 2040-01-01 --data ~/troll-injector --description "P1 and P2 with water injector I1 down-dip from 2027"
```

**Output**

```plain
Scenario injw of study TROLL_WEST: base deck TROLL_WEST (the study's run), new wells I1, to 2040-01-01. Deck TROLL_WEST_injw is built and passed the OPM parser. Initial state accepted: carried over from deck 1 (same fluid, geo and res, same fluids in place), accepted by gugun.
```

**Ask Claude:** "Make a forecast scenario for TROLL\_WEST to 2040 with the injector in \~/troll-injector."

#### arsnt scenario list

The study's scenarios, each with its status, well version, deck, run and next step.

| Parameter | Meaning |
| --- | --- |
| `<study>` | The study |
| `--json` | The full result as JSON |

**Example**

```bash
arsnt scenario list TROLL_WEST
```

**Output**

```plain
  base             run    to 2040-01-01  well TROLL_WEST_Wells v1 (approved)  deck 2  run 2  next: compare it
  inj              run    to 2040-01-01  well TROLL_WEST_Wells_inj v1 (approved)  deck 3  run 3  next: compare it
  injw             run    to 2040-01-01  well TROLL_WEST_Wells_injw v1 (approved)  deck 4  run 4  next: compare it
Study TROLL_WEST has 3 scenario(s): base run; inj run; injw run.
```

**Ask Claude:** "Which forecast scenarios does TROLL\_WEST have?"

#### arsnt scenario build

Build a scenario's deck after its well version is approved (`create` does it at once when the version is approved already).

| Parameter | Meaning |
| --- | --- |
| `<study>` `<name>` | The study and the scenario |
| `--json` | The full result as JSON |

#### arsnt scenario run

Run a scenario's deck to its end date and wait for it. Refused until the well version is approved and the deck's initial state accepted.

| Parameter | Meaning |
| --- | --- |
| `<study>` `<name>` | The study and the scenario |
| `--timeout <s>` | Seconds to wait for the run |
| `--json` | The full result as JSON |

**Example**

```bash
arsnt scenario run TROLL_WEST injw
```

**Output**

```plain
Scenario injw ran (run 3) and its results are stored. Stored 52 vectors for run 3. At the end: FOPR 42.2, FPR 149, FWCT 0.957.
```

**Ask Claude:** "Run the injw scenario."

#### arsnt scenario compare

The comparison report of the scenarios that have run, with the base run: field rates, cumulatives, recovery factor, well rates and each case at its end date. Kept in the study folder and listed with its QC reports; it completes the study's forecast task.

| Parameter | Meaning |
| --- | --- |
| `<study>` | The study |
| `[names …]` | The scenarios to compare (default: every one that has run) |
| `--open` | Open the report in the browser |
| `--json` | The full result as JSON |

**Example**

```bash
arsnt scenario compare TROLL_WEST base injw
```

**Output**

```plain
Compared 2 scenario(s) to their end dates: base run: oil 191,000 sm3, recovery 0.09%; base: oil 248,120 sm3, recovery 0.12%; injw: oil 300,071 sm3, recovery 0.15%. Report: ~/arsnt-ws/data/files/studies/TROLL_WEST/forecast/compare_20261206_155101/forecast_compare.html
```

**Ask Claude:** "Compare the forecast scenarios of TROLL\_WEST."
