## Prerequisites and system requirements

Check these before you install. You don't install OPM Flow, Java or the Python packages yourself: `get.sh` does that.

| You need | Check | Notes |
| --- | --- | --- |
| Ubuntu 24.04 or newer with `sudo` | `lsb_release -d` | Without sudo: the pipx install (below), on a machine that has Java 17 and Flow |
| Python 3.11 or newer | `/usr/bin/python3 --version` | Only for the pipx or clone install; the apt package brings its own Python |
| About 5 GB free disk | `df -h ~` | Norne runs and HM variants need more; see `[hm] min_free_disk_mb` |
| A Claude account for Claude Code, or a personal plan for another AI tool (see AI tools) |  | Only for the agents; the CLI works without it |

## Step by step

Four steps on an Ubuntu laptop (24.04 or newer; 22.04 isn't supported, as the OPM PPA no longer builds OPM Flow for it), about 25 minutes, mostly downloads.

1. **Install.** In a terminal:

   ```bash
   curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash
   ```

   It adds ARSNT's signed apt repository and the OPM PPA, then installs the `arsnt` package (ARSNT with its own Python, in `/opt/arsnt`), Java 17 and OPM Flow; it asks for your password for `sudo`. ResInsight and the sample data are separate steps: ResInsight from [resinsight.org](https://resinsight.org), the data with `arsnt samples fetch` (Learn with sample data). For the clone install of earlier releases (developers), `INSTALL=clone` before `bash`. It ends with:

   ```plain
   ok   the ARSNT apt source: https://github.com/agugun/arsnt/releases/latest/download/
   ok   the OPM PPA (OPM Flow)
   ok   arsnt 0.7.0 in /opt/arsnt
   
   Installed. Next:
     arsnt workspace create ~/opm-agents        # the agents' workspace (a new one)
     arsnt workspace update                     # or: refresh the current one after an upgrade
   Upgrade later with: sudo apt update && sudo apt upgrade
   ```
2. **Create your workspace.** It checks itself and runs a short demo (hello), which stops for your approval:

   ```bash
   arsnt workspace create ~/opm-agents
   ```

   It ends with:

   ```plain
   The four hello models wait for your review. Approve them yourself (you type 'approve'), then run hello again;
   it stops once more at the deck's initial state, which you accept the same way before hello runs it:
     cd ~/opm-agents && arsnt review approve-hello && arsnt hello      # models approved; the deck initialises
     arsnt review approve-hello && arsnt hello                 # initial state accepted; the deck runs
   ```

   Run those two lines, typing `approve` each time.

   It also adds the workspace and its busiest folders as variables to your shell's startup file (`~/.bashrc`, or `~/.zshrc` for zsh), so commands stay short in a new terminal: `cd $OPWS_RUNS`, `ls $OPWS_QC`.

   | Variable | Folder |
   | --- | --- |
   | `$OPWS` | the workspace (`~/opm-agents`) |
   | `$OPWS_FILES` | its file store, `$OPWS/data/files` |
   | `$OPWS_INBOX` | `$OPWS_FILES/inbox`: files for the data manager |
   | `$OPWS_STUDIES` | `$OPWS_FILES/studies`: one folder per study, its inbox inside |
   | `$OPWS_QC` | `$OPWS_FILES/qc`: the QC reports |
   | `$OPWS_RUNS` | `$OPWS_FILES/runs`: the simulation runs |
   | `$OPWS_DECKS` | `$OPWS_FILES/decks`: the built decks |

   The others follow `$OPWS`, so changing that one line moves them all. An OPWS already pointing elsewhere is left as it is, and `--no-opws` skips this. `arsnt workspace update` adds the variables to an existing workspace.
3. **Open the workspace in Claude.** Claude loads the agents from the folder. Say yes when it asks to use the agents' servers.

   **In Claude** (the desktop app)

   Open the **Code** tab and start a new session with `~/opm-agents` as its folder.

   **In the terminal**

   ```
   cd ~/opm-agents && claude
   ```
4. **Check the agents.**

   **In Claude**

   ```
   > how are the agents?
   ```

   Claude runs the doctor check and tells you, agent by agent, whether each one is ready and whether anything waits for you. All ten should be ready.

   **In the terminal**

   ```
   arsnt doctor
   ```

   It shows the same and ends with `All agents are ready.`

**Or with pipx**, if you'd rather install the parts yourself (from 0.7.0). ARSNT comes from PyPI, with no clone to look after; Java 17 and OPM Flow stay system packages, and ResInsight and the open test decks are separate steps (`arsnt samples fetch`):

```bash
sudo apt install openjdk-17-jre-headless pipx
sudo add-apt-repository ppa:opm/ppa && sudo apt install libopm-simulators-bin
pipx install "arsnt[geo,opm]"     # or: uv tool install "arsnt[geo,opm]"
arsnt doctor                       # says what's missing, and how to install it
```

Then create your workspace (step 2). `pipx upgrade arsnt` upgrades it, then `arsnt workspace update` refreshes the workspace.

**Upgrading.** When a new release is out ([releases](https://github.com/agugun/arsnt/releases)), read its notes first: a release that needs more than this says so at the top. Then, from any folder:

Installed with apt (0.7.0 on), upgrade with apt, then refresh the workspace:

```bash
sudo apt update && sudo apt upgrade
arsnt workspace update
```

From a clone install of 0.6 to the apt package (0.7.1 on): run `get.sh` (step 1). It replaces 0.6's `arsnt` launcher in `~/.local/bin`, which knows only clone installs, and, while your user install is still the clone, ends with the line that switches it:

```bash
arsnt mode set user-dir /opt/arsnt && arsnt mode user
```

Then restart Claude Code in the workspace; the old `~/arsnt` folder can be deleted once `arsnt mode` shows `/opt/arsnt`.

A clone install (before 0.7.0, or `INSTALL=clone`):

```bash
~/arsnt/tools/upgrade.sh
```

It moves `~/arsnt` to the newest release, installs what it needs, and refreshes the current workspace's agents, skills and rules. Your config, database and data are kept. It ends with:

```plain
from: arsnt <old version> (release v<old version>)
to:   arsnt <new version> (release v<new version>)
...
Workspace updated: /home/<you>/opm-agents (agents, skills, MCP servers, CLAUDE.md; arsnt.toml and the data kept).
Restart Claude Code in it so the agents pick up the new skills and tools.
Read what changed in /home/<you>/arsnt/CHANGELOG.md (some releases need a fresh database), and restart Claude Code in the workspace.
```

Restart Claude Code in the workspace. If the doctor warns that a server is "not approved", Claude Code asks for it at the next start: answer yes. Or add its name to `enabledMcpjsonServers` in `~/opm-agents/.claude/settings.local.json`. `arsnt --version` says which release you are on.

**From 0.3.** Before 0.4 the command was `opmagent`, and the install was a clone (`~/repo/arsnt`). In that folder run `CHANNEL=release tools/upgrade.sh` once: it moves the clone to the latest release and your workspace to the new names (`opmagent.toml` becomes `arsnt.toml`). The database is kept. `opmagent` still works for now, with a note.

**Starting over.** To reset to a fresh workspace, move the old one aside and create it again:

```bash
mv ~/opm-agents ~/opm-agents.old
arsnt workspace create ~/opm-agents
```

The old folder keeps its database and data until you delete it with `rm -rf ~/opm-agents.old`. The default workspace link (`~/.config/arsnt/arsnt.toml`) points to the path, so the new workspace is the default again. After an upgrade you don't need this: `~/arsnt/tools/upgrade.sh` refreshes the agents and keeps your data.

**More than one workspace.** Create another with `arsnt workspace create <folder>`; the current one stays current. `arsnt workspace switch <folder>` makes another one current (the default workspace and `$OPWS` point to it; open a new terminal afterwards), and `arsnt workspace show` says which one is. `arsnt workspace list` lists them all, and `arsnt workspace remove <folder> --delete` deletes one you no longer need (never the current one).

## On Windows

OPM Flow has no Windows build, so on Windows ARSNT runs in Ubuntu 24.04 under **WSL2** (the Windows Subsystem for Linux, part of Windows 10 and 11). Inside it, ARSNT installs and works as on Ubuntu; your Windows files and ResInsight stay on the Windows side. One script sets it all up. In PowerShell:

```
irm https://github.com/agugun/arsnt/releases/latest/download/install-arsnt.ps1 -OutFile install-arsnt.ps1
powershell -ExecutionPolicy Bypass -File .\install-arsnt.ps1
```

It turns on WSL2 if it isn't on, installs Ubuntu 24.04 with a Linux user (you choose its password, which `sudo` asks for), ARSNT with Java 17 and OPM Flow, Claude Code, ResInsight for Windows (in `%LOCALAPPDATA%\Programs\ResInsight`) and the workspace (`~/opm-agents` in Ubuntu), checked by `arsnt doctor` and `hello`. It adds **ARSNT** to the Start menu: a terminal in the workspace, where you start Claude Code with `claude`. Run the script again at any time: it skips what is done and repairs the rest.

- **Administrator rights** are needed only to turn WSL2 on ("Run as administrator"); then Windows restarts, and you run the script again to go on.
- **Virtualisation** must be on in the computer's firmware (BIOS/UEFI: Intel VT-x or AMD-V). The script says so if it isn't; on a company laptop, ask IT, as for a WSL policy that blocks it.
- **Your Windows files** are in Ubuntu under `/mnt/c`: `C:\Users\me\Exports` is `/mnt/c/Users/me/Exports`. The agents take either form of a path.
- **The workspace** is in Explorer under `\\wsl.localhost\Ubuntu-24.04\home\<user>\opm-agents`.
- **Results** open in ResInsight for Windows: `arsnt results open` (or asking the results viewer) starts it on the run.
- **Upgrading**: in the ARSNT terminal, `sudo apt update && sudo apt upgrade`, as on Ubuntu.

Next, check the installation with the hello demo below. You start a study on your own data later, in Working in a study.

Requirements, options, what goes where and the reviewer setup are in Installation details, in the [Developer Guide](Developer-Guide).

## Check the installation: hello

Run `hello` right after the four steps above to check that everything works end to end: it builds default fluid, geo, res and well models, asks you to approve them once, and produces a runnable demo deck.

1. **Start hello** in the workspace session.

   **In Claude**

   ```
   > /hello
   ```

   It builds the four demo models, then stops for your approval:

   ```plain
   [pass] fluid model (NeqSim): HELLO_FLUID v1, Psat 132 bar
   [pass] geo model: HELLO_GEO v1
   [pass] res model: HELLO_RES v1
   [pass] well model: HELLO_WELLS v1
   [wait] your approval: waiting for fluid HELLO_FLUID v1, geo HELLO_GEO v1, res HELLO_RES v1, well HELLO_WELLS v1
   The four hello models are waiting for your review. Say approve hello, or run: arsnt review approve-hello. Then run hello again.
   ```

   **In the terminal**

   ```
   cd ~/opm-agents && arsnt hello
   ```

   It prints the same.
2. **Review the four models** in your review session, before you approve them. Each has a QC report: a summary of every check (pass, warn, fail) at the top, then a section per topic. You can comment as you go.

   **In Claude** (your review session)

   ```
   > what is waiting for my review? show me the QC summary of each hello model
   ```

   > Four hello models wait for your review: HELLO\_FLUID v1, HELLO\_GEO v1, HELLO\_RES v1 and HELLO\_WELLS v1. Each QC report opens with its findings; open one to read it, or ask me about a finding.

   ```
   > comment on HELLO_GEO v1: why 5 layers?
   ```

   > Comment 1 added to geo HELLO\_GEO v1.

   **In the terminal**

   ```
   $ arsnt review list
   4 waiting: fluid HELLO_FLUID version 1; geo HELLO_GEO version 1; res HELLO_RES version 1; well HELLO_WELLS version 1.
     fluid id=1    HELLO_FLUID v1  report: ~/opm-agents/data/files/qc/fluid_HELLO_FLUID_v1/fluid_qc.html
     geo   id=1    HELLO_GEO v1  report: ~/opm-agents/data/files/qc/geo_HELLO_GEO_v1.html
     res   id=1    HELLO_RES v1  report: ~/opm-agents/data/files/qc/res_HELLO_RES_v1/res_qc.html
     well  id=1    HELLO_WELLS v1  report: ~/opm-agents/data/files/qc/well_HELLO_WELLS_v1.html
   
   $ arsnt review comment geo 1 "why 5 layers?" --severity question
   Comment 1 added to geo HELLO_GEO v1.
   ```

   Open a report in your browser, or a model in the review workbench, which starts on its QC report and takes comments too: `arsnt review open geo 1`. Hello's models are fixed demos, so no modeler answers a comment here; in a study the modeler answers in its next version. What to check is in Reviewing a model.
3. **Approve the four models** in your **review session**: the one with the reviewer server, outside the workspace (see Setting up Claude Code, step 5, in the [Developer Guide](Developer-Guide)). The workspace session can't approve: its agents have no reviewer tools.

   **In Claude**

   ```
   > what is waiting for my review?
   > approve the four hello models
   ```

   Claude lists the four hello models with their QC reports (open them if you want), then Claude Code asks you to allow each approval; say yes.

   **In the terminal**

   ```bash
   arsnt review approve-hello
   ```

   ```plain
   approve: fluid HELLO_FLUID v1 (QC report 2026-11-24 18:45:23, ~/opm-agents/data/files/qc/fluid_HELLO_FLUID_v1.html)
   approve: geo HELLO_GEO v1 (QC report 2026-11-24 18:45:23, ~/opm-agents/data/files/qc/geo_HELLO_GEO_v1.html)
   approve: res HELLO_RES v1 (QC report 2026-11-24 18:45:27, ~/opm-agents/data/files/qc/res_HELLO_RES_v1.html)
   approve: well HELLO_WELLS v1 (QC report 2026-11-24 18:45:27, ~/opm-agents/data/files/qc/well_HELLO_WELLS_v1.html)
   Type 'approve' to confirm: approve
   ```

   In the terminal you type `approve` yourself; the command refuses to run without a person at the keyboard.
4. **Run hello.**

   **In Claude**

   ```
   > run hello                                (workspace session)
   > accept the hello deck's initial state    (review session; allow the call)
   > run hello                                (workspace session)
   ```

   The first run builds the HELLO deck, checks it with the OPM parser and stops at the deck's initial state. Once you accept it, the last run runs the deck in OPM Flow for five years and reports the result.

   **In the terminal**

   ```bash
   arsnt hello                   # builds the deck, stops at its initial state
   arsnt review approve-hello    # type approve to accept the initial state
   arsnt hello                   # runs the deck for five years
   ```

   The last run prints:

   ```plain
   [pass] fluid model (NeqSim): HELLO_FLUID v1, Psat 132 bar
   [pass] geo model: HELLO_GEO v1
   [pass] res model: HELLO_RES v1
   [pass] well model: HELLO_WELLS v1
   [pass] your approval: all four demo models approved
   [pass] deck build + OPM parse: ~/opm-agents/data/files/decks/HELLO/HELLO.DATA
   [pass] initial state: accepted
   [pass] OPM Flow run: flow, 2.0 s; after 5 years FOPR 500 sm3/d, FPR 199 bar, water cut 0%
   Hello passed. The demo deck ran for 5 years: oil rate 500 cubic metres a day at the end, pressure 199 bar.
   ```
5. **Look at the result** in ResInsight: the grid with its pressures and saturations over the five years (move the time slider), and the summary vectors beside it (FOPR, FPR, FWCT) for plots.

   **In Claude**

   ```
   > show the hello run in ResInsight
   ```

   > Opening the hello run in ResInsight: HELLO.EGRID, with its summary vectors. Pick PRESSURE or SWAT under Cell Result and move the time slider; FOPR, FWCT and FPR are under Summary Cases.

   **In the terminal**

   ```
   $ arsnt results open --case $OPWS_RUNS/HELLO_deck1
   Opening case ~/opm-agents/data/files/runs/HELLO_deck1 in ResInsight: HELLO.EGRID, with its summary vectors.
   ```

   Hello's run isn't a study run, so you open it by its folder (`--case`), not with `--run`. ResInsight needs a desktop; `--dry-run` prints the command instead.

**Good to know**

- Hello data is tagged as demo and can never be mixed with real models in a deck.
