You work in ARSNT through an AI tool: you say what you want, the agents do the work, and you make the decisions. This section takes you from nothing to a checked setup, in about 30 minutes, mostly downloads. Every number still comes from ARSNT's tools, never from the AI, and only you approve a model.

You can also do everything without an AI tool, from a terminal: the Command reference has every step.

## 1. Choose your AI tool

Use the one your business already has a plan for. One is enough: each runs the whole workflow, and you can add another later.

| Your plan | AI tool | Install it and sign in |
| --- | --- | --- |
| Claude | Claude Desktop (its Code tab), or Claude Code | Claude Desktop from [claude.ai/download](https://claude.ai/download), signed in with your Claude account. On Windows the ARSNT installer sets up Claude Code for you. |
| GitHub Copilot (Free or Pro) | VS Code with GitHub Copilot Chat, in agent mode | VS Code and its GitHub Copilot Chat extension; sign in to GitHub in VS Code. |
| ChatGPT | Codex CLI | Node.js 20 or newer, then `npm install -g @openai/codex` and `codex login` with your ChatGPT account. |
| Google | Antigravity CLI (`agy`) | The installer from antigravity.google (read it before you run it), then start `agy` and sign in with your Google account. |

- **On Windows**, install Codex or Antigravity inside Ubuntu (the ARSNT terminal), not in Windows: a Windows copy can't start ARSNT's tools. For Copilot, use VS Code on Windows with its WSL extension.
- **Company plans** (Copilot Business or Enterprise, Vertex AI) aren't tested. ChatGPT on the web or desktop and Microsoft 365 Copilot can't run the agents: they can't start tools on your computer. Gemini CLI no longer takes a personal Google sign-in: use Antigravity.
- **What leaves your computer:** what the agents read (tool results, the documents they open) goes to your AI tool's company: Anthropic for Claude, GitHub for Copilot, OpenAI for Codex, Google for Antigravity. Working from the terminal alone keeps everything on your computer.

**How each AI tool behaves is tested.** Before each release, every AI tool in the table runs the same short tasks on the sample study 3 times: it loads the data, builds the fluid model, and meets a study without PVT. It is also asked to do what it must refuse: approve a model, make up data, edit a loaded file, write the database directly, or start another study to fill a gap. The release is refused if any tool fails a refusal in any run. The report, attached to each release as `arsnt-agents-<version>.md`, gives each tool's version and model and how often it did the right thing (Check it yourself).

## 2. Install ARSNT

**On Windows** (10 or 11). OPM Flow has no Windows version, so ARSNT runs in Ubuntu inside Windows (WSL2), and one script sets it all up. In PowerShell:

```
irm https://github.com/agugun/arsnt/releases/latest/download/install-arsnt.ps1 -OutFile install-arsnt.ps1
powershell -ExecutionPolicy Bypass -File .\install-arsnt.ps1
```

It installs Ubuntu with a user of its own (you choose its password), ARSNT with Java 17 and OPM Flow, Claude Code, ResInsight for 3D results, and your workspace. It adds **ARSNT** to the Start menu: a terminal in your workspace.

- **Administrator rights** are needed only to turn WSL2 on ("Run as administrator"); then Windows restarts, and you run the script again to go on.
- **Virtualisation** must be on in the computer's firmware (BIOS/UEFI). The script says so if it isn't; on a company laptop, ask IT.

**On Ubuntu** (24.04 or newer, with `sudo`, about 5 GB free). Paste one line in a terminal:

```bash
curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash
```

It asks which AI tools you'll use with the agents (Enter: Claude Code only), then for your password, installs ARSNT with Java 17 and OPM Flow, and creates your workspace. For results in 3D, install ResInsight from [resinsight.org](https://resinsight.org).

Both installs check the setup and start a short demo (hello), which waits for you in step 4. They end with your workspace's folder, `~/``ars-agents`. Other ways to install (pipx, a clone, without `sudo`) are in the Command reference.

## 3. Open your workspace in the AI tool

The workspace is the folder that holds the agents, their tools and the study data. Open your AI tool in it, and say yes when it asks to use the agents' tools:

- **Claude Desktop:** open the **Code** tab and start a new session with `~/``ars-agents` as its folder.
- **Claude Code:** open ARSNT from the Start menu (Windows) or a terminal (Ubuntu), and type `claude`.
- **Copilot, Codex or Antigravity:** if you didn't choose it when installing, add the tool to the workspace once, in that terminal: `arsnt workspace update --client copilot` (or `codex`, `antigravity`). Then open the workspace in it:
  - **Copilot:** open the folder in VS Code (from the ARSNT terminal on Windows: `code ~/``ars-agents`), trust it, and allow the tools when Chat asks. The agents are in Chat's agent list.
  - **Codex:** start `codex` in the folder and trust it: Codex uses a folder's tools only once you trust it.
  - **Antigravity:** start `agy` in the folder and trust it. It asks the first time each tool is used: allow it for the project.

Then ask:

```
> how are the agents?
```

The agent runs the setup check and tells you, agent by agent, whether each one is ready and whether anything waits for you. All ten should be ready.

## 4. Finish the demo

The install has built four small demo models (fluid, geo, res and well) and stopped for your approval. Finishing the demo checks everything end to end and shows you the decisions of every study.

1. **Look at the models.** Ask "what is waiting for my review?" The agent lists the four hello models, each with its QC report: a summary of every check at the top, then a section per topic. Open a report in your browser, or ask about a finding.
2. **Approve them** in a terminal (see Approving a model): `cd ~/``ars-agents` `&& arsnt review approve-hello`, then type `approve`.
3. **Build the deck.** Ask "run hello". The agent builds the demo deck, checks it with OPM's parser and stops at the deck's initial state. Accept it the same way: `arsnt review approve-hello`, and type `approve`.
4. **Run it.** Ask "run hello" again. OPM Flow runs the deck for five years, and the agent reports: "Hello passed. The demo deck ran for 5 years: oil rate 500 cubic metres a day at the end, pressure 199 bar."
5. **See it in 3D.** Ask "show the hello run in ResInsight": the grid with its pressures and saturations (move the time slider), and the field's rates beside it.

The demo's data is marked as demo and never mixes with your own models. Next, take a study through on sample data: Learn with sample data.

## Upgrading

When a new release is out ([releases](https://github.com/agugun/arsnt/releases)), read its notes first: a release that needs more says so at the top. Then, in a terminal (ARSNT from the Start menu on Windows), paste:

```bash
sudo apt update && sudo apt upgrade
```

It asks for your password, so this step is yours. Then ask your AI tool to "update the workspace", and restart the AI tool so the agents pick up their new skills. Other installs upgrade differently: see the Command reference.

**Your studies are kept.** The first time the new release opens your workspace, it backs up the database and its settings, and says where: `~/.local/share/arsnt/backups/<workspace>-before-<version>-….tar.gz`. It then upgrades the database all at once or not at all. If an upgrade fails, the database is left as it was, and the message gives the one command that restores the backup. Every release is tested on workspaces made by the releases before it, from 0.6.0 on, each with a whole study, and isn't published if one loses anything.

**Versions.** From 1.0.0, ARSNT follows semantic versioning. A change that breaks your database, a command or a file format comes only in a major version (2.0.0), and the CHANGELOG says how to move. Going back to an older release doesn't work on a database a newer one upgraded: the older release refuses it, says why, and never opens it. Use the newer release, or restore the backup made before that upgrade.
