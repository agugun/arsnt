Every `arsnt` command, in two groups, Setup and health and Workflow (by stage): what it does, its parameters, an example, the output it prints, and what to ask your AI tool instead. Outputs are from real runs; your numbers, ids and paths will differ (paths shortened to `~/ars-agents`); where a command needs the OPM Flow binary or ResInsight, which the capture machine didn't have, that is said instead of an output.

**How to read an entry.** Parameters in `<angle brackets>` are positional and required unless marked optional; `--options` are optional unless marked required. Every command also takes `--config <path>` (which workspace; default: `--config`, then `ARSNT_CONFIG`, then `./arsnt.toml`, then `~/.config/arsnt/arsnt.toml`) and `-h` for its help. Commands that print JSON exit with code 0 on success and 2 when something needs you.

**Asking your AI tool instead.** In the workspace, the agents run these for you; each entry gives a sample prompt. For human approval, use the supported controls in Studio or follow the terminal procedure in Approving a model.

## Projects and Remaster commands

arsnt projects --json lists each project’s type, ID, name, root and status. Use the ID and type to tell same-named projects apart.

arsnt remaster run decks/SPE1CASE1.DATA --name SPE1 --rebuild

The deck must exist. Choose a name containing letters, digits, underscores or hyphens. A rerun replaces that Remaster’s output. Omit --rebuild to skip the private rebuild and comparison. The six stages are inspect, extract, package, rebuild, compare and report.

Use arsnt remaster list --json to list Remasters and arsnt remaster status SPE1 --json to inspect comparison.verdict. A match indicates agreement on the checks performed. For differs, inspect the failed level in reports/report.md. For incomplete, check what was unavailable. A run without --rebuild returns not_run. For not_recorded, preserve the earlier report and repeat under a new name with --rebuild. A skipped dynamic check provides no forecast validation.

arsnt remaster remove SPE1 deletes the Remaster folder. Keep any required evidence before removal. The source deck and independent Study remain in place.

## Without an AI tool

You can use ARSNT Core from the terminal without an AI account. In the terminal you prepare each input yourself and move the study along; with an AI tool the agents do that, and you review and decide.

| Step | In the terminal: you prepare | With an AI tool: the agent does |
|----|----|----|
| Load the data | `arsnt data check`, `arsnt data load`. You put the files in the inbox and fix what is missing. | The data manager finds files by the name you say, explains what is missing and why, and answers the modelers' data requests. |
| Fluid model | `arsnt fluid template`, `arsnt study build fluid`. You type the lab report into the template and choose the options. | The fluid modeler chooses the options from your description, investigates each QC finding, and answers your comments in its next version. |
| Geo and res models | `arsnt study build geo` / `res`. You write `geo.json` and `res.json`. | The geo and res modelers write the spec from your words, reply in the review workbench, preview a change and propose it for you to accept. |
| Well model | `arsnt study build well`. You prepare the well, survey, perforation and control tables. | The well modeler builds from your description, and turns a review comment about the wells into a data request. |
| Review | `arsnt review list`, `open`, `comment`, `approve`, `reject`. Comments wait until you act on them. | The modelers answer your comments in threads, with views and investigation notebooks. |
| Deck and run | `arsnt study build deck`, `arsnt study run`, `arsnt runs`. | The deck builder and run agent build, run, watch and compare, and explain what they find. |
| History matching | `arsnt hm …`. You choose the parameters, ranges and cases. | The history matcher sets it up, runs the sensitivities, reads them and proposes a match for you to accept. |
| The study | `arsnt study status`, `arsnt study task`. You hand each task on. | The `study` skill gives each agent its ready task. |

**What stays the same.** Every number comes from ARSNT's tools, never from the AI. You decide whether to approve or reject a model. Normal agent permissions exclude these decisions. Agents read back before changing data or starting a run, and wait for your yes. Both ways use the same database and files, so you can switch between them in the middle of a study.

## Installing, upgrading and workspaces

### Prerequisites

Check these before you install. You don't install OPM Flow, Java or the Python packages yourself: `get.sh` does that.

| You need | Check | Notes |
|----|----|----|
| Ubuntu 24.04 or newer with `sudo` | `lsb_release -d` | Without sudo: the pipx install (below), on a machine that has Java 17 and Flow |
| Python 3.11 or newer | `/usr/bin/python3 --version` | Only for the pipx or clone install; the apt package brings its own Python |
| About 5 GB free disk | `df -h ~` | Norne runs and HM variants need more; see `[hm] min_free_disk_mb` |
| A Claude account for Claude Code, or a personal plan for another AI tool (see Getting started) |  | Only for the agents; the CLI works without it |

### The Ubuntu install, step by step

`get.sh` adds ARSNT's signed apt repository and the OPM PPA, then installs the `arsnt` package (ARSNT with its own Python, in `/opt/arsnt`), Java 17 and OPM Flow. Then it creates the workspace, `~/ars-agents` (or updates it, if it's there already) and checks it with `arsnt doctor`. `WORKSPACE=<folder>` before `bash` puts the workspace elsewhere; `NO_WORKSPACE=1` only installs. New workspaces require a choice. For unattended installation, set CLIENT=none before bash get.sh for command line only, or specify claude, codex or antigravity. For the clone install of earlier releases (developers), `INSTALL=clone` before `bash`.

To create a workspace yourself (after the pipx install, or `NO_WORKSPACE=1`); it does the same checks:

`arsnt workspace create ~/ars-agents`

It also adds the workspace and its busiest folders as variables to your shell's startup file (`~/.bashrc`, or `~/.zshrc` for zsh), so commands stay short in a new terminal: `cd $ARSWS_RUNS`, `ls $ARSWS_QC`.

| Variable | Folder |
|----|----|
| `$ARSWS` | the workspace (`~/ars-agents`) |
| `$ARSWS_FILES` | its file store, `$ARSWS/data/files` |
| `$ARSWS_INBOX` | `$ARSWS_FILES/inbox`: files for the data manager |
| `$ARSWS_STUDIES` | `$ARSWS_FILES/studies`: one folder per study, its inbox inside |
| `$ARSWS_QC` | `$ARSWS_FILES/qc`: the QC reports |
| `$ARSWS_RUNS` | `$ARSWS_FILES/runs`: the simulation runs |
| `$ARSWS_DECKS` | `$ARSWS_FILES/decks`: the built decks |

The others follow `$ARSWS`, so changing that one line moves them all. An ARSWS already pointing elsewhere is left as it is, and `--no-arsws` skips this. `arsnt workspace update` adds the variables to an existing workspace. Before 1.0 they were `$OPWS` and `$OPWS_…`, and the default folder was `~/opm-agents`: arsnt still reads the old names, `arsnt workspace update` writes the new ones, and an existing workspace stays where it is.

Then start the AI tool in the workspace (`cd ~/ars-agents` `&& claude`). `arsnt doctor` checks the agents and ends with `All agents are ready.`

**Or with pipx**, if you'd rather install the parts yourself (from 0.7.0). ARSNT comes from PyPI, with no clone to look after; Java 17 and OPM Flow stay system packages, and ResInsight and the open test decks are separate steps (`arsnt samples fetch`):

    sudo apt install openjdk-17-jre-headless pipx
    sudo add-apt-repository ppa:opm/ppa && sudo apt install libopm-simulators-bin
    pipx install "arsnt[geo,opm]"     # or: uv tool install "arsnt[geo,opm]"
    arsnt doctor                       # says what's missing, and how to install it

Then create your workspace (above). `pipx upgrade arsnt` upgrades it, then `arsnt workspace update` refreshes the workspace.

### Upgrading other installs

Installed with apt (0.7.0 on), upgrade with apt, then refresh the workspace:

    sudo apt update && sudo apt upgrade
    arsnt workspace update

From a clone install of 0.6 to the apt package (0.7.1 on): run `get.sh`. It replaces 0.6's `arsnt` launcher in `~/.local/bin`, which knows only clone installs, and, while your user install is still the clone, ends with the line that switches it:

`arsnt mode set user-dir /opt/arsnt && arsnt mode user`

Then restart Claude Code in the workspace; the old `~/arsnt` folder can be deleted once `arsnt mode` shows `/opt/arsnt`.

A clone install (before 0.7.0, or `INSTALL=clone`):

`~/arsnt/tools/upgrade.sh`

It moves `~/arsnt` to the newest release, installs what it needs, and refreshes the current workspace's agents, skills and rules. Your config, database and data are kept. It ends with:

    from: arsnt <old version> (release v<old version>)
    to:   arsnt <new version> (release v<new version>)
    ...
    Workspace updated: /home/<you>/ars-agents (agents, skills, MCP servers, CLAUDE.md; arsnt.toml and the data kept).
    Restart Claude Code in it so the agents pick up the new skills and tools.
    Read what changed in /home/<you>/arsnt/CHANGELOG.md (some releases need a fresh database), and restart Claude Code in the workspace.

Restart Claude Code in the workspace. If the doctor warns that a server is "not approved", run `arsnt workspace update`, which approves the workspace's servers (one you declined stays declined). Or add its name to `enabledMcpjsonServers` in `~/ars-agents/.claude/settings.local.json`. `arsnt --version` says which release you are on.

**From 0.3.** Before 0.4 the command was `opmagent`, and the install was a clone (`~/repo/arsnt`). In that folder run `CHANNEL=release tools/upgrade.sh` once: it moves the clone to the latest release and your workspace to the new names (`opmagent.toml` becomes `arsnt.toml`). The database is kept. `opmagent` still works for now, with a note.

### Workspaces

**Starting over.** To reset to a fresh workspace, move the old one aside and create it again:

    mv ~/ars-agents ~/ars-agents.old
    arsnt workspace create ~/ars-agents

The old folder keeps its database and data until you delete it with `rm -rf ~/ars-agents.old`. The default workspace link (`~/.config/arsnt/arsnt.toml`) points to the path, so the new workspace is the default again. After an upgrade you don't need this: `~/arsnt/tools/upgrade.sh` refreshes the agents and keeps your data.

**More than one workspace.** Create another with `arsnt workspace create <folder>`; the current one stays current. `arsnt workspace switch <folder>` makes another one current (the default workspace and `$ARSWS` point to it; open a new terminal afterwards), and `arsnt workspace show` says which one is. `arsnt workspace list` lists them all, and `arsnt workspace remove <folder> --delete` deletes one you no longer need (never the current one).

### On Windows

The Windows installer (Getting started) runs `get.sh` inside Ubuntu 24.04 under WSL2, then creates the workspace and adds the ARSNT terminal to the Start menu. Choose an option when prompted. For unattended installation, pass -Client none for command line only or specify claude, codex or antigravity.

- **Your Windows files** are in Ubuntu under `/mnt/c`: `C:\Users\me\Exports` is `/mnt/c/Users/me/Exports`. The agents take either form of a path.

- **The workspace** is in Explorer under `\\wsl.localhost\Ubuntu-24.04\home\<user>\ars-agents`.

- **Results** open in ResInsight for Windows: `arsnt results open` (or asking the results viewer) starts it on the run.

- **Upgrading**: in the ARSNT terminal, `sudo apt update && sudo apt upgrade`, as on Ubuntu.

- **A Windows folder in a study's inbox**: link it, and the data manager reads it with the rest of the inbox: `ln -s /mnt/c/Users/me/Exports/FieldA $ARSWS_STUDIES/FieldA/inbox/exports`.

### AI tools: what setup writes

Choose a workspace type explicitly. Use --client none alone for command line only. AI workspaces include Claude Code configuration and can also include Codex CLI and Antigravity CLI. A routine update retains the workspace type. To enable agents later, run arsnt workspace update --client claude or specify another supported client.

| AI tool | Plan | What setup writes | Each role kept to its own servers |
|----|----|----|----|
| Claude Code | a Claude plan, or an Anthropic API account | `.mcp.json`, `.claude/agents`, `.claude/skills`, `CLAUDE.md` | yes |
| Codex CLI | a ChatGPT plan (`codex login`) | `.codex/config.toml`, `.codex/agents`, `.agents/skills`, `AGENTS.md` | no: every role sees every server |
| Antigravity CLI (`agy`) | a personal Google account | `.agents/mcp_config.json`, `.agents/agents`, `.agents/skills`, `AGENTS.md` | no: every role sees every server |

**One set of rules.** `AGENTS.md` holds the same rules as `CLAUDE.md`, and each tool gets one agent per role, as Claude Code does. Where a tool can't keep a role to its own servers, the role's instructions name them. What matters most doesn't depend on the tool: no agent can approve or reject a model (the reviewer server is never in the workspace, and `arsnt review approve` needs a person at a terminal), numbers come only from ARSNT's tools, and agents read back before changing data.

Codex: setup lets Codex's sandbox use the network in this workspace (`.codex/config.toml`), since the QC notebooks hang without it; commands Codex runs there can then reach the internet. If Codex refuses its default model on your plan, choose another with `/model`.

**Your review session.** Approve and reject from your own session with the reviewer server (`reviewer-mcp.json`, never in the workspace), or with `arsnt review` in a terminal. Setup prints how to add the reviewer server to each tool.

## Setup and health

### arsnt workspace create

Create a workspace in one step with the selected files, the default workspace link, the `$ARSWS` shell variables, then the doctor check. The folder must be new or empty. `tools/create_workspace.sh` does the same with the repo's own environment.

| Parameter | Required | Description |
|----|----|----|
| `<workspace>` | optional | folder to create (default `~/ars-agents`) |
| `--auto-approve` |  | approve models that pass their validator (`[study] auto_approve = true`); default: you approve |
| `--resinsight` |  | the ResInsight launcher, if it isn't on PATH, in `/opt/ResInsight` or `~/.local/opt/ResInsight` |
| `--approve-servers` |  | approve the workspace's MCP servers for Claude Code (`.claude/settings.local.json`); on by default, except servers you declined (`--no-approve-servers`: Claude Code asks) |
| `--no-default` |  | don't make it the default workspace |
| `--no-arsws` |  | don't add `$ARSWS` and its folder variables to the shell's startup file |
| `--client TOOL` |  | Choose none for command line only, or claude, codex or antigravity for agent setup. You can repeat the flag or comma-separate AI clients. Interactive setup requires a selection. Without a terminal, supply --client explicitly. |

**Example**

`arsnt workspace create ~/ars-agents --client codex`

**Output** (the doctor's lines shortened)

    == Workspace: ~/ars-agents
    ok   config ~/ars-agents/arsnt.toml, database ~/ars-agents/data/opm.db
    ok   MCP servers (13) in .mcp.json; agents and skills in .claude/; rules in CLAUDE.md
    ok   MCP servers pre-approved for Claude Code: opm-data-data, opm-data-deck, …, opm-pvt, opm-sim
    ok   default workspace: ~/.config/arsnt/arsnt.toml -> ~/ars-agents/arsnt.toml (arsnt works on it from any folder)
    ok   ARSWS=~/ars-agents and its folders (ARSWS_INBOX, ARSWS_STUDIES, ARSWS_QC, ARSWS_RUNS, ARSWS_DECKS) added to ~/.bashrc:
         open a new terminal (or: source ~/.bashrc), then e.g. cd $ARSWS, ls $ARSWS_RUNS

    == Check (arsnt doctor)
    …
    All agents are ready.

    Workspace ready: ~/ars-agents

**Ask your AI tool:** "How do I create the agents' workspace?" It gives you the command; you run it in a terminal.

### arsnt workspace update

After an upgrade (`~/arsnt/tools/upgrade.sh` runs it for you; after apt upgrade, run it yourself): refresh the workspace's agents, skills, MCP servers and `CLAUDE.md`, and add or refresh the `$ARSWS` shell variables. Keeps `arsnt.toml`, the database and the data; a 0.3 workspace's `opmagent.toml` becomes `arsnt.toml`. With no folder it updates the current workspace: `$ARSWS`, else the default workspace. For a command-line workspace, the update skips agent files and server approval. If you use Claude Code, restart it afterwards.

| Parameter | Required | Description |
|----|----|----|
| `<workspace>` | optional | the workspace (default: the current one) |
| `--approve-servers` |  | approve the workspace's MCP servers for Claude Code, those a new release adds included; on by default, except servers you declined (`--no-approve-servers`: Claude Code asks) |
| `--no-arsws` |  | don't add or refresh the `$ARSWS` shell variables |
| `--client TOOL` |  | Use none alone to skip agent setup or specify claude, codex or antigravity. Omitting --client keeps the workspace type. Existing client files are retained. |

**Example**

`arsnt workspace update`

**Output**

    == Update workspace: ~/ars-agents
    ok   config ~/ars-agents/arsnt.toml, database ~/ars-agents/data/opm.db
    ok   MCP servers (13) in .mcp.json; agents and skills in .claude/; rules in CLAUDE.md
    ok   ARSWS=~/ars-agents and its folders (ARSWS_INBOX, ARSWS_STUDIES, ARSWS_QC, ARSWS_RUNS, ARSWS_DECKS) in ~/.bashrc

    == Check (arsnt doctor)
    …

    Workspace updated: ~/ars-agents (agents, skills, MCP servers, CLAUDE.md; arsnt.toml and the data kept).
    Restart Claude Code in it so the agents pick up the new skills and tools.

**Ask your AI tool:** "How do I refresh the workspace after an upgrade?"

### arsnt workspace switch

Make another workspace the current one, when you keep more than one: the default workspace link and `$ARSWS` (with its folder variables) point to it. Open a new terminal, or `source ~/.bashrc`, so this terminal's `$ARSWS` follows.

| Parameter     | Required | Description                   |
|---------------|----------|-------------------------------|
| `<workspace>` | yes      | the workspace to make current |

**Example**

`arsnt workspace switch ~/ars-agents-fieldb`

**Output**

    ok   default workspace: ~/.config/arsnt/arsnt.toml -> ~/ars-agents-fieldb/arsnt.toml (was ~/ars-agents)
    ok   ARSWS=~/ars-agents-fieldb (was ~/ars-agents) and its folders in ~/.bashrc: open a new terminal (or: source ~/.bashrc)

An ARSWS you set by hand in the startup file is left as it is; the command says so.

**Ask your AI tool:** "Which workspace am I on?" It can tell you; switching is yours to run.

### arsnt workspace show

Which workspace is current, and where `$ARSWS` in this terminal, the startup file and the default link point. If they differ (a terminal opened before a switch), it says so.

No parameters besides `--config`.

**Example**

`arsnt workspace show`

**Output**

    Current workspace: ~/ars-agents-fieldb  (from $ARSWS)
      $ARSWS here      ~/ars-agents-fieldb
      ~/.bashrc  ~/ars-agents-fieldb
      default link    ~/ars-agents-fieldb  (~/.config/arsnt/arsnt.toml)

### arsnt workspace list

Every workspace this machine knows: the ones created, updated or switched to here, and any the default link or `$ARSWS` points to. The current one is starred; a workspace whose folder is gone is flagged, with the command that forgets it. Known workspaces are kept in `~/.config/arsnt/workspaces.json`.

No parameters besides `--config`.

**Example**

`arsnt workspace list`

**Output**

    3 workspace(s); * is the current one
      * ~/ars-agents  2 studies
        ~/ars-agents-fieldb  1 studies
        ~/ars-agents-old  missing (folder gone: arsnt workspace remove ~/ars-agents-old forgets it)

**Ask your AI tool:** "Which workspaces do I have?"

### arsnt workspace remove

Forget a workspace. With `--delete`, also delete its folder: its database, data, runs and QC reports. You type the folder's name to confirm, at a terminal, and it can't be undone, so back it up first if you may need it (`arsnt backup --files`, run in that workspace). The current workspace is never removed: switch to another first. A folder without `arsnt.toml` is never deleted.

| Parameter | Required | Description |
|----|----|----|
| `<workspace>` | yes | the workspace to forget |
| `--delete` |  | also delete its folder (you type its name to confirm) |

**Example**

`arsnt workspace remove ~/ars-agents-fieldb --delete`

**Output**

    Delete ~/ars-agents-fieldb: its database, data, runs and QC reports. This can't be undone. Type 'ars-agents-fieldb' to confirm: ars-agents-fieldb
    ok   deleted ~/ars-agents-fieldb (its database, data and runs)
    ok   forgot ~/ars-agents-fieldb

**Ask your AI tool:** "How do I delete an old workspace?" It gives you the command; deleting is yours to run.

### arsnt setup

Create a local agents workspace for Claude Code (MCP servers, agents, skills), and for the other AI tools named with `--client` (see AI tools). Usually run for you by `arsnt workspace create`. Safe to run again: it merges into an existing `.mcp.json` unless `--force`, and refreshes the AI tools already set up there.

| Parameter | Required | Description |
|----|----|----|
| `<workspace>` | optional | folder to create (default `~/ars-agents`) |
| `--force` |  | overwrite .mcp.json instead of merging |
| `--client TOOL` |  | also set up this AI tool: codex or antigravity (repeat or comma-separate; see AI tools). Claude Code is always set up |

**Example**

`arsnt setup ~/ars-agents`

**Output**

    Workspace ready: ~/ars-agents
      config      ~/ars-agents/arsnt.toml
      database    ~/ars-agents/data/opm.db
      inbox       ~/ars-agents/data/files/inbox
      MCP servers opm-data-data, opm-data-deck, opm-data-fluid, opm-data-geo, opm-data-hm, opm-data-import, opm-data-res, opm-data-run, opm-data-view, opm-data-well, opm-hm, opm-pvt, opm-sim  (.mcp.json)
      agents      .claude/agents/  skills .claude/skills/  rules CLAUDE.md

    Reviewer (YOUR client only): add the server in ~/ars-agents/reviewer-mcp.json
      Claude desktop: merge it into claude_desktop_config.json; Claude Code: `claude mcp add-json opm-reviewer '<json>'`
      in a session you use yourself, never in the agents workspace.

    Next: cd ~/ars-agents && arsnt --config ~/ars-agents/arsnt.toml doctor

### arsnt init-db

Create the SQLite database and file store. For a new or moved-aside database; `setup` already does it.

No parameters besides `--config`.

**Example**

`arsnt init-db`

### arsnt doctor

Check prerequisites and the condition of each agent in the workspace. Starting with the 1.2.0 installer changes, arsnt doctor also reports the optional Studio executable and version. An absent Studio produces an informational message. A failed version check produces a warning. Check the Core workspace contract separately.

| Parameter | Required | Description |
|----|----|----|
| `--workspace` |  | the agents workspace (default: the folder of the config, if setup made it) |
| `--deep` |  | also start each MCP server over stdio and list its tools |
| `-v, --verbose` |  | every check, and each agent's tasks, requests, reviews, runs |
| `--json` |  | the agents report as JSON |
| `--client TOOL` |  | also check this AI tool's files (codex, antigravity), even if it isn't set up; those set up are always checked: their servers, roles, AGENTS.md and skills |

**Example**

`arsnt doctor          # add -v for every check, --deep to start each MCP server`

**Output**

    [ok]   config: database=~/ars-agents/data/opm.db  (~/ars-agents/arsnt.toml, from this folder)
    [ok]   java: openjdk version "21.0.13"
    [ok]   neqsim: importable
    [ok]   opm parser (opm.io): importable
    [ok]   OPM simulator: opm.simulators Python bindings (flow binary not on PATH; optional)
    [warn] ResInsight: not found (optional, to view runs): install it in /opt/ResInsight, or set [viewer] resinsight_bin
    [ok]   database: exists

    Agents in ~/ars-agents
    [ok]   fluid-modeler    last write 11-23 16:36 nothing waiting
    [ok]   geo-modeler      last write 11-23 16:36 nothing waiting
    …
    [ok]   history-matcher  no writes yet          nothing waiting
    [ok]   workspace reviewer: not in the agents' workspace
    All agents are ready.

**Ask your AI tool:** "How are the agents?"

### arsnt backup

Back up the database (a consistent copy) and the config, into one archive.

| Parameter | Required | Description |
|----|----|----|
| `--out` |  | the folder for the archive (default: ~/.local/share/arsnt/backups) |
| `--files` |  | also the file store (without the views: remade when opened) |

**Example**

`arsnt backup           # add --files for the file store too`

**Output**

    Backup: ~/.local/share/arsnt/backups/ars-agents-20261123-202655.tar.gz (50.1 KB)
      database ~/ars-agents/data/opm.db; 1 studies, 1 decks, 33 files, 4 approvals, 2 fluid_model_versions, 1 geo_model_versions, 1 res_model_versions, 1 well_model_versions
      the file store (~/ars-agents/data/files) is not in it: add --files

**Ask your AI tool:** "Back up the workspace."

### arsnt clean

List (and with --yes remove) failed runs' files, older unapproved imports, views.

| Parameter | Required | Description |
|----|----|----|
| `--runs` |  | only the output folders of failed runs |
| `--imports` |  | only older imports none of whose models are approved |
| `--views` |  | only initialisation and static views (remade when opened) |
| `--yes` |  | remove them (without it: only list them) |

**Example**

`arsnt clean            # list; add --yes to remove`

**Output**

    File store ~/ars-agents/data/files: qc 49.5 MB, studies 102.5 KB, models 67.2 KB, decks 6.7 KB, debug 0 B, imports 0 B, inbox 0 B, runs 0 B
    Nothing to clean (runs, imports, views).

**Ask your AI tool:** "What can be cleaned up?"

### arsnt samples

The sample data sets: open data from its original public sources, downloaded and checked against a sha256, to learn and test on (Learn with sample data). ARSNT never redistributes the files. They go to `~/.local/share/arsnt/samples`, or to `$ARSNT_SAMPLES` when it is set.

| Command | Description |
|----|----|
| `arsnt samples list [-v]` | each data set and whether it is here; `-v` adds its source, licence, credit, what it holds and what ARSNT uses it for |
| `arsnt samples studies [<sample>] [--json]` | the sample studies to choose from (spe1, spe9, norne, spe10): what each teaches, its download, what it needs, its machine time and whether its data is here, SPE1 marked as recommended; with a sample, everything about it before you start it (source, licence, credit, disk, the command that fetches it) |
| `arsnt samples fetch <names> \| --for <sample> [--from <folder>] [--derive]` | download data sets (`all` for every one), or copy them `--from` a local copy (for `volve`, also its zip); `--derive` then rebuilds the derived files; --for \<sample\>: only the opm-tests files that sample study reads (SPE1 about 400 KB, Norne 60 MB, instead of about 580 MB); --databricks \<profile\>: volve and volve-raw from Equinor's share on Databricks, with that Databricks CLI profile's login (after Get instant access to the Volve Data Village listing) |
| `arsnt samples derive <names>` | rebuild the files ARSNT makes from the data sets (Norne's monthly history) and check them against the release's reference; the code is in `arsnt/samples/derived.py` |
| `arsnt samples verify [<names>]` | check every file against its sha256 |
| `arsnt samples where [<name>] [--env]` | where the samples (or one data set) are; `--env` prints shell exports for `testing/` |
| `arsnt samples cases [build\|check --to <folder>] [<cases>]` | the test cases' input: list each case and the data it needs, or build one folder per case (its inbox to copy into a study's, a README with the commands and the numbers to expect, a MANIFEST.csv with each file's provenance, source, licence and sha256); check compares built folders with the checksums ARSNT keeps, and build --check builds then checks |

Each also takes `--root <folder>`, another samples folder.

**Example**

    arsnt samples list -v
    arsnt samples studies                 # the sample studies: SPE1 recommended to start
    arsnt samples fetch --for spe1        # only SPE1's files, about 400 KB
    arsnt study init FIRST --sample       # SPE1, its inbox filled
    arsnt samples fetch all --derive        # about 580 MB
    arsnt samples verify
    arsnt samples fetch volve volve-raw --databricks <profile>   # Equinor's share, after Get instant access
    arsnt study init NORNE --sample norne   # the guided study, from a deck (Studies)

**What you should see.** `fetch` prints one line per data set (`downloaded`, `copied` or `present`); `derive` prints the files it wrote; `list` then shows every data set as `complete`, except `volve`. Volve comes with your own Databricks login (--databricks \<profile\>) or from a copy you have; `arsnt samples list -v` says how.

**The Norne study from a terminal.** `arsnt study init NORNE --sample norne` starts it with its inbox filled and prints each next command: `arsnt data from-deck NORNE NORNE_ATW2013.DATA --check`, then the same with `--complete`; `arsnt study build fluid NORNE --complete`, then geo, res and well; review and approve each model (`arsnt review list`); `arsnt study build deck NORNE --complete`, `arsnt review accept-init <deck id>`; `arsnt study run NORNE`; `arsnt hm misfit <run id> --study NORNE`.

**Ask your AI tool:** "What sample data is there?", "Get the sample data for the Norne study", "Start the Norne sample study".

#### arsnt verify

Run the test cases on the sample data, with a report (Check it yourself).

| Parameter | Description |
|----|----|
| `<cases>` | `all` (TC-02, TC-06, and Norne and SPE3 against Eclipse), volve (the cases on Volve's data, which all leaves out), or cases by name: `TC-02`, `tc2`, `2`, `NORNE-ECL`, SPE3-ECL, SPE10, `TC-09`, `NORNE-HM`; `list` shows them; or `agents`: what the agents do, with each AI tool installed here (`arsnt verify agents list` shows the tools and scenarios) |
| `--out <folder>` | where the report and the workspaces go (default `./arsnt-verify-<date-time>`) |
| `--keep` | keep every case's workspace, not only the failed ones |
| `--client`, `--runs`, `--scenario`, `--model`, `--merge`, `--timeout` | agents only. For the three clients in the 1.2.0 report, repeat --client with `claude`, `codex` and `antigravity`. Also available are runs per scenario (default 3), scenario selection, a client model (`codex=gpt-6.2-sol`), an earlier report to keep the other tools of, and a run's time limit |

It exits 0 on PASS, 1 on FAIL and 3 on INCOMPLETE (a case not run: its samples are missing).

**Example**

    arsnt verify list
    arsnt verify TC-02 SPE3-ECL --out ~/verify

## Workflow

The commands of a study, in the order its work runs: the study itself, its data, the four models, your review, the deck, runs and results, and history matching.

### Studies

#### arsnt study init

Start a study: folder, study.json, task chain (yours, at a terminal: an agent gives you the command but never runs it).

| Parameter | Required | Description |
|----|----|----|
| `<name>` | yes | study name (letters, digits, \_ -) |
| `--requirement` | yes | what the simulation should answer |
| `--sample` |  | a guided study on sample data, its inbox filled: `norne` (from its deck, with history), spe1 (recommended, and --sample alone), spe9 or spe10 (it sets its own Flow option); arsnt samples studies says what each teaches, downloads and takes; a sample whose data isn't here gives the command that fetches it: `arsnt samples fetch` --for \<sample\>. The requirement, period and report frequency come from the sample, unless you give them |
| `--years` |  | simulation length in years |
| `--end-date` |  | or an end date (YYYY-MM-DD) |
| `--start-date` |  | simulation start (YYYY-MM-DD; default: the first of the current month) |
| `--report` |  | report frequency: `monthly` (default), `quarterly`, `yearly` |
| `--unit-system` |  | `METRIC` (default) or `FIELD`: the units of the study's data where a file doesn't say its own (FIELD: ft, stb, Mscf, psia), converted to METRIC on loading; the study's models are METRIC |
| `--summary` |  | summary vectors, comma separated (default set if omitted) |

**Example**

    arsnt study init FieldA_WF --requirement "Waterflood with 2 injectors, 20 years" \
        --years 20 --start-date 2026-01-01 --report quarterly

**Output**

    Study FieldA_WF created: ~/ars-agents/data/files/studies/FieldA_WF
    Put its raw data in ~/ars-agents/data/files/studies/FieldA_WF/inbox; the data manager is next.

**Ask your AI tool:** "Start a study FieldA_WF: waterflood with 2 injectors, 20 years from January 2026, quarterly reports."

#### arsnt study fill

A study started from a sample (`arsnt study init --sample`): put back the files its inbox lacks, from your data library (`arsnt samples`). Files already in the inbox are left as they are. Any other study is refused: a study of your own field takes only the data you give it. Then load the data again.

| Parameter | Required | Description |
|-----------|----------|-------------|
| `<name>`  | yes      | study name  |

**Example**

`arsnt study fill MyFirstStudy`

**Ask your AI tool:** "Restore the missing sample files for MyFirstStudy."

#### arsnt study list

All studies.

No parameters besides `--config`.

**Example**

`arsnt study list`

**Output**

`  SPE1_RB                  active    0/10 tasks done  (illustrative listing)`

**Ask your AI tool:** "Which studies are there?"

#### arsnt study status

Tasks, open requests and what is next.

| Parameter | Required | Description              |
|-----------|----------|--------------------------|
| `<name>`  | yes      | study name               |
| `--json`  |          | print the result as JSON |

**Example**

`arsnt study status FieldA_WF`

**Output**

    Study FieldA_WF: 5 of 10 tasks done; ready: deck (deck-builder).
      data   data-manager    done        {"loaded": {"pvt": 1, "tops": 12, "logs": 4, "geo_spec": 1, "contacts": 1, "wells": 2, "surveys": 4, "perforations": 2, "controls": 2, "files": 9}}
      fluid  fluid-modeler   done        {"version_id": 1, "model": "FieldA_WF_Oil", "version": 1}
      geo    geo-modeler     done        {"version_id": 1, "model": "FieldA_WF_Geo", "version": 1}
      res    res-modeler     done        {"version_id": 1, "model": "FieldA_WF_Res", "version": 1}
      well   well-modeler    done        {"version_id": 1, "model": "FieldA_WF_Wells", "version": 1}
      deck   deck-builder    ready
      run    run-agent       waiting
      view   results-viewer  waiting
      match  history-matcher waiting
      forecast run-agent       waiting

**Ask your AI tool:** "Where is FieldA_WF?"

arsnt study readiness FieldA_WF

Check each component and the reservoir case for blockers, reasons and next actions. Add --json for structured output. Readiness alone does not establish engineering acceptance.

arsnt study adopt FieldA_WF fluid 2

Use the approved version ID for fluid, geo, res or well. Approval can adopt the first version automatically. Approving a replacement leaves the current baseline in place until you adopt it. Rebuild the deck and rerun the case after replacement. Earlier decks and runs remain available.

To guard against changes since your review, supply all three options together with the values you saw before deciding. Use --expected-study-id ID, --expected-adopted-version ID and --expected-task-status STATUS. If any value has changed, check the study again before retrying.

#### arsnt study events

The study's history.

| Parameter | Required | Description                  |
|-----------|----------|------------------------------|
| `<name>`  | yes      | study name                   |
| `--limit` |          | how many events (default 50) |

**Example**

`arsnt study events FieldA_WF --limit 20`

**Output**

      2026-11-23 20:25:53  -      created    root     {"requirement": "Waterflood with 2 injectors, 20 years", "start_date": "2026-01-01", "report": "quarterly", "unit_system": "METRIC", "models": {"fluid
      2026-11-23 20:25:56  data   loaded     data     {"pvt": 1, "tops": 12, "logs": 4, "geo_spec": 1, "contacts": 1, "wells": 2, "surveys": 4, "perforations": 2, "controls": 2, "files": 9}
      2026-11-23 20:25:57  data   completed  root     {"loaded": {"pvt": 1, "tops": 12, "logs": 4, "geo_spec": 1, "contacts": 1, "wells": 2, "surveys": 4, "perforations": 2, "controls": 2, "files": 9}}
      2026-11-23 20:25:57  fluid  ready      root
      2026-11-23 20:25:57  geo    ready      root
      2026-11-23 20:25:57  well   ready      root
      2026-11-23 20:26:19  fluid  completed  root     {"version_id": 1, "model": "FieldA_WF_Oil", "version": 1}
      2026-11-23 20:26:19  geo    completed  root     {"version_id": 1, "model": "FieldA_WF_Geo", "version": 1}
    …

**Ask your AI tool:** "What has happened in FieldA_WF?"

#### arsnt study period

The study's start and end dates; with `--start` or `--end`, change them. The deck starts at the start, from equilibrium; the well model takes the history, controls and perforations up to the end. Load the data again afterwards, so its checks use the new period.

| Parameter | Required | Description |
|----|----|----|
| `<name>` | yes | study name |
| `--start` |  | the new start date (YYYY-MM-DD) |
| `--end` |  | the new end date (YYYY-MM-DD); replaces the study's years |

**Example**

`arsnt study period VOLVE --start 2008-02-01 --end 2011-01-01`

#### arsnt study wells

The wells the study takes; with no option, prints them. Its well tables (wells, surveys, perforations, controls, history) keep only those wells' rows, so an export holding other platforms' wells loads as exported; the load says, file by file, how many rows of which wells it left out. Tops and logs of other wells are kept: they still shape the surfaces. Load the data again afterwards; built models keep their wells until rebuilt. Ask your AI tool to do it and the data manager uses `set_study_wells`.

| Parameter | Required | Description |
|----|----|----|
| `<name>` | yes | study name |
| `--only` |  | the wells to keep: names or patterns (`15/9-F-*`), comma-separated or the option given again |
| `--leave-out` |  | wells to leave out, the same way; applied after `--only` |
| `--all` |  | every well in the data again |

**Example**

`arsnt study wells VOLVE --only "15/9-F-*"`

#### arsnt study flow-options

The OPM Flow options every run of the study's decks gets: the initialisation view, the runs, history matching, and the source deck's run in `arsnt study compare`. With no option, prints them. An option given again with another value replaces it; `--output-dir` and `--threads-per-process` are refused, because ARSNT sets them for each run. Each change is recorded in the study's events. Use it when Flow refuses a deck on a check you have reason to lift: SPE10 Model 2's published saturation end-points fail Flow's consistency check by a rounding.

| Parameter | Required | Description |
|----|----|----|
| `<name>` | yes | study name |
| `--NAME=VALUE` |  | one or more Flow options, each as `--name=value` (`flow --help` lists them) |
| `--clear` |  | removes all of the study's Flow options |

**Example**

`arsnt study flow-options SPE10 --check-satfunc-consistency=false`

#### arsnt study flow-options

OPM Flow options of the study's own, given to every Flow run of its decks: the initialisation, the runs, history matching and the source deck's run. Each is `--name=value`, as `flow --help` lists them; the same name again replaces its value, and `--clear` removes them all. With no option, it says which the study has. ARSNT sets `--output-dir` and `--threads-per-process` itself. Use it for a deck Flow won't start as published: SPE10 Model 2's saturation end-points fail Flow's consistency check by a rounding, so its study turns the check off. Each change is recorded in the study's events.

`arsnt study flow-options SPE10 --check-satfunc-consistency=false`

#### arsnt study task

Start or complete a study task from a terminal. Agents use their own `start_task` / `complete_task` tools; this is the terminal equivalent. Completing checks the result (an approved model, a validated deck, a finished run) and prints the updated study as JSON.

| Parameter | Required | Description |
|----|----|----|
| `<name>` | yes | study name |
| `<task>` | yes | the task (`data`, `fluid`, `geo`, `res`, `well`, `deck`, `run`, `view`, `match`, `forecast`) |
| `<action>` | yes | `start` or `complete`, or `reopen`: a done task ready again, to rebuild its model; the tasks built on it wait for it again (reopening geo reopens well too) |
| `--result` |  | the task result as JSON, e.g. '{"version_id": 12}' |

**Example**

`arsnt study task FieldA_WF geo complete --result '{"version_id": 1}'`

#### arsnt study build

Build a model or the deck from the study's data in the database, with the study's model names. Res needs the geo task done first; the deck needs all four. Status is `qc_ready` (waiting for you) unless auto-approve is on.

| Parameter | Required | Description |
|----|----|----|
| `<what>` | yes | what to build (`fluid`, `geo`, `res`, `well`, `deck`) |
| `<name>` | yes | study name |
| `--complete` |  | start the task first and complete it with the result (a model only once it is approved) |
| `--from-proposal` |  | geo or res: build an accepted review proposal instead (the base version's data and spec, with its changes) |
| `--eos`, `--volume-shift` / `--no-volume-shift`, `--pseudo-components` |  | fluid: the EOS options, as for `arsnt fluid build` |
| `--allow-default-stages`, `--accept-tolerance-miss` |  | fluid, only once you've said so: the default 2-stage separator when the lab report has none, and writing the model although Bo, Rs or viscosity miss tolerance (after `needs_decision`). Both are recorded in the model's assumptions. |

**Example**

`arsnt study build res FieldA_WF`

**Output** (auto-approve on)

    {
      "ok": true,
      "status": "approved",
      "version_id": 1,
      …
      "spoken_summary": "Res model FieldA_WF_Res version 1 passed its validator and was approved automatically (approval is disabled): 1 saturation region(s), 1 equilibration region(s), datum 2000 m at 200 bar on geo FieldA_WF_Geo v1."
    }

**Ask your AI tool:** "Build the res model for FieldA_WF."

#### arsnt study view

Each model's QC report (plots of what it holds), before any simulation. Prints one line per model with its QC report path ("not built yet" until it is); `--open` opens them in the browser.

| Parameter | Required | Description |
|----|----|----|
| `<name>` | yes | study name |
| `<kinds>` | optional | which models (default all four) (`fluid`, `geo`, `res`, `well`) |
| `--open` |  | open the reports in the browser |

**Example**

`arsnt study view SPE1_RB fluid geo --open`

**Ask your AI tool: "Show me the models of SPE1_RB."**

#### arsnt study compare

Study from a deck: is the study's deck the source deck again (decks, then runs)? Prints the same report as `deck compare`, for the study's source deck and the deck it generated. Only for a study started from a deck (`data from-deck`); otherwise it says "this study's data didn't come from a deck".

| Parameter | Required | Description |
|----|----|----|
| `<name>` | yes | study name |
| `--deck-only` |  | compare the two decks only (no simulation; needs the deck task, not the run) |

**Example**

`arsnt study compare SPE9_RB --deck-only`

**Ask your AI tool:** "Is SPE9_RB the same deck as SPE9?"

#### arsnt study run

Run the study's deck in Flow, store the results, complete the run task.

| Parameter   | Required | Description                                |
|-------------|----------|--------------------------------------------|
| `<name>`    | yes      | study name                                 |
| `--timeout` |          | seconds to wait for the run (default 3600) |

**Example**

`arsnt study run FieldA_WF`

**Output:** *Needs the OPM Flow binary; not captured. Shows the same live progress as* `arsnt run`*, then stores the results and completes the run task.*

**Ask your AI tool:** "Run study FieldA_WF."

#### arsnt study report

The study report: one HTML and Word document from the database, every number traced to its record (Study report in Working in a study). The summary and discussion are left for you to write; in Claude, the results viewer can draft them.

| Parameter | Meaning                             |
|-----------|-------------------------------------|
| `<name>`  | The study                           |
| `--open`  | Open the HTML report in the browser |

**Example**

`arsnt study report NORNE --open`

**Output** (the Norne sample study after its run, history match and forecast scenarios, on 2026-12-08; the path shortened)

`Study report of NORNE: ~/arsnt-ws/data/files/studies/NORNE/report/report_20261208_143031.html (and the Word file report_20261208_143031.docx beside it), 26 numbers from the database, each traced in report_20261208_143031_trace.json. The summary and discussion are left for the engineer to write.`

**Ask your AI tool:** "Write the study report for NORNE."

### Data

#### arsnt data check

Report what the inbox holds and what is missing (writes nothing).

| Parameter | Required | Description              |
|-----------|----------|--------------------------|
| `<name>`  | yes      | study name               |
| `--json`  |          | print the result as JSON |

**Example**

`arsnt data check FieldA_WF`

**Output**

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

**Ask your AI tool:** "What is in the FieldA_WF inbox, and what is missing?"

#### arsnt data load

Convert the study inbox into the study data tables for the modelers. Same report as `check`, and the data is written.

| Parameter | Required | Description |
|----|----|----|
| `<name>` | yes | study name |
| `--json` |  | print the result as JSON |
| `--complete` |  | once all four modelers are ready, start the study's data task and complete it (already done: says how to rebuild the models on the new data) |

**Example**

`arsnt data load FieldA_WF`

**Output**

    All four modelers have what they need.
      pvt                 1 rows
      tops               12 rows  wells: A, B, C, D
      logs                4 files  wells: A, B, C, D  curves: PERM, PHIE, VSH
      …
      not recognised (left in the inbox): mystery.bin

**Ask your AI tool:** "Load the FieldA_WF data."

#### arsnt data show

What is loaded; with a dataset, its rows (logs: per-curve statistics; files: catalog).

| Parameter | Required | Description |
|----|----|----|
| `<name>` | yes | study name |
| `<dataset>` | optional | without it, the summary. One of: wells, tops, surveys, perforations, controls, history, logs, files, deck, sources, issues, log_curves, pvt_samples, scal (the SCAL workbook's rock types), contacts (datum, OWC and GOC, with their source) |
| `--well` |  | only this well |
| `--limit` |  | rows to print (default 200) |
| `--json` |  | print the result as JSON |

**Example**

`arsnt data show FieldA_WF files`

**Output**

      documents  document   ok      notes.txt
      logs       las        ok      A.las  (A)
      logs       las        ok      B.las  (B)
      logs       las        ok      C.las  (C)
      logs       las        ok      D.las  (D)
      pvt        lab_report ok      PVT lab report WELL-A.xlsx
      specs      json       ok      grid.json
      tables     table      ok      picks.csv
      tables     table      ok      well data.xlsx

Other datasets print their rows as JSON, for example `logs` gives per-curve samples, depth range and min/mean/max per well.

**Ask your AI tool:** "Which files are loaded for FieldA_WF?"

#### arsnt data verify

Check the filed originals are still the files that were loaded.

It also checks the study's decks: each deck's file against what was written when the deck was built. Each deck has its own folder (`decks/<name>/<deck id>/`), so building a deck again never changes an earlier one. A changed or missing deck file is reported, like a changed data file, and verify exits with code 2. Before 1.0.0, a rebuilt deck wrote over the previous deck's file; verify notes those earlier decks without failing. To get such a deck's file back, build the deck again.

| Parameter | Required | Description              |
|-----------|----------|--------------------------|
| `<name>`  | yes      | study name               |
| `--json`  |          | print the result as JSON |

**Example**

`arsnt data verify FieldA_WF`

**Output**

`All 9 files are as loaded.`

**Ask your AI tool:** "Are the FieldA_WF files still the ones we loaded?"

#### arsnt data from-deck

Reverse: read an existing deck into the study's data, so the study rebuilds it.

| Parameter | Required | Description |
|----|----|----|
| `<name>` | yes | study name |
| `<deck>` | yes | the .DATA file (absolute, or relative to the study inbox) |
| `--check`, `--complete` |  | `--check`: report only, write nothing. `--complete`: when every modeler is ready, also mark the study's data task done, so the modelers can start (as `data load --complete`) |
| `--json` |  | print the result as JSON |

**Example**

`arsnt data from-deck SPE1_RB decks/SPE1CASE1.DATA`

**Output**

`Read SPE1CASE1.DATA: grid 10 by 10 by 3 (300 active), 2 wells, 64 table rows; schedule model.`

**Ask your AI tool: "Make a study SPE1_RB that rebuilds decks/SPE1CASE1.DATA."**

#### arsnt data from-study

Take the input another study read from a deck (no new read of the deck). Copies the tables and files (checksums checked) and prints the same report as `from-deck`.

| Parameter  | Required | Description                   |
|------------|----------|-------------------------------|
| `<name>`   | yes      | study name                    |
| `<source>` | yes      | the study whose input to take |
| `--check`  |          | report only, write nothing    |
| `--json`   |          | print the result as JSON      |

**Example**

`arsnt data from-study SPE9_B SPE9_RB`

**Ask your AI tool:** "Rebuild SPE9_B from SPE9_RB's input."

### Fluid

#### arsnt fluid template

Write the Excel lab report template.

| Parameter | Required | Description |
|----|----|----|
| `<out>` | yes | the .xlsx file to write |
| `--example` |  | fill in the built-in demo oil |
| `--unit-system` |  | METRIC (default: °C, bar, sm3/sm3, kg/m3) or FIELD (°F, psia, scf/stb, rb/stb, lb/ft3); a FIELD workbook is converted to METRIC when it's read |

**Example**

`arsnt fluid template lab.xlsx --example`

**Output**

`template written: lab.xlsx`

**Ask your AI tool:** "Give me the lab report template."

#### arsnt fluid build

Build a fluid model from an Excel lab report and submit it for review. With `--check` it only lists gaps. Exit 0: the model waits for review (`qc_ready`). If Bo, Rs or viscosity miss tolerance nothing is written and the result says `needs_decision`.

| Parameter | Required | Description |
|----|----|----|
| `--input` | yes | the Excel lab report (from `fluid template`) |
| `--name` |  | model name, e.g. FieldA_Oil |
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

    arsnt fluid build --input lab.xlsx --check
    arsnt fluid build --input lab.xlsx --name FieldB_Oil

**Output** (of the second command)

    {
      "ok": true,
      "status": "qc_ready",
      "version_id": 2,
      "version": 1,
      "qc_report": "~/ars-agents/data/files/qc/fluid_FieldB_Oil_v1/fluid_qc.html",
      "qc_notebook": "~/ars-agents/data/files/qc/fluid_FieldB_Oil_v1/fluid_qc.ipynb",
      "qc_findings": {
        "pass": 14,
        "warn": 0,
        "fail": 0,
        "n/a": 5
      },
      "qc_overall": "pass",
    …

**Ask your AI tool:** "Build a fluid model FieldB_Oil from lab.xlsx."

#### arsnt fluid review

Open a fluid version in the review workbench: its QC report, your comments on its findings, and (from a terminal) approve or reject. The same as `arsnt review open fluid <version_id>`; see that entry for the output.

| Parameter | Required | Description |
|----|----|----|
| `<version_id>` | yes | the fluid version id |
| `--port` |  | port on 127.0.0.1 (default: any free one) |
| `--no-open` |  | print the link only (e.g. for the Claude desktop browser pane) |

**Example**

`arsnt fluid review 1`

**Ask your AI tool:** "How do I review fluid version 1?" It gives you the command; it never starts the workbench itself.

#### arsnt fluid qc

Re-run the standard QC notebook for a draft version (after `return_to_draft`); prints the new report's file id. Then resubmit.

| Parameter      | Required | Description          |
|----------------|----------|----------------------|
| `<version_id>` | yes      | the draft version id |

**Example**

`arsnt fluid qc 12`

#### arsnt fluid investigate

Start an investigation notebook for a fluid version. Writes a starter notebook under the version's `investigations/` folder and prints its path.

| Parameter | Required | Description |
|----|----|----|
| `<version_id>` | yes | the version to investigate |
| `--purpose` | yes | what to look into, e.g. "C7+ MW sensitivity on the CVD match" |
| `--open` |  | open it in VS Code (\[debug\] vscode_bin) |

**Example**

`arsnt fluid investigate 12 --purpose "C7+ MW sensitivity on the DL match" --open`

**Ask your AI tool:** "Open an investigation on fluid version 12: C7+ MW sensitivity on the DL match."

#### arsnt fluid run-notebook

Execute an investigation notebook headlessly and export it to HTML next to it.

| Parameter | Required | Description                         |
|-----------|----------|-------------------------------------|
| `<path>`  | yes      | the investigation notebook (.ipynb) |

**Example**

`arsnt fluid run-notebook data/files/qc/fluid_<model>_v<N>/investigations/01_<purpose>.ipynb`

### Geo

#### arsnt geo build

Build a corner-point geo model from tops, logs and a spec. In a study use `study build geo` instead.

| Parameter | Required | Description |
|----|----|----|
| `--tops` | yes, unless --from-proposal | tops table (well_name, surface, x, y, tvd) |
| `--logs` |  | LAS or CSV log files |
| `--surveys` |  | deviation surveys (to convert LAS MD to TVD) |
| `--spec` | yes, unless --from-proposal | geo spec JSON (surfaces, layers, areal, contacts, petro, scal) |
| `--name` | yes, unless --from-proposal | model name, e.g. FieldA_Geo |
| `--description` |  | free text stored with the version |
| `--from-proposal` |  | build an accepted review proposal: the base version's tops, logs and spec with its changes; takes no other option but --surveys |

**Example**

    arsnt geo build --tops tops.csv --logs *.las --spec geo.json --name FieldX_Geo
    arsnt geo build --from-proposal 1

**Output** (from `study build geo FieldA_WF` with auto-approve on, otherwise `qc_ready`; no Flow binary, so no static view)

    {
      "ok": true,
      "status": "approved",
      "version_id": 1,
      "qc_report": "~/ars-agents/data/files/qc/geo_FieldA_WF_Geo_v1/geo_qc.html",
      "qc_findings": {"pass": 17, "warn": 0, "fail": 0, "n/a": 0},
      "static_view_error": "the static view needs the OPM Flow binary ([paths] flow_bin = flow is not on PATH)",
      "grid": "10 x 10 x 5",
      …
    }

**Ask your AI tool:** "Build the geo model from tops.csv, the LAS files and geo.json."

#### arsnt geo import

Import a grid made in other software as a geo model version: GRDECL, EGRID with its INIT, or RESQML 2.0.1 (see Importing a grid made in other software). In a study use `study build geo <study> --import` instead.

| Parameter | Description |
|----|----|
| `files` | The grid's files: the GRDECL geometry and property files, an `.egrid` and its `.init`, or an `.epc` (its `.h5` beside it) |
| `--name` | The geo model's name (required) |
| `--units` | `METRES` or `FEET`, for a file that doesn't say its units |
| `--as` | `METRIC` or `FIELD`: the unit system to convert to (default METRIC) |
| `--grid` | A RESQML package's grid, by title, when it holds more than one |
| `--kv-kh` | PERMZ = kv/kh × PERMX when the files have no PERMZ (default 0.1) |
| `--minpv`, `--pinch` | MINPV and the PINCH threshold for the deck |
| `--surveys` | Well surveys (CSV: well_name, md, x, y, tvd) to place in the grid for the QC |
| `--description` | A note on the version |

**Example**

`arsnt geo import IRAP_1005.GRDECL ACTNUM_0704.prop FAULT_JUN_05.INC PORO_0704.prop PERM_0704.prop --name NORNE_Geo --units METRIC --minpv 500 --pinch 0.001`

**Ask your AI tool:** "Import the Petrel grid in the inbox as the geo model."

#### arsnt geo review

Open a geo version in the review workbench, a page on 127.0.0.1 where you look at it, pin comments, go back and forth with the geo modeler, preview changes and approve or reject (see Reviewing a model). Runs until Ctrl-C. This browser procedure uses a terminal-launched workbench. For desktop decisions, see Working in ARSNT Studio.

| Parameter | Required | Description |
|----|----|----|
| `<version_id>` | yes | the geo version to open |
| `--port` |  | port on 127.0.0.1 (default: any free one) |
| `--no-open` |  | print the link only, e.g. for the Claude desktop browser pane |

**Example**

`arsnt geo review 4`

**Output**

    Geo review workbench for geo version 4:
      http://127.0.0.1:41333/?version_id=4#token=…
    The link holds this session's review token: comments are written as you (gugun). Keep it to yourself. Ctrl-C stops it.

**Ask your AI tool:** "Review session on geo version 4." (the geo modeler waits for your comments; you start the workbench)

#### arsnt geo view

Static view: the geo model as EGRID + INIT (OPM Flow dry run) for ResInsight.

| Parameter | Required | Description |
|----|----|----|
| `<version_id>` | yes | the geo version id |
| `--res` |  | include this res version's region arrays (default: the res on this geo) |
| `--no-res` |  | the geo model alone |
| `--open` |  | open it in ResInsight |
| `--json` |  | print the result as JSON |

**Example**

`arsnt geo view 7 --open`

**Output:** *Needs the OPM Flow binary; not captured. Makes EGRID + INIT by a Flow dry run in* `data/files/qc/geo_<model>_v<N>/static/`*.*

**Ask your AI tool:** "Show geo version 7 in ResInsight."

#### arsnt geo qc

Re-run the standard QC notebook for a draft version (after `return_to_draft`); prints the new report's file id. Then resubmit.

| Parameter      | Required | Description          |
|----------------|----------|----------------------|
| `<version_id>` | yes      | the draft version id |

**Example**

`arsnt geo qc 12`

#### arsnt geo investigate

Start an investigation notebook for a geo version. Writes a starter notebook under the version's `investigations/` folder and prints its path.

| Parameter | Required | Description |
|----|----|----|
| `<version_id>` | yes | the version to investigate |
| `--purpose` | yes | what to look into, e.g. "poor porosity fit at B in layer 2" |
| `--open` |  | open it in VS Code (\[debug\] vscode_bin) |

**Example**

`arsnt geo investigate 12 --purpose "porosity at B in layer 2" --open`

**Ask your AI tool:** "Open an investigation on geo version 12: porosity at B in layer 2."

#### arsnt geo run-notebook

Execute an investigation notebook headlessly and export it to HTML next to it.

| Parameter | Required | Description                         |
|-----------|----------|-------------------------------------|
| `<path>`  | yes      | the investigation notebook (.ipynb) |

**Example**

`arsnt geo run-notebook data/files/qc/geo_<model>_v<N>/investigations/01_<purpose>.ipynb`

### Res

#### arsnt res template

Write the SCAL workbook template (rock types: Corey or measured tables).

| Parameter | Required | Description |
|----|----|----|
| `<out>` | yes | the .xlsx file to write |
| `--example` |  | fill in an example: one Corey and one measured rock type |

**Example**

`arsnt res template scal.xlsx --example`

**Output**

`SCAL template written: scal.xlsx  (put it in the study's inbox, then arsnt data load)`

**Ask your AI tool:** "Give me the SCAL workbook template."

#### arsnt res build

Build a res model on a geo version from a spec and submit it for review. In a study use `study build res` (after the geo task is done).

| Parameter | Required | Description |
|----|----|----|
| `--spec` | yes, unless --from-proposal | res spec JSON (scal, rock, contacts, regions) |
| `--geo-version` | yes, unless --from-proposal | the geo version id it is defined on |
| `--name` | yes, unless --from-proposal | model name, e.g. FieldA_Res |
| `--description` |  | free text stored with the version |
| `--scal` |  | a SCAL workbook (arsnt res template): its rock types replace the spec's scal |
| `--from-proposal` |  | build an accepted review proposal: the base version's spec with its changes, on the same geo version; takes no other option |

**Example**

    arsnt res build --spec res.json --geo-version 7 --name FieldX_Res --scal scal.xlsx
    arsnt res build --from-proposal 3

**Output** (from `study build res FieldA_WF` with auto-approve on)

    {
      "ok": true,
      "status": "approved",
      "version_id": 1,
      …
      "spoken_summary": "Res model FieldA_WF_Res version 1 passed its validator and was approved automatically (approval is disabled): 1 saturation region(s), 1 equilibration region(s), datum 2000 m at 200 bar on geo FieldA_WF_Geo v1."
    }

**Ask your AI tool:** "Build the res model on geo version 7 with scal.xlsx."

#### arsnt res review

Open a res version in the review workbench: relative permeability and capillary pressure curves, regions, contacts, a contact section and aquifers; comments, threads, proposals, What-if previews of contact, SCAL and rock changes, and approve or reject. Same options as `geo review`.

| Parameter      | Required | Description                               |
|----------------|----------|-------------------------------------------|
| `<version_id>` | yes      | the res version to open                   |
| `--port`       |          | port on 127.0.0.1 (default: any free one) |
| `--no-open`    |          | print the link only                       |

**Example**

`arsnt res review 1`

**Output**

    Res review workbench for res version 1:
      http://127.0.0.1:45409/?version_id=1#token=…
    The link holds this session's review token: comments are written as you (gugun). Keep it to yourself. Ctrl-C stops it.

**Ask your AI tool:** "Review session on res version 1."

#### arsnt res qc

Re-run the standard QC notebook for a draft res version (after `return_to_draft`); prints the new report's file id. Then resubmit.

| Parameter      | Required | Description          |
|----------------|----------|----------------------|
| `<version_id>` | yes      | the draft version id |

**Example**

`arsnt res qc 12`

#### arsnt res investigate

Start an investigation notebook for a res version. Writes a starter notebook under the version's `investigations/` folder and prints its path.

| Parameter | Required | Description |
|----|----|----|
| `<version_id>` | yes | the version to investigate |
| `--purpose` | yes | what to look into, e.g. "water below the OWC in EQLNUM 2" |
| `--open` |  | open it in VS Code (\[debug\] vscode_bin) |

**Example**

`arsnt res investigate 12 --purpose "kr end points" --open`

**Ask your AI tool:** "Open an investigation on res version 12: kr end points."

#### arsnt res run-notebook

Execute an investigation notebook headlessly and export it to HTML next to it.

| Parameter | Required | Description                         |
|-----------|----------|-------------------------------------|
| `<path>`  | yes      | the investigation notebook (.ipynb) |

**Example**

`arsnt res run-notebook data/files/qc/res_<model>_v<N>/investigations/01_<purpose>.ipynb`

### Well

#### arsnt well build

Build a well model from CSV/Excel inputs and submit it for review.

| Parameter | Required | Description |
|----|----|----|
| `--wells` |  | wells table (well_name, x, y; type and phase for the completed wells) |
| `--surveys` |  | deviation surveys (well_name, md and x, y, tvd or inc, azi) |
| `--perforations` |  | perforations (well_name, date, top_md, bottom_md) |
| `--history` |  | production history (CSV/Excel, or the Volve workbook) |
| `--controls` |  | prediction controls (well_name, date, control, rate, bhp) |
| `--groups` |  | well groups table |
| `--history-format` |  | `standard` (default) or `volve` |
| `--name` | yes | model name, e.g. FieldA_Wells |
| `--start-date` |  | simulation start (YYYY-MM-DD); events before it are refused |
| `--geo-version` |  | geo version id: perforations are placed in its grid |
| `--unit-system` |  | `METRIC` (default) or `FIELD` |
| `--description` |  | free text stored with the version |
| `--allow-gaps` |  | build even when required inputs are missing |

**Example**

    arsnt well build --wells w.csv --surveys s.csv --perforations p.csv \
        --history h.xlsx --history-format volve --controls c.csv \
        --name FieldX_Wells --geo-version 7 --start-date 2026-11-01

**Output** (a refusal: the controls are dated 2026-01-01, before the start date)

    {
      "ok": false,
      "status": "draft",
      "validator": {
        "errors": [{"rule": "date", "message": "event before start date 2026-11-01", "where": "well I1 2026-01-01 PREDICTION"}, …]
      },
      "spoken_summary": "Validator found 2 error(s). First: event before start date 2026-11-01. The draft is kept for fixing."
    }

With a start date of 2026-01-01 the same tables pass: "Well model FieldA_WF_Wells version 1 passed its validator … 2 wells, 2 perforation records, 0 monthly history rows. The QC notebook flags 0 fail and 1 warn finding(s) for the reviewer."

**Ask your AI tool:** "Build the well model from these tables on geo version 7."

#### arsnt well review

Open a well version in the review workbench: the plan, well paths with perforations, perforated cells, history against measured, cumulative volumes and the schedule; comments, threads, and approve or reject. No proposals or previews: a well change is a data edit, which the modeler asks the data manager for. Same options as `geo review`.

| Parameter      | Required | Description                               |
|----------------|----------|-------------------------------------------|
| `<version_id>` | yes      | the well version to open                  |
| `--port`       |          | port on 127.0.0.1 (default: any free one) |
| `--no-open`    |          | print the link only                       |

**Example**

`arsnt well review 1`

**Ask your AI tool:** "Review session on well version 1."

#### arsnt well qc

Re-run the standard QC notebook for a draft version (after `return_to_draft`); prints the new report's file id. Then resubmit.

| Parameter      | Required | Description          |
|----------------|----------|----------------------|
| `<version_id>` | yes      | the draft version id |

**Example**

`arsnt well qc 12`

#### arsnt well investigate

Start an investigation notebook for a well version. Writes a starter notebook under the version's `investigations/` folder and prints its path.

| Parameter | Required | Description |
|----|----|----|
| `<version_id>` | yes | the version to investigate |
| `--purpose` | yes | what to look into, e.g. "P1 oil volume above measured" |
| `--open` |  | open it in VS Code (\[debug\] vscode_bin) |

**Example**

`arsnt well investigate 12 --purpose "P1 oil volume above measured" --open`

**Ask your AI tool:** "Open an investigation on well version 12: P1 oil volume above measured."

#### arsnt well run-notebook

Execute an investigation notebook headlessly and export it to HTML next to it.

| Parameter | Required | Description                         |
|-----------|----------|-------------------------------------|
| `<path>`  | yes      | the investigation notebook (.ipynb) |

**Example**

`arsnt well run-notebook data/files/qc/well_<model>_v<N>/investigations/01_<purpose>.ipynb`

### Review (you only)

Interactive confirmation helps prevent accidental approval. It does not establish who is typing. `approve` and `reject` ask you to type the word to confirm, so they only work at a terminal. `review proposal accept` asks you to type `accept` the same way. The review workbench (`arsnt review open <kind>`, or `arsnt <kind> review`) decides in the page instead, but only when you started it from a terminal.

#### arsnt review list

What is waiting for review: model versions and decks whose initial state waits for you.

No parameters besides `--config`.

**Example**

`arsnt review list`

**Output**

      deck  id=1    FieldA_WF: initial state waiting (arsnt review accept-init 1)
    1 waiting: fluid FieldB_Oil version 1.
      fluid id=2    FieldB_Oil v1  report: ~/ars-agents/data/files/qc/fluid_FieldB_Oil_v1/fluid_qc.html

**Ask your AI tool:** "What is waiting for my review?"

### arsnt review open

Open a model version in the review workbench, a page on 127.0.0.1: its QC report first, then comments with the modeler, then approve or reject (only when you started it from a terminal). Works for all four kinds; fluid shows its QC report, comments and the Decision box, without views or threads. `arsnt <kind> review <version_id>` does the same. Runs until Ctrl-C.

| Parameter | Required | Description |
|----|----|----|
| `<kind>` | yes | `fluid`, `geo`, `res` or `well` |
| `<version_id>` | yes | the version id |
| `--port` |  | port on 127.0.0.1 (default: any free one) |
| `--no-open` |  | print the link only (e.g. for the Claude desktop browser pane) |

**Example**

`arsnt review open fluid 1`

**Output**

    Fluid review workbench for fluid version 1:
      http://127.0.0.1:34435/?version_id=1#token=...
    The link holds this session's review token: comments are written as you (<you>). Keep it to yourself. Ctrl-C stops it.

**Ask your AI tool:** "How do I review fluid version 1?" It gives you the command; it never starts the workbench itself.

#### arsnt review approve

Approve a model version against its QC report; the approval is tied to the report's sha256.

| Parameter      | Required | Description                                |
|----------------|----------|--------------------------------------------|
| `<kind>`       | yes      | model kind (`fluid`, `geo`, `res`, `well`) |
| `<version_id>` | yes      | the version id (from `review list`)        |
| `--comment`    |          | recorded with the approval                 |

**Example**

`arsnt review approve fluid 2 --comment 'Psat within 0.03%'`

**Output**

    approve: fluid FieldB_Oil v1 (QC report 2026-11-23 20:26:52, ~/ars-agents/data/files/qc/fluid_FieldB_Oil_v1/fluid_qc.html)
    Type 'approve' to confirm: approve
    Approved fluid FieldB_Oil version 1.

**In your review session:** "Approve fluid FieldB_Oil version 1." (reviewer tools; never the workspace session)

arsnt review readiness fluid 2 --json

Inspect the submission, QC report and findings before deciding. Use --qc-report FILE_ID and --submitted QC_READY_AT to check against the submission you saw. The --json flag is required.

arsnt review approve-together --model fluid 2 --model geo 7

Review each report, then type approve in an interactive terminal to approve all listed versions together. If any check fails, none are approved. Repeat --model KIND VERSION_ID for each version. To guard against a changed submission, append its report file ID and quoted submission timestamp to that version’s --model arguments.

Give a reason for each material warning. Repeat --justify FINDING "reason" using the finding IDs from review readiness. Supply these reasons up front for guarded submissions. Otherwise the terminal prompts for missing reasons. An optional --comment applies to every approval.

#### arsnt review reject

Reject a model version; the comment becomes feedback the modeler answers in its next version.

| Parameter      | Required | Description                                  |
|----------------|----------|----------------------------------------------|
| `<kind>`       | yes      | model kind (`fluid`, `geo`, `res`, `well`)   |
| `<version_id>` | yes      | the version id                               |
| `--comment`    | yes      | why; becomes review feedback for the modeler |

**Example**

`arsnt review reject geo 7 --comment "OWC should be 2165 m"`

#### arsnt review comment

Comment on a model version; the modeler answers it in its next version.

| Parameter      | Required | Description                                      |
|----------------|----------|--------------------------------------------------|
| `<kind>`       | yes      | model kind (`fluid`, `geo`, `res`, `well`)       |
| `<version_id>` | yes      | the version commented on                         |
| `<text>`       | yes      | the comment                                      |
| `--item`       |          | what it is about, e.g. 'PERMX layer 3' or 'Psat' |
| `--severity`   |          | `change` (default), `question` or `note`         |

**Example**

`arsnt review comment fluid 2 "Use the separator test GOR of 82 sm3/sm3" --item GOR`

**Output**

`Comment 1 added to fluid FieldB_Oil v1.`

**Ask your AI tool:** "Tell the fluid modeler to use the separator GOR of 82."

#### arsnt review feedback

Review comments and the modelers' answers (open ones unless `--all`).

| Parameter | Required | Description                                          |
|-----------|----------|------------------------------------------------------|
| `--kind`  |          | only this model kind (`fluid`, `geo`, `res`, `well`) |
| `--model` |          | model name                                           |
| `--all`   |          | answered comments too (default: open ones only)      |

**Example**

`arsnt review feedback --all`

**Output**

    1 comment(s):
      #1    fluid FieldB_Oil v1 (change, GOR) Use the separator test GOR of 82 sm3/sm3

**Ask your AI tool:** "Which review comments are still open?"

#### arsnt review thread

A review comment's thread: your comment, the modeler's replies, proposals and their decisions, and whose turn it is. `--reply` writes in it as you; writing in an answered thread reopens it.

| Parameter       | Required | Description                                     |
|-----------------|----------|-------------------------------------------------|
| `<feedback_id>` | yes      | the comment's id (`review feedback` lists them) |
| `--reply`       |          | your message                                    |

**Example**

    arsnt review thread 1
    arsnt review thread 1 --reply "Try a 0.4 cut-off, and give TopRes 4 layers."

**Output**

    #1 geo GEO_REVIEW_TEST v1 [cell 9,3,2 B PORO] question, addressed
      2026-11-26 15:50:54  gugun: Is B's layer 2 porosity from the logs or the kriging? It looks high.
      2026-11-26 15:50:54  geo modeler [message]: From the logs: the cell holds 0.216 and B's upscaled layer-2 value is the same; the 0.5 Vsh cut-off keeps a shaly interval. (views: well)
      2026-11-26 15:50:55  gugun [message]: Try a 0.4 cut-off, and give TopRes 4 layers.
      2026-11-26 15:50:56  geo modeler [proposal]: Proposal #1 on v1: layers [3, 2] -> [4, 2]; petro.vsh_cutoff 0.5 -> 0.4. as asked Expected: B layer 2 PORO about the same; more NTG contrast
      2026-11-26 15:50:57  gugun [accepted]: Proposal #1 accepted: build it.
      2026-11-26 15:51:02  geo modeler [built]: Built v2 from proposal #1 (qc_ready).
      2026-11-26 15:51:09  geo modeler [answer]: addressed: v2: Vsh 0.4, TopRes in 4 layers

**Ask your AI tool:** "Show me the thread on comment 1."

#### arsnt review proposal

A review proposal (geo or res): show it, accept it (the modeler then builds it with `--from-proposal`) or reject it. Accept asks you to type `accept`; reject needs a comment, which goes into its threads.

| Parameter       | Required | Description                  |
|-----------------|----------|------------------------------|
| `<action>`      | yes      | `show`, `accept` or `reject` |
| `<proposal_id>` | yes      | the proposal id              |
| `--comment`     |          | why (required to reject)     |

**Example**

    arsnt review proposal show 3
    arsnt review proposal accept 3
    arsnt review proposal reject 3 --comment "The RFT puts the OWC at 2065 m"

**Output** (`show`)

    Proposal 3 on res GEO_REVIEW_RES v1: built (built v2)
      changes: contacts.owc_depth 2100.0 -> 2060
      why: RFT pressure gradients
      threads: #3

**Ask your AI tool:** "What does proposal 3 change?"

#### arsnt review accept-init

Accept a deck's initial state (the initialisation view) so it can run. Look first: `arsnt results open --deck 1 --init`. Only an accepted initial state can run.

| Parameter   | Required | Description                             |
|-------------|----------|-----------------------------------------|
| `<deck_id>` | yes      | the deck whose initial state you accept |
| `--comment` |          | recorded with the acceptance            |

**Example**

`arsnt review accept-init 1`

#### arsnt review reject-init

Reject a deck's initial state; the comment goes to the model concerned.

| Parameter | Required | Description |
|----|----|----|
| `<deck_id>` | yes | the deck |
| `--comment` | yes | what is wrong, e.g. 'oil below the OWC in EQLNUM 2' |
| `--to` |  | the model the comment is for: `fluid`, `geo`, `res` (default: contacts, SCAL, regions), `well` |

**Example**

`arsnt review reject-init 1 --comment "oil below the OWC in EQLNUM 2" --to res`

#### arsnt review hm

A history-match proposal: show it, accept it (raises a request to each parameter's model owner) or reject it.

| Parameter       | Required | Description                  |
|-----------------|----------|------------------------------|
| `<action>`      | yes      | `show`, `accept` or `reject` |
| `<proposal_id>` | yes      | the match proposal id        |
| `--comment`     |          | why (required to reject)     |

**Example**

    arsnt review hm show 3
    arsnt review hm accept 3
    arsnt review hm reject 3 --comment "PERMX x 0.1 is not credible"

### Deck and import

#### arsnt deck build

Build a deck from a JSON spec. Needs four approved models on one geo version. In a study use `study build deck`.

| Parameter | Required | Description                                 |
|-----------|----------|---------------------------------------------|
| `--spec`  | yes      | deck spec JSON (see the deck-builder skill) |

**Example**

`arsnt deck build --spec spec.json`

**Output** (from `study build deck FieldA_WF`)

    {
      "ok": true,
      "deck_id": 1,
      "path": "~/ars-agents/data/files/decks/FieldA_WF/FIELDA_WF.DATA",
      "status": "validated",
      "init_review": "waiting",
      "models": {"fluid": "FieldA_WF_Oil v1", "geo": "FieldA_WF_Geo v1", "res": "FieldA_WF_Res v1", "well": "FieldA_WF_Wells v1"},
      …
    }

**Ask your AI tool:** "Build the deck for FieldA_WF."

#### arsnt deck init

Initialisation view: the deck at time zero (initial state, fluids in place) for ResInsight.

| Parameter   | Required | Description              |
|-------------|----------|--------------------------|
| `<deck_id>` | yes      | the deck id              |
| `--open`    |          | open it in ResInsight    |
| `--json`    |          | print the result as JSON |

**Example**

`arsnt deck init 1 --open`

**Output:** *Needs the OPM Flow binary; not captured. Runs the deck to time zero and reports fluids in place.*

**Ask your AI tool:** "Show deck 1 at time zero."

#### arsnt deck compare

Are two decks the same simulation deck? Parsed, not text: grid, tables, arrays, schedule.

| Parameter     | Required | Description                       |
|---------------|----------|-----------------------------------|
| `<original>`  | yes      | the reference .DATA file          |
| `<generated>` | yes      | the .DATA file to compare with it |
| `--json`      |          | print the full report as JSON     |

**Example**

`arsnt deck compare original.DATA rebuilt.DATA`

**Output**

    The decks are the same simulation deck: grid, 99 table rows in 12 tables, 7 cell arrays and the schedule (80 report dates) match.
      grid      same
      tables    same
      arrays    same
      schedule  same

**Ask your AI tool:** "Is rebuilt.DATA the same deck as original.DATA?"

#### arsnt import deck

Import a deck into fluid, geo, res and well drafts for review, with a coverage report of what is regenerated, mapped or carried verbatim.

| Parameter | Required | Description                  |
|-----------|----------|------------------------------|
| `--input` | yes      | the .DATA file to import     |
| `--name`  | yes      | name for the imported models |

**Example**

`arsnt import deck --input decks/SPE1CASE1.DATA --name SPE1_IMP`

**Output**

`Imported SPE1CASE1.DATA as SPE1_IMP: fluid, geo, res and well models are waiting for your review. 24 keywords are carried verbatim; schedule is model.`

**Ask your AI tool: "Import decks/SPE1CASE1.DATA as SPE1_IMP."**

#### arsnt import verify

After approval: rebuild, run both, compare.

| Parameter | Required | Description     |
|-----------|----------|-----------------|
| `--name`  | yes      | the import name |

**Example**

`arsnt import verify --name SPE1_IMP`

**Output:** *Needs the OPM Flow binary; not captured. Rebuilds the deck from the approved models, runs both and compares them.*

**Ask your AI tool: "Verify the SPE1_IMP round trip."**

### Runs and results

#### arsnt run

Run a validated deck whose initial state is accepted, with live progress.

| Parameter | Required | Description |
|----|----|----|
| `--deck` | yes | deck name (the latest validated deck with that name) or id |

**Example**

`arsnt run --deck FieldA_WF`

**Output:** *Needs the OPM Flow binary; not captured here.* The progress line looks like this (the example given in the README):

`running, report step 188/247, 03-Jul-2004, 73.4% of simulated time, 4m00s elapsed, about 1m27s left`

**Ask your AI tool:** "Run deck FieldA_WF."

#### arsnt runs list

Runs started by the run agent.

No parameters besides `--config`.

**Example**

`arsnt runs list`

**Output**

`No runs yet (runs started by the run agent are listed here).`

**Ask your AI tool:** "Which runs are there?"

#### arsnt runs watch

Follow a run: report step, date, % done, elapsed, time left, stalls. Ctrl-C stops watching, not the run.

| Parameter | Required | Description |
|----|----|----|
| `<run>` | optional | run id, a run folder or a run.log (default: the latest run) |
| `--interval` |  | seconds between updates (default 2.0) |
| `--once` |  | print the current progress once and exit |

**Example**

`arsnt runs watch 12`

#### arsnt runs store

`arsnt runs store 12`

Stores a finished run's results, for a run whose results weren't stored when it ended (its status stays `done`, not `stored`). Values Flow leaves undefined, such as the oil-efficiency ratio (ROEW) of a region that holds no oil, aren't stored; a vector with no defined value at all is named. Storing a run already stored changes nothing.

**Output:** *Needs the OPM Flow binary; not captured.* Same progress line as `run`; warns after 2 minutes without new log output, and prints the last log lines if Flow exits without finishing.

**Ask your AI tool:** "How is run 12 doing?"

arsnt runs stop 12 --grace 10

Check the run ID before stopping Flow. Ctrl-C in runs watch only ends monitoring. The stop command gives Flow 10 seconds by default before forcing it to exit. A stopped run is marked failed, with a record of who stopped it and how far it got. Output files are kept.

#### arsnt results open

Open a run, a geo static view or a deck's initialisation view in ResInsight.

| Parameter | Required | Description |
|----|----|----|
| `--run` |  | run id (default: the study's run, or the latest run) |
| `--study` |  | the study whose run to open |
| `--case` |  | an EGRID/.DATA path or a run folder |
| `--geo` |  | a geo version id: its static view (grid and properties, no simulation) |
| `--deck` |  | a deck id: its initialisation view (the dynamic model at time zero) |
| `--init` |  | with --deck: the initialisation view (the default for --deck) |
| `--dry-run` |  | print the command, don't start ResInsight |

**Example**

    arsnt results open --study FieldA_WF
    arsnt results open --geo 7
    arsnt results open --deck 1 --init

**Output** (Norne, with ResInsight 2026.11 on a desktop)

    $ arsnt results open --run 1
    Opening run 1 of deck NORNE_HM in ResInsight: NORNE_HM.EGRID, with its summary vectors.
    $ arsnt results open --deck 1 --init
    Opening initialisation view of deck 1 (time zero) in ResInsight: INIT_NORNE_HM.EGRID, with its summary vectors.

**Output** (a study with no run yet)

`Nothing to open: study FieldA_WF has no finished run yet.`

**Ask your AI tool:** "Show FieldA_WF's run in ResInsight."

arsnt results qc-data 12 --json

Read the versioned QC dataset for run 12, including material balance and numerical diagnostics where available. Check for missing evidence before drawing conclusions. The command requires --json and does not start Flow or change the workspace.

### History matching

Historical examples follow. The current SPE1 fixture uses layer 1 PERMX ×0.5 and krg_max 0.5. The earlier outputs were captured on 2026-11-24 with OPM Flow: on Norne imported as a study (`observations` to `match-report`, against its own 1997–2006 history) and on an earlier synthetic box model (`optimise` to `confirm`: PERMX ×0.5 in layer 1 and Corey nw 3 to recover). Workspace paths are shortened to `~/hm-demo`. The History matching and Prediction sections of Working in a study shows how they fit together, from misfit to confirmation. Four options recur, with the same meaning everywhere:

| Option | Meaning |
|----|----|
| `--study` | the study whose measured production (`data_production`) is the observation |
| `--source` | where the observations come from: `auto` (default), `data_production`, `deck_history` (the deck's W\*H vectors) or `run` (another run) |
| `--truth-run` | with `--source run`: the run taken as truth |
| `--objective` | JSON, inline or a file holding it: weights, sigma, period, exclude_wells, include_honoured. For example `--objective '{"sigma": {"oil": {"rel": 0.1, "abs": 20}, "bhp": {"abs": 10}}}'` |

#### arsnt hm observations

What can be matched: per well, the quantities with data and the history control.

| Parameter | Required | Description |
|----|----|----|
| `--run` |  | a run: its deck's history and controls |
| `--study`, `--source`, `--truth-run` |  | see above |
| `--json` |  | print the result as JSON |

**Example**

`arsnt hm observations --run 1`

**Output** (Norne: 30 wells, the deck's own history)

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

**Ask your AI tool:** "What can we match in FieldA_WF?"

#### arsnt hm misfit

Misfit of a finished run per well and quantity, worst terms first.

| Parameter | Required | Description |
|----|----|----|
| `<run>` | yes | the run id |
| `--objective`, `--study`, `--source`, `--truth-run` |  | see above |
| `--terms` |  | how many terms to list (default 20) |
| `--json` |  | print the result as JSON |

**Example**

`arsnt hm misfit 1 --objective sigma.json --terms 10`

**Output** (σ for a field: rates 10 % with a floor of 20 sm3/d, gas 5000, BHP 10 bar, in `sigma.json` as `{"sigma": {...}}`)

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

**Ask your AI tool:** "How well does run 12 match the history?"

#### arsnt hm report

The HM report of a run: a notebook and its HTML, observed against simulated per well.

| Parameter                                           | Required | Description |
|-----------------------------------------------------|----------|-------------|
| `<run>`                                             | yes      | the run id  |
| `--objective`, `--study`, `--source`, `--truth-run` |          | see above   |

**Example**

`arsnt hm report 1 --objective sigma.json`

**Output**

    Run 1 against deck history: misfit 47.39 over 7899 points. D-1CH: cumulative water +545 % (misfit 1547.0); B-3H: cumulative water +57 % (misfit 678.9); E-3AH: cumulative water +507 % (misfit 320.1). Report written.
    ~/hm-demo/files/hm/report_run1_20261124_081039/hm_report.html

**Ask your AI tool:** "Make the HM report for run 12."

#### arsnt hm targets

What parameters can act on in a deck: zones, layers, faults, SATNUMs, aquifers, with current values.

| Parameter | Required | Description              |
|-----------|----------|--------------------------|
| `--deck`  | yes      | the deck id              |
| `--json`  |          | print the result as JSON |

**Example**

`arsnt hm targets --deck 1`

**Output** (Norne: no zones on an imported grid, so parameters target layer ranges)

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

**Ask your AI tool:** "What can a history match change in deck 1?"

#### arsnt hm setup

Check and store a history-match setup; prints the read-back. Nothing runs yet.

| Parameter | Required | Description |
|----|----|----|
| `<name>` | yes | a name for the history match |
| `--deck` | yes | the deck id |
| `--params` | yes | JSON: `[parameters]` or `{"parameters": [...], "objective": {...}}` (inline, or a file) |
| `--study`, `--source`, `--truth-run` |  | see above |

Each parameter has a `name`, a `kind` (from `hm targets`), a `target` (`zone`, `layers`, `satnum`, `fault` or `aquifer`) and `low` / `high`:

    [{"name": "kx_top", "kind": "permx_mult", "target": {"zone": "TopRes"}, "low": 0.4, "high": 2.5},
     {"name": "kz",     "kind": "permz_mult", "target": {},                 "low": 0.1, "high": 10},
     {"name": "nw",     "kind": "corey_nw",   "target": {"satnum": 1},      "low": 1.5, "high": 4}]

**Example**

`arsnt hm setup NORNE_HM --deck 1 --params params.json --source deck_history`

**Output** (`params.json` holds `{"parameters": [...], "objective": {"sigma": ...}}`: PERMX per formation and four faults)

    History match NORNE_HM (revision 1) on deck 1: 8 parameter(s): kx_Garn: permx x 0.3-3 log in layers 1-3 (start 1); kx_Ile: permx x 0.3-3 log in layers 5-11 (start 1); kx_Tofte: permx x 0.3-3 log in layers 12-14 (start 1); kx_Tilje: permx x 0.3-3 log in layers 15-22 (start 1); tf_BC: multflt 0.001-1 log in fault BC (start 0.1); tf_DI: multflt 0.001-1 log in fault DI (start 0.1); tf_C_01: multflt 0.001-1 log in fault C_01 (start 0.01); tf_E_01: multflt 0.001-1 log in fault E_01 (start 0.01). Observations: the deck's history. σ: oil 10% (floor 20), water 10% (floor 20), BHP 10.
    hm id 1, revision 1

**Ask your AI tool:** "Set up a match on deck 1: PERMX per zone 0.4 to 2.5, PERMZ 0.1 to 10, Corey nw 1.5 to 4."

#### arsnt hm base

The base case's misfit (runs the base deck if it has no finished run).

| Parameter | Required | Description              |
|-----------|----------|--------------------------|
| `<hm>`    | yes      | history match name or id |

**Example**

`arsnt hm base NORNE_HM`

**Output** (the deck's own run is the base case: nothing runs)

    job 1: 1 case(s), 3 at a time
    Job 1 (base) is done: 1 of 1 case(s) done, 0 running, 0 failed; best misfit 47.4 (case 0).

#### arsnt hm sensitivity

Each parameter at its low and high end, run in parallel within `[hm]` capacity; prints the tornado.

| Parameter | Required | Description              |
|-----------|----------|--------------------------|
| `<hm>`    | yes      | history match name or id |

**Example**

`arsnt hm sensitivity NORNE_HM`

**Output** (17 Norne cases, 3 at a time, about 5 min each)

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

**Ask your AI tool:** "Run the sensitivity for FA_HM1."

#### arsnt hm status

A history-match job's progress or result.

| Parameter | Required | Description                            |
|-----------|----------|----------------------------------------|
| `<job>`   | yes      | the job id (printed when a job starts) |
| `--json`  |          | print the result as JSON               |

**Example**

`arsnt hm status 2`

**Output**

`Job 2 (sensitivity) is done: 17 of 17 case(s) done, 0 running, 0 failed; best misfit 40.8 (case 16). Most improving: tf_E_01 at its high end (-6.63), kx_Tofte at its low end (-6.08), kx_Ile at its high end (-3.68). No effect: kx_Garn, tf_BC.`

**Ask your AI tool:** "How is the sensitivity going?"

#### arsnt hm stop

Stop a job; started again, it continues where it stopped.

| Parameter | Required | Description            |
|-----------|----------|------------------------|
| `<job>`   | yes      | the job id             |
| `--now`   |          | kill the running cases |

**Example**

`arsnt hm stop 4`

**Ask your AI tool:** "Stop the sensitivity."

#### arsnt hm cases

The evaluated cases, best first.

| Parameter | Required | Description                              |
|-----------|----------|------------------------------------------|
| `<hm>`    | yes      | history match name or id                 |
| `--order` |          | `misfit` (best first, default) or `case` |
| `--limit` |          | how many (default 20)                    |
| `--json`  |          | print the result as JSON                 |

**Example**

`arsnt hm cases NORNE_HM --limit 6`

**Output**

      case  16 done    misfit      40.76  tf_E_01 high  [kx_Garn=1, kx_Ile=1, kx_Tofte=1, kx_Tilje=1, tf_BC=0.1, tf_DI=0.1, tf_C_01=0.01, tf_E_01=1]
      case   5 done    misfit       41.3  kx_Tofte low  [kx_Garn=1, kx_Ile=1, kx_Tofte=0.3, kx_Tilje=1, tf_BC=0.1, tf_DI=0.1, tf_C_01=0.01, tf_E_01=0.01]
      case   4 done    misfit      43.71  kx_Ile high  [kx_Garn=1, kx_Ile=3, kx_Tofte=1, kx_Tilje=1, tf_BC=0.1, tf_DI=0.1, tf_C_01=0.01, tf_E_01=0.01]
      case   7 done    misfit      45.93  kx_Tilje low  [kx_Garn=1, kx_Ile=1, kx_Tofte=1, kx_Tilje=0.3, tf_BC=0.1, tf_DI=0.1, tf_C_01=0.01, tf_E_01=0.01]
      case  12 done    misfit      46.68  tf_DI high  [kx_Garn=1, kx_Ile=1, kx_Tofte=1, kx_Tilje=1, tf_BC=0.1, tf_DI=1, tf_C_01=0.01, tf_E_01=0.01]
      case   2 done    misfit      47.25  kx_Garn high  [kx_Garn=3, kx_Ile=1, kx_Tofte=1, kx_Tilje=1, tf_BC=0.1, tf_DI=0.1, tf_C_01=0.01, tf_E_01=0.01]

**Ask your AI tool:** "Which cases are best so far?"

#### arsnt hm case

One case in detail (JSON).

| Parameter | Required | Description              |
|-----------|----------|--------------------------|
| `<hm>`    | yes      | history match name or id |
| `<case>`  | yes      | the case number          |

**Example**

`arsnt hm case NORNE_HM 16`

**Output**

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

#### arsnt hm match-report

The HM report of a history match: best and base case, tornado.

| Parameter | Required | Description              |
|-----------|----------|--------------------------|
| `<hm>`    | yes      | history match name or id |

**Example**

`arsnt hm match-report NORNE_HM`

**Output**

    History match NORNE_HM: best case 16 (tf_E_01 high) misfit 40.8, base 47.4. Report written.
    ~/hm-demo/files/hm/NORNE_HM_r1/report_20261124_081047/hm_report.html

**Ask your AI tool:** "Show me the match report."

#### arsnt hm optimise

Bounded least squares from the best case so far (foreground, restartable).

| Parameter | Required | Description |
|----|----|----|
| `<hm>` | yes | history match name or id |
| `--start` |  | `best` (from the best case so far, default) or `start` (from the setup values) |
| `--budget-runs` |  | stop after this many Flow runs (default 200) |
| `--budget-hours` |  | stop after this many hours |
| `--target` |  | stop at this misfit |

**Example**

`arsnt hm optimise SYN --start start --budget-runs 100`

**Historical output (earlier synthetic model, from the start values**; the truth is kx_L1 0.5, nw 3)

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

**Ask your AI tool:** "Optimise FA_HM1 from the best case."

#### arsnt hm propose

A match proposal from the best case: values rounded, run as its own case, for your review.

| Parameter  | Required | Description                                            |
|------------|----------|--------------------------------------------------------|
| `<hm>`     | yes      | history match name or id                               |
| `--case`   |          | propose this case instead of the best                  |
| `--note`   |          | a note for the reviewer                                |
| `--digits` |          | significant figures of the proposed values (default 3) |

**Example**

`arsnt hm propose SYN --note "synthetic truth"`

**Output**

`Proposal 1 for SYN: misfit 0 (base 1.2). geo: PERMX and PERMY x 0.5 in layers 1. res: Corey nw 3 in SATNUM 1 (was 2). The engineer reviews it with: arsnt review hm show 1.`

Then, as the engineer:

`arsnt review hm show 1`

    Proposal 1 for history match SYN (revision 1, deck 1): proposed
      misfit 0 (base 1.204), case 18
      geo: PERMX and PERMY x 0.5 in layers 1
      res: Corey nw 3 in SATNUM 1 (was 2)
      report: ~/hm-demo/files/hm/SYN_r1/report_20261124_073634/hm_report.html
      decide: arsnt review hm accept 1   or   arsnt review hm reject 1 --comment '...'

`arsnt review hm accept 1`

    Proposal 1 accepted.
      No study: give these changes to the modelers yourself:
        geo: PERMX and PERMY x 0.5 in layers 1
        res: Corey nw 3 in SATNUM 1 (was 2)

**Ask your AI tool:** "Propose the best case."

#### arsnt hm proposal

A match proposal (JSON).

| Parameter       | Required | Description     |
|-----------------|----------|-----------------|
| `<proposal_id>` | yes      | the proposal id |

**Example**

`arsnt hm proposal 1`

**Output** (before the decision)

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

#### arsnt hm confirm

Does a run of the rebuilt deck equal the proposal's case? A confirmed proposal is what lets the study's `match` task complete.

| Parameter | Required | Description |
|----|----|----|
| `<proposal_id>` | yes | the proposal id |
| `--run` | yes | the run of the deck built from the modelers' new versions |

**Example**

`arsnt hm confirm 1 --run 3`

**Output** (run 3: the deck rebuilt from geo, res and well versions with PERMX ×0.5 in layer 1 and nw 3)

`Proposal 1 confirmed: run 3 equals case 18 on 720 monthly values (largest difference 0.0e+00).`

**Ask your AI tool:** "Does run 15 confirm proposal 3?"

### Forecast scenarios

Forecast cases of a study, from its base (the confirmed history match, else the study's run); see Forecast scenarios in Working in a study. The outputs below are real, captured on 2026-12-08 with OPM Flow on the Norne sample study, with two scenarios to 2015: `base`, the 36 wells running on under their last controls, and `infill`, a producer D-5H from 2007 in a strip of the Ile and Tofte formations that the run leaves unswept (cell 29, 22, layers 10 to 14). Workspace paths are shortened to `~/arsnt-ws`.

#### arsnt scenario create

Make a scenario: its well model version (from the data folder, or the base's) and, once that version is approved, its deck. The initial state is carried over from the base deck when the fluids in place are the same.

| Parameter | Meaning |
|----|----|
| `<study>` `<name>` | The study, and the scenario's name (letters, digits, - and \_) |
| `--end <date>` | The scenario's end date, YYYY-MM-DD, after the base deck's |
| `--data <folder>` | CSV or Excel tables: wells, surveys, perforations (MD, or cells i, j, k1, k2) for new wells; controls from a date for any well. Without it, the base wells run on to the end date |
| `--description <text>` | What the scenario tries |
| `--json` | The full result as JSON |

**Example**

    arsnt scenario create NORNE base --end 2015-01-01 --description "the 36 wells on their last controls, to 2015"
    arsnt scenario create NORNE infill --end 2015-01-01 --data ~/norne-infill --description "infill producer D-5H from 2007 in the unswept Ile/Tofte strip at (29, 22)"

**Output**

    Scenario base of study NORNE: base deck NORNE (the study's run), the base wells as they are, to 2015-01-01. Deck NORNE_base is built and passed the OPM parser. Initial state accepted: carried over from deck 1 (same fluid, geo and res, same fluids in place), accepted by gugun.
    Scenario infill of study NORNE: base deck NORNE (the study's run), new wells D-5H, to 2015-01-01. Its well version NORNE_Wells_infill v1 waits for review: approve it (arsnt review approve well 2), then arsnt scenario run NORNE infill.

**Ask your AI tool:** "Make a forecast scenario for NORNE to 2015 with the infill producer in ~/norne-infill."

#### arsnt scenario list

The study's scenarios, each with its status, well version, deck, run and next step.

| Parameter | Meaning                 |
|-----------|-------------------------|
| `<study>` | The study               |
| `--json`  | The full result as JSON |

**Example**

`arsnt scenario list NORNE`

**Output**

      base             run    to 2015-01-01  well NORNE_Wells v1 (approved)  deck 2  run 2  next: compare it
      infill           run    to 2015-01-01  well NORNE_Wells_infill v1 (approved)  deck 3  run 3  next: compare it
    Study NORNE has 2 scenario(s): base run; infill run.

**Ask your AI tool:** "Which forecast scenarios does NORNE have?"

#### arsnt scenario build

Build a scenario's deck after its well version is approved (`create` does it at once when the version is approved already).

| Parameter          | Meaning                    |
|--------------------|----------------------------|
| `<study>` `<name>` | The study and the scenario |
| `--json`           | The full result as JSON    |

#### arsnt scenario run

Run a scenario's deck to its end date and wait for it. Refused until the well version is approved and the deck's initial state accepted.

| Parameter          | Meaning                     |
|--------------------|-----------------------------|
| `<study>` `<name>` | The study and the scenario  |
| `--timeout <s>`    | Seconds to wait for the run |
| `--json`           | The full result as JSON     |

**Example**

`arsnt scenario run NORNE infill`

**Output**

    run 3 started (deck 3); follow it with `arsnt runs watch 3`
    Scenario infill ran (run 3) and its results are stored. Stored 2881 vectors for run 3. At the end: FOPR 1.48e+03, FPR 191, FWCT 0.947.

**Ask your AI tool:** "Run the infill scenario."

#### arsnt scenario compare

The comparison report of the scenarios that have run, with the base run: field rates, cumulatives, recovery factor, well rates and each case at its end date. Kept in the study folder and listed with its QC reports; it completes the study's forecast task.

| Parameter   | Meaning                                                    |
|-------------|------------------------------------------------------------|
| `<study>`   | The study                                                  |
| `[names …]` | The scenarios to compare (default: every one that has run) |
| `--open`    | Open the report in the browser                             |
| `--json`    | The full result as JSON                                    |

**Example**

`arsnt scenario compare NORNE base infill`

**Output**

`Compared 2 scenario(s) to their end dates: base run: oil 67,201,904 sm3, recovery 41.80%; base: oil 75,701,912 sm3, recovery 47.08%; infill: oil 76,182,072 sm3, recovery 47.38%. Report: ~/arsnt-ws/data/files/studies/NORNE/forecast/compare_20261208_143026/forecast_compare.html`

**Ask your AI tool:** "Compare the forecast scenarios of NORNE."
