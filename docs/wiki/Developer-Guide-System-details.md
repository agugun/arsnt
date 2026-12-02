The IT side of the system: checking the agents and their database, backing up and cleaning the workspace, fixing what goes wrong, and how the installation is put together.

## Monitoring the agents

**Agents' condition.** Ask "how are the agents?" (the `opm-doctor` skill, or `/opm-doctor`), or run `arsnt doctor` in the workspace (`-v` for every check and each agent's tasks, reviews and runs; `--deep` to start each server). Per agent it says whether it is installed, its skill is current, its servers are approved by Claude Code and start, what it last did and what is waiting for it, and the fix for anything wrong. It also fails if the reviewer server is in the agents' workspace.

Everything the agents write lands in the workspace database, `~/opm-agents/data/opm.db`, so DBeaver Community Edition shows it table by table.

**1. Install** (needs `sudo`; about 250 MB, Java included):

```bash
sudo snap install dbeaver-ce --classic
```

**2. Connect.** New Database Connection > SQLite > path `/home/<you>/opm-agents/data/opm.db`, accept the one-time driver download, then under Connection details tick **Read-only connection** before Finish.

**Why read-only.** The database's triggers already refuse changing a decided model's status, editing data of an approved or rejected version, and deleting `approvals` or `audit_log` rows. Other tables (`files` with paths and checksums, `decks`, `runs`) are not guarded. Approve and reject only with `arsnt review` or the reviewer server, never by editing tables.

**3. Where to look**

| Table or view | Shows |
| --- | --- |
| `audit_log` | every data-server write (create version, write tables, submit, approve): agent (`profile`), tool, outcome (`ok` or the error code), time. Reads are not logged |
| `studies`, `study_tasks`, `study_requests`, `study_events` | the study boards: tasks and their status, open requests, the history |
| `pending_review_fluid`, `_geo`, `_res`, `_well` | models waiting for your review |
| `fluid_model_versions`, `geo_model_versions`, `res_model_versions`, `well_model_versions` | every version and its status |
| `approvals`, `review_feedback` | approve and reject decisions; comments and the modelers' answers |
| `decks`, `runs`, `results` | built decks, simulation runs and their summary vectors |

**Write activity per agent** (paste in an SQL editor):

```sql
SELECT profile AS agent, COUNT(*) AS calls, SUM(outcome <> 'ok') AS failed, MAX(at) AS last_seen
FROM audit_log GROUP BY profile ORDER BY last_seen DESC;
```

DBeaver does not refresh on its own: press F5 on a table. Not in the database: calls to the PVT and simulation servers, the Flow runs that `arsnt import verify` makes (logs under `data/files/imports/<name>/import-NNN/run_*`), and the agents' own reasoning, which stays in the Claude Code sessions of the workspace.

## Backup and clean

Back up before an upgrade or a big change; clean when the file store grows. `arsnt clean` lists first and removes nothing without `--yes`.

```bash
arsnt backup            # opm.db (a consistent copy), arsnt.toml, manifest.json in ~/.local/share/arsnt/backups
arsnt backup --files    # also the file store, without the views
arsnt clean             # the size of each file-store folder, and what can go
arsnt clean --yes       # remove it (--runs, --imports, --views: only those)
```

| Clean removes | Kept |
| --- | --- |
| Output folders of failed runs | the run rows, noted "files removed by arsnt clean" |
| Older imports none of whose models are approved | the newest import of each deck, and any with an approved model |
| Initialisation views and geo static views | nothing lost: each is made again when opened |

It never touches anything outside the file store, and the agents ask you before running it. To restore into the same workspace: close Claude Code, move `data/opm.db` aside, extract the archive, and copy `opm.db` (and `files/` from a `--files` backup) back into `data/`. The database keeps absolute paths into the workspace, so restore into the same folder.

## Troubleshooting

Most refusals come from the database's safety rules; each message names what to do next.

| Message | Meaning | What to do |
| --- | --- | --- |
| `fluid model version is not approved` (or geo, res, well) | A deck asked for a model that hasn't been approved | Review and approve it, or name an approved version |
| `fluid and geo unit systems differ` | Models in METRIC and FIELD were mixed | Rebuild one model in the other unit system |
| `well model was built against a different geo model version` | IJK completions belong to another grid | Use that geo version, or ask for MD completions |
| `... is qc_ready (frozen for review)` | The agent tried to edit a version under review | Expected; the agent moves it back to draft to revise |
| `approve/reject only through the approvals table` | Something tried to approve without the reviewer tool | Approve from your own client |
| `reviewed QC report does not match` | The report changed after you opened it | Re-open the latest report, then decide |
| `VALIDATION_FAILED` | Data broke a validator rule (listed in details) | The agent fixes it; if it can't, it asks you |
| Tuning misses tolerance | EOS can't match the lab data within limits | Check the lab data, accept a wider tolerance, or change EOS options |
| OPM parser check fails | The deck has a keyword or consistency error | The deck is stored as failed with the OPM log; fix the model or spec it names and build again |
| ... was created before 0.3 | The database predates the res model | Move it aside and run arsnt init-db (or set up a new workspace), then rebuild the studies |
| res model is defined on a different geo model version | The deck's res version was built on another grid | Build a res version on the deck's geo version, or use the geo version the res was built on |
| \[paths\] flow\_bin points at the Debug build | Runs would use the slow Debug Flow | Set flow\_bin to the release flow; keep the Debug build under \[debug\] opm\_debug\_flow |
| An agent can't call its tools | Its MCP server isn't approved, or its install is out of date | Run arsnt doctor (or ask how are the agents) and apply the fix it names |
| the \<model> data isn't ready | The study lacks data that modeler needs | Add the file to the inbox and run arsnt data load again; data check lists what is missing |
| deck \<n> not found (database ...) | The command used another workspace's database | arsnt doctor shows which config it used; pass --config or set ARSNT\_CONFIG for a workspace other than the default |
| ResInsight not found | Not on PATH, in /opt/ResInsight or in \~/.local/opt/ResInsight | Run tools/install\_resinsight.sh, or set \[viewer\] resinsight\_bin to the launcher |
| The agents don't know a new command or skill | The workspace predates the upgrade | arsnt workspace update \~/opm-agents (in a clone: arsnt mode sync), then restart Claude Code |
| server opm-...: disabled in .claude/settings.local.json | The servers were declined ("don't use") at Claude Code's first start; /mcp no longer lists them | Close Claude Code, rename disabledMcpjsonServers to enabledMcpjsonServers in that file, start it again |
| hello shows a stage as failed | The part of the install that stage needs isn't working | Fluid: check NeqSim and Java; deck and run: check OPM Flow. arsnt doctor shows which is missing |

## Installation details

ARSNT installs two ways, and both can live on one machine: a **release** (what users install, from a `vX.Y.Z` tag) and a **development clone** (`main` or a branch). On a fresh Ubuntu laptop either takes about 25 minutes, most of it downloading OPM Flow, ResInsight and the open decks.

**Release install** (the User Guide's steps):

```bash
curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash
arsnt workspace create ~/opm-agents
```

`get.sh` (attached to every GitHub release) clones into `~/arsnt`, checks out the newest `vX.Y.Z` tag and runs `tools/install.sh`. `ARSNT_DIR=<folder>` clones elsewhere, `VERSION=v0.4.0` pins a release, `CHANNEL=main` follows `main`, `NO_INSTALL=1` clones only; `install.sh`'s variables are passed on.

**Development install:**

```bash
git clone https://github.com/agugun/arsnt.git ~/repo/arsnt && cd ~/repo/arsnt
tools/install.sh                       # add RUN_TESTS=1 to run the test suite at the end
arsnt workspace create ~/opm-agents-dev
```

`tools/install.sh` installs the system packages and OPM Flow (sudo), the `.venv` with `arsnt`, ResInsight and the open decks. `SKIP_APT=1` skips the system packages and Flow (no sudo); `SKIP_DATA=1` the open decks; `SKIP_RESINSIGHT=1` ResInsight; `NO_LINK=1` leaves `~/.local/bin` alone; `PYTHON=<python 3.11+>` picks the interpreter (default `/usr/bin/python3`). Safe to run again. Upgrading from 0.3, it also removes the old `opmagent` package from the venv and moves `~/.local/share/opmagent` to `~/.local/share/arsnt` (a link left at the old name).

`arsnt workspace create` writes the workspace (as `arsnt setup`), makes it the default, adds the `$OPWS` shell variables, then runs `arsnt doctor` and `arsnt hello`. Options: `--approve-servers` (pre-approve the MCP servers for Claude Code), `--auto-approve` (models that pass their validator are approved without you), `--resinsight <launcher>`, `--skip-hello`, `--no-default`, `--no-opws`. The folder must be new or empty. `tools/create_workspace.sh` does the same with the clone's environment, taking the options as variables.

**Check it.** `arsnt doctor` lists the prerequisites, then each agent. On a new workspace every agent warns "server not approved" until Claude Code approves its servers (Setting up Claude Code, below):

```plain
[ok]   config: database=~/opm-agents/data/opm.db  (~/opm-agents/arsnt.toml, from this folder)
[ok]   java: openjdk version "17.0.21.1" 2026-11-17
[ok]   neqsim: importable
[ok]   opm parser (opm.io): importable
[ok]   OPM simulator: flow binary: /usr/bin/flow
[ok]   ResInsight: ~/.local/opt/ResInsight/bin/resinsight
[ok]   database: exists

Agents in ~/opm-agents
[warn] fluid-modeler    no writes yet          nothing waiting
         [warn] server opm-data-fluid: not approved in .claude/settings.local.json: Claude Code asks at the next start
```

Then finish hello: without auto-approve it stops after the four demo models (`arsnt review approve-hello`, type `approve`, then `arsnt hello` again) and once more at the deck's initial state (the same two commands), then runs the deck for five years.

**What goes where**

| What | Where | Made by |
| --- | --- | --- |
| The release install and its venv | `~/arsnt`, a checkout of the newest `vX.Y.Z`, with `.venv` (from the system `/usr/bin/python3`) | `get.sh`, `install.sh` |
| A development clone and its venv | e.g. `~/repo/arsnt` (`main` or a branch), with `.venv` | `git clone`, `install.sh` |
| The `arsnt` command | `~/.local/bin/arsnt`, a standalone launcher (`tools/arsnt`): runs the install of the workspace you are in, else the active mode's; handles `arsnt mode` itself | `install.sh` |
| `opmagent`, the 0.3 name | `~/.local/bin/opmagent`, a link to the active install's alias (prints a note) | `install.sh`, `arsnt mode` |
| OPM Flow (release build) | `/usr/bin/flow`, from the OPM package archive | `install.sh` (sudo) |
| ResInsight | `~/.local/opt/ResInsight` (or `/opt/ResInsight` with `SYSTEM=1`) | `tools/install_resinsight.sh`, run by `install.sh` when it isn't found |
| Open test decks (SPE1, SPE9, Norne) | `~/.local/share/arsnt/open-data` | `install.sh` (`tools/fetch_open_data.sh`) |
| An agents' workspace: config, database, file store, `.mcp.json`, agents, skills, `CLAUDE.md` | `~/opm-agents` (one per mode, e.g. `~/opm-agents-dev`) | `arsnt workspace create` (`arsnt setup`) |
| The default workspace | `~/.config/arsnt/arsnt.toml`, a link to the current workspace's config | `arsnt workspace create`, `switch` |
| Known workspaces; the modes | `~/.config/arsnt/workspaces.json`; `~/.config/arsnt/modes.json` | `arsnt workspace`; `arsnt mode` |
| Backups | `~/.local/share/arsnt/backups` | `arsnt backup` |

**Which install and config a command uses.** `arsnt` on PATH runs the install of the workspace you are in (the one its `.mcp.json` servers run), else the active mode's install; agents' commands therefore always reach their own workspace's install. That install finds its config in `--config`, then `ARSNT_CONFIG`, then `arsnt.toml` in the current folder, then the default workspace. The 0.3 names (`OPMAGENT_CONFIG`, `opmagent.toml`, `~/.config/opmagent/opmagent.toml`) are read after these. `arsnt doctor` says which config it used and why.

**Upgrade.** A release install: `~/arsnt/tools/upgrade.sh` moves it to the newest release of its channel, reinstalls (without apt, the open decks and ResInsight unless `SKIP_APT=0` etc.) and updates the current workspace if that workspace runs this install; with modes, `arsnt mode upgrade` does it from either mode. A development clone: `git pull`, then `arsnt mode sync` (or `tools/install.sh` and `arsnt workspace update`). Restart Claude Code in the workspace afterwards. The release's CHANGELOG section says at the top when an upgrade needs more: 0.3 needed a fresh database; 0.4 moves a workspace to the new names (`opmagent.toml` becomes `arsnt.toml` with a link at the old name, `.mcp.json` runs the `arsnt-*` servers, the permissions allow `arsnt`), and `opmagent` stays as an alias for now.

**ResInsight upgrade.** `FORCE=1 tools/install_resinsight.sh` installs the latest release and keeps the old one as `.old`; `VERSION=<tag>` picks a release, and a downloaded archive can be passed as the argument.

### Setting up Claude Code

The agents run inside Claude Code: the workspace already holds everything Claude Code needs (`.mcp.json`, `.claude/agents/`, `.claude/skills/`, `.claude/settings.json`, `CLAUDE.md`), so setup is installing Claude Code, starting it in the workspace and approving the servers once.

1. **Install Claude Code and sign in.** Follow the official instructions at [code.claude.com](https://code.claude.com/docs) (native installer or npm), then run `claude` once in any folder and sign in with your Claude account.

   Or use the Claude desktop app: install it from claude.ai/download and sign in. Its **Code** tab runs Claude Code.
2. **Start it in the workspace.**

   ```bash
   cd ~/opm-agents
   claude
   ```

   Claude Code reads the workspace's `CLAUDE.md` (the rules every agent follows) and its `.mcp.json` (the agents' MCP servers).

   In the desktop app: open the **Code** tab and start a session with `~/opm-agents` as its folder. It reads the same `CLAUDE.md`, `.mcp.json`, agents and skills. Some terminal dialogs (such as `/mcp` and `/agents`) may not open there; `arsnt doctor` in a terminal gives the same check.
3. **Approve the MCP servers.** At the first start Claude Code asks once per server (`opm-data-fluid`, `opm-data-geo`, …, `opm-pvt`, `opm-sim`, `opm-hm`). Answer yes to each. `arsnt workspace create --approve-servers` approves them up front instead. If you answered "don't use", close Claude Code, rename `disabledMcpjsonServers` to `enabledMcpjsonServers` in `.claude/settings.local.json`, and start again.

4) **Check the agents and servers.**
   - `/agents` lists the ten agents (data-manager, fluid-modeler, geo-modeler, res-modeler, well-modeler, deck-importer, deck-builder, run-agent, results-viewer, history-matcher). Each definition's `tools:` line names only its own servers.
   - `/mcp` lists the servers as connected. A failed server means its command can't start: run `arsnt doctor --deep` in a terminal.
   - Ask "how are the agents?" (the `opm-doctor` skill) for the same check in words.
5) **Add the reviewer server to your own client only.** Approvals need the reviewer tools, which agents must never have. In a Claude Code session you use yourself, outside the workspace (for example `~/opm-review`), add the `opm-reviewer` entry from `~/opm-agents/reviewer-mcp.json`:

   ```bash
   mkdir -p ~/opm-review && cd ~/opm-review
   claude mcp add-json opm-reviewer "$(python3 -c 'import json;print(json.dumps(json.load(open("/home/'$USER'/opm-agents/reviewer-mcp.json"))["mcpServers"]["opm-reviewer"]))')"
   ```

   Never add it to the workspace's `.mcp.json`: `arsnt doctor` fails if it is there. Without it you approve from a terminal instead (`arsnt review approve fluid 12`).
6) **First request.** In the workspace session, ask: "start a study FieldA\_WF: waterflood with 2 injectors, 20 years, quarterly reports". The `study` skill reads it back, starts the study and tells you which files to put in its inbox.

**What runs where**

| Session | Folder | Sees | Use it to |
| --- | --- | --- | --- |
| Workspace session | `~/opm-agents` | All agents and their servers; no reviewer tools | Ask for studies, builds, runs, matches |
| Your review session | `~/opm-review` (or a terminal) | The reviewer server only | List pending reviews, open QC reports, approve or reject, accept initial states and match proposals |
| Terminal | anywhere | `arsnt` CLI on the default workspace | Everything, without agents |

**Permissions.** The workspace's `.claude/settings.json` lets the agents run `arsnt` commands and use their MCP tools without asking each time. `arsnt clean` still asks you first. The reviewer server is never in the workspace: add it from `reviewer-mcp.json` to **your own** client only, and approving or rejecting needs you typing at an interactive terminal.
