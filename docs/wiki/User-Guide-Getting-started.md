Start with Core and a workspace. To work without an AI account, follow the [<u>SPE1 terminal walkthrough</u>](https://github.com/agugun/arsnt#try-spe1). To inspect the same Study visually, open its arsnt.toml in Studio. For AI assistance, configure a supported client and check its proposed actions against the Study evidence.

For a first run, watch [<u>Setup and SPE1</u>](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#01), then [<u>Loading the deck</u>](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02). If you already have a deck and want to recover its inputs, choose [<u>Remaster</u>](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02b). Keep the recovered files separate until you decide to copy them into a Study inbox.

**How to use this guide**

New users should begin with Getting started and SPE1, then follow the guided Norne study. Engineers bringing their own data should continue with Working in a study and Building models. For engineering assumptions and acceptance criteria, consult the engineering notes within each model section and the verification guidance before the Command Reference. The Command Reference is intended for lookup rather than sequential reading.

## 1. Choose an AI tool (optional)

Skip client setup if you plan to work in the terminal or Studio without AI. For assistance, choose one client you have permission to use.

| Your plan | AI tool | Install it and sign in |
|----|----|----|
| Claude | Claude Desktop (its Code tab), or Claude Code | Claude Desktop from [<u>claude.ai/download</u>](https://claude.ai/download), signed in with your Claude account. On Windows the ARSNT installer sets up Claude Code for you. |
| ChatGPT | Codex CLI | Node.js 20 or newer, then `npm install -g @openai/codex` and `codex login` with your ChatGPT account. |
| Google | Antigravity CLI (`agy`) | The installer from antigravity.google (read it before you run it), then start `agy` and sign in with your Google account. |

- **On Windows**, install Codex CLI or Antigravity CLI inside the Ubuntu environment where you run ARSNT.

- **Company plans** can have different permissions and data policies. Confirm that your organization permits the client to access the workspace.

- **Data handling.** Core stores study records in SQLite and files at the configured paths. An AI client may send prompts, file contents and tool results to its provider. Check permissions before sharing data. Running Core directly does not require an AI client. Downloads and some HTML report resources may still use the network.

**AI client verification.** The [<u>1.2.0 report</u>](https://github.com/agugun/arsnt/releases/download/v1.2.0/arsnt-agents-1.2.0.md) records three trials per scenario for Claude Code, Codex CLI and Antigravity CLI on v1.1.1-127-g9752b37-dirty, a pre-tag build with uncommitted changes. The result applies to those scenarios and client versions. It does not establish that the release commit was tested. See the release asset `arsnt-agents-<version>.md` for the tested versions, models and results.

## 2. Install ARSNT

**On Windows** (10 or 11). OPM Flow has no Windows version, so ARSNT runs in Ubuntu inside Windows (WSL2), and one script sets it all up. In PowerShell, download the installer, inspect it with Get-Content and run it if you trust it.

`Invoke-WebRequest https://github.com/agugun/arsnt/releases/latest/download/install-arsnt.ps1 -OutFile install-arsnt.ps1`

`Get-Content .\install-arsnt.ps1`

`powershell -ExecutionPolicy Bypass -File .\install-arsnt.ps1`

It installs Ubuntu with a user of its own (you choose its password), ARSNT with Java 17 and OPM Flow, ResInsight for 3D results, and your workspace. Option 2 skips Claude Code installation. Open ARSNT from the Start menu for a terminal in your workspace.

- **Administrator rights** are needed only to turn WSL2 on ("Run as administrator"); then Windows restarts, and you run the script again to go on.

- **Virtualisation** must be on in the computer's firmware (BIOS/UEFI). The script says so if it isn't; on a company laptop, ask IT.

**On Ubuntu** (24.04 or newer, with `sudo`, about 5 GB free). Download the installer, inspect it with less and press q to exit. Run the last command if you trust the script.

`curl -fL https://github.com/agugun/arsnt/releases/latest/download/get.sh -o get.sh`

`less get.sh`

`bash get.sh`

Choose 1 for Claude Code, 2 for command line only, 3 for Codex CLI or 4 for Antigravity CLI. There is no default. Choose 2 alone. The installer asks for your password, installs ARSNT with Java 17 and OPM Flow, and creates the workspace. For results in 3D, install ResInsight from [<u>resinsight.org</u>](https://resinsight.org). The Ubuntu installer also asks whether to install Studio (y/N). Enter skips it. Set WITH_STUDIO=1 to include it or WITH_STUDIO=0 to skip it. On Windows, add -Studio to the PowerShell command to install Studio in WSL.

Both installs check the setup. They end with your workspace's folder, `~/ars-agents`. Other ways to install (pipx, a clone, without `sudo`) are in the Command reference.

## 3. Open your workspace

For option 2, run cd ~/ars-agents and then arsnt --help. You can use all terminal commands without an AI account. For AI-assisted work, open the workspace in your chosen client and review the tool permissions.

- **Claude Desktop:** open the **Code** tab and start a new session with `~/ars-agents` as its folder.

- **Claude Code:** open ARSNT from the Start menu (Windows) or a terminal (Ubuntu), and type `claude`.

- **Codex CLI or Antigravity CLI.** To add Codex to an existing workspace, run `arsnt workspace update --client codex`. For Antigravity, replace `codex` with `antigravity`. Then start the client in the workspace.

  - **Codex:** start `codex` in the folder and trust it: Codex uses a folder's tools only once you trust it.

  - **Antigravity:** start `agy` in the folder and trust it. It asks the first time each tool is used: allow it for the project.

Then ask:

`> how are the agents?`

The agent runs the setup check and tells you, agent by agent, whether each one is ready and whether anything waits for you. All ten should be ready.

## 4. Take SPE1 through

SPE1 is a small published problem. Taking it through shows you every step of a study and the decisions that are yours, in under a minute of machine time and with a 400 KB download.

1.  **Start the study** in a terminal: `cd ~/ars-agents && arsnt study init MyFirstStudy --sample spe1`. If its data isn't here yet, run the download command it gives, then this one again.

2.  **Build the models.** Ask "read the SPE1CASE1.DATA deck into MyFirstStudy, then build the models". Each model waits for you with a QC report: a summary of every check at the top, then a section per topic.

3.  **Approve them** in a terminal, with the command the agent gives you for each (see Approving a model), then say "approved". The res and well models start once the geo model is approved.

4.  **Build the deck.** Ask "build the deck". It stops at the deck's initial state: about 285 million STB of oil in place at 4,793 psia. Accept it in a terminal, the same way.

5.  **Run it.** Ask "run it". OPM Flow runs the ten years in seconds. Then ask "show the run in ResInsight" to see it in 3D.

Next, take a real field through, with its history to match: Learn with sample data.

## Upgrading

When a new release is out ([<u>releases</u>](https://github.com/agugun/arsnt/releases)), read its notes first: a release that needs more says so at the top. Then, in a terminal (ARSNT from the Start menu on Windows), paste:

`sudo apt update && sudo apt upgrade`

It asks for your password, so this step is yours. Then ask your AI tool to "update the workspace", and restart the AI tool so the agents pick up their new skills. Other installs upgrade differently: see the Command reference.

**Your studies are kept.** The first time the new release opens your workspace, it backs up the database and its settings, and says where: `~/.local/share/arsnt/backups/<workspace>-before-<version>-….tar.gz`. It then upgrades the database all at once or not at all. If an upgrade fails, the database is left as it was, and the message gives the one command that restores the backup. Every release is tested on workspaces made by the releases before it, from 0.6.0 on, each with a whole study, and isn't published if one loses anything.

**Versions.** Read the [<u>upgrade notes</u>](https://github.com/agugun/arsnt/blob/v1.2.0/CHANGELOG.md) before changing versions. Remove retired demo commands and skip flags from older launchers. If a newer release has upgraded your workspace database, use that release or restore a backup compatible with the older version.
