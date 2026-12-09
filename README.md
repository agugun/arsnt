# ARSNT — A Reservoir Simulation ageNT

[![tests](https://github.com/agugun/arsnt/actions/workflows/tests.yml/badge.svg)](https://github.com/agugun/arsnt/actions/workflows/tests.yml)

**For reservoir engineers:** ARSNT takes a simulation study from raw field data to a validated, simulated and
history-matched OPM Flow model. Your AI tool does the coordination, free and open-source software does the
engineering, and you approve every model before it's used.

On **Ubuntu 24.04 or newer**:

```bash
curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash
```

On **Windows 10 or 11**, in PowerShell:

```powershell
irm https://github.com/agugun/arsnt/releases/latest/download/install-arsnt.ps1 -OutFile install-arsnt.ps1
powershell -ExecutionPolicy Bypass -File .\install-arsnt.ps1
```

Then [get started](#get-started) with the sample study.

Version 0.9.0: see [CHANGELOG.md](CHANGELOG.md).

<!-- The videos (#250): the main one (a whole study with an AI agent, docs/launch/demo-video.md) goes here; drag
     its .mp4 into this line in GitHub's editor, which uploads it and writes its link. The others (the install, each
     AI tool's setup, a whole study in the terminal) go in Get started. -->

| You review each model in a workbench… | …with its QC report |
| --- | --- |
| [![The review workbench: a geo model's porosity section through a well, with the gas-oil and oil-water contacts, and the comment panel](docs/assets/review-workbench.png)](docs/assets/review-workbench.png) | [![A fluid model's QC report: the tuning checks against their tolerances, two outside, then every finding, worst first](docs/assets/qc-report.png)](docs/assets/qc-report.png) |
<!-- The ResInsight screenshot (#148): docs/assets/resinsight.png, a third column "…and see the results in ResInsight". -->

ARSNT runs the reservoir simulation workflow on **free and open-source software and its own custom logic**, with
**agentic AI as the integrator and orchestrator** that joins them into one workflow. You make the engineering
decisions.

## Objective

A simulation study needs many tools that were never built to work together, and most of its effort is the
coordination between them: finding what data is missing, reformatting tables, handing results from one step to the
next, rebuilding a model after a review comment, re-running QC and writing down why. ARSNT splits the work in three:

- **Free and open-source software does the engineering.** [OPM Flow](https://opm-project.org) simulates and the OPM
  parser checks decks, [NeqSim](https://equinor.github.io/neqsim/) does the fluid (PVT) work, lasio and GSTools build
  the geological model, Jupyter and Plotly make the QC reports, and [ResInsight](https://resinsight.org) shows the
  results. No commercial licence is needed.
- **Custom logic fills the gaps between them.** ARSNT's own Python does what no single tool does: the corner-point
  grid, the deck builder and importer, the validators and QC checks, history matching, the study database and its
  approval rules.
- **Agentic AI integrates and orchestrates.** Agents read messy field data, decide which step and which tool come
  next, call the tools, hand the results along, and explain what they find. They never compute a number themselves.

So a study is:

- **Traceable.** Every model version has its QC report and the reason for each change. Every deck names the exact
  model versions it uses, and every write and decision is in an audit log.
- **Repeatable.** The same steps run the same way from one study to the next.
- **Yours to decide.** No model reaches a deck, and no history-match change reaches a model, until you approve it.

## What it does

For each **study**, one simulation activity with a goal, ten agents work in order:

| Step | Agent |
| --- | --- |
| Load the field data and say what is missing | data manager |
| Build the fluid, geo, reservoir-engineering and well models | fluid, geo, res and well modelers |
| Join the approved models into one validated deck | deck builder (or the deck importer, from an existing deck) |
| Run it, watch it, compare runs | run agent |
| Match the history and propose model changes | history matcher |
| Show the results in ResInsight | results viewer |

Scope: black-oil models (oil, gas, water) in OPM Flow, corner-point grids from well tops and logs, analytical
aquifers, history matching, and existing OPM or Eclipse black-oil decks as a starting point.

## How it works

- **Agents orchestrate, engines and code compute.** Agents run in your AI tool
  ([Claude Code](https://claude.com/claude-code), GitHub Copilot in VS Code, Codex CLI or Antigravity CLI) and reach
  the engines and the custom logic only through their own [MCP](https://modelcontextprotocol.io) tools. Every number
  comes from OPM, NeqSim or tested Python.
- **One database.** All work lands in one SQLite database and file store; agents never talk to each other.
- **You approve.** Approvals go through a reviewer session only you have; the database refuses an approval from an
  agent.
- **No agent required.** Every step also has an `arsnt` command, so the whole workflow runs from a terminal.

## Two ways to work

Every step runs from the terminal alone. Claude adds the reading, writing and judgement around the steps.

| | In the terminal | With Claude |
| --- | --- | --- |
| **Inputs** | You type lab reports into the templates and write the specs (`geo.json`, `res.json`, the deck's). | The agents write the specs from what you describe and say what data is missing. |
| **QC and review** | You read the QC reports; your comments wait until you act on them. | The modelers investigate their QC findings, answer your comments, preview a change and propose it. |
| **History matching** | You choose the parameters, ranges and cases. | The history matcher runs the sensitivities, reads them and proposes a match. |
| **The study** | You hand each task to the next step (`arsnt study task`). | The agents work through the tasks and ask each other for missing data. |
| **Needs** | Nothing beyond ARSNT: everything stays on your machine. | An AI tool: Claude Code (a Claude plan or API account), or GitHub Copilot, Codex CLI or Antigravity CLI. What the agents read goes to that tool's provider. |

Either way, every number comes from the engines and ARSNT's code, only you approve a model, and both work on the
same database, so you can switch between them in the middle of a study. The
[User Guide](https://github.com/agugun/arsnt/wiki/User-Guide) shows each step both ways.

## Your data

- **ARSNT sends nothing anywhere.** Its database, file store, MCP servers and review workbench are on your
  machine; the workbench listens on `127.0.0.1` only. ARSNT connects out only when you ask it to: to download the
  sample data from its sources (`arsnt samples fetch`; Volve through your own Databricks login) and to upgrade
  itself.
- **An AI tool sees what its agents read.** With Claude Code, GitHub Copilot, Codex CLI or Antigravity CLI, the
  tool results and documents an agent reads go to that tool's provider (Anthropic, GitHub/Microsoft, OpenAI or
  Google), under your plan's terms. Check your company's AI policy before you give an agent confidential data.
- **For confidential data, work in the terminal.** Every step has an `arsnt` command, and the terminal needs no AI
  tool: nothing leaves your machine.
- QC reports exported as HTML load display scripts (MathJax, require.js) from a public CDN when you open them. No
  data is sent, but offline they don't display fully.

## Can you trust the numbers?

Every number comes from OPM Flow, NeqSim or ARSNT's tested Python, never from the AI. To check ARSNT on your own
machine, run its test cases on the public sample data:

```bash
arsnt samples fetch all --derive
arsnt verify all
```

It compares each result with a reference, within a stated tolerance and the reason for it, and writes a report
naming your versions of ARSNT, OPM Flow, NeqSim, Python and the OS. Each release's own report is attached to the
release. [Test Cases](https://github.com/agugun/arsnt/wiki/Test-Cases) describes each case, what it found and its
references, including Norne run in OPM Flow against the commercial simulator's results.

**ARSNT supports engineering work; it doesn't replace engineering judgement.** A qualified engineer should check its
results before they are used for a decision. It comes with no warranty (sections 15 and 16 of the GPL).

## What it costs

ARSNT and the engines it runs (OPM Flow, NeqSim, ResInsight) are free and open source. The only cost is the AI tool,
if you use one: a Claude plan or API account, or your company's Copilot, ChatGPT or Google plan. The terminal needs
none.

## Get started

On **Ubuntu 24.04 or newer**: the apt package, with Java 17 and OPM Flow.

```bash
curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash
```

It also makes the agents' workspace, `~/ars-agents`, and checks it end to end with a short demo.

On **Windows 10 or 11**: ARSNT runs in Ubuntu under WSL2, set up by one script, with ResInsight for Windows and an
ARSNT entry in the Start menu. In PowerShell:

```powershell
irm https://github.com/agugun/arsnt/releases/latest/download/install-arsnt.ps1 -OutFile install-arsnt.ps1
powershell -ExecutionPolicy Bypass -File .\install-arsnt.ps1
```

Elsewhere, with Python 3.11+ and OPM Flow installed: `pipx install "arsnt[geo,opm]"`.

Then open your AI tool (Claude Code, GitHub Copilot in VS Code, Codex CLI or Antigravity CLI) in the workspace and
ask *"start the SPE1 sample study"*: a published problem taken from its deck to an OPM Flow run in under a minute of
machine time, with you deciding each step (`arsnt samples studies` lists the others). Then *"start the Norne sample
study"*: a real North Sea field rebuilt from its open deck, run in Flow and matched against its history. For your own
field, ask for example *"start a study FieldA_WF: waterflood with 2 injectors, 20 years"* and put its data in the
study's inbox. Upgrade later with `sudo apt update && sudo apt upgrade` (or `pipx upgrade arsnt`).

**Upgrades keep your studies.** The first time a new release opens your workspace's database, it backs it up and
says where (`~/.local/share/arsnt/backups`), then upgrades it all at once or not at all. Every release is tested on
workspaces made by the releases before it, from 0.6.0 on, and isn't published if one loses anything. From 1.0.0,
ARSNT follows [semantic versioning](https://semver.org): a change that breaks your database, a command or a file
format comes only in a major version (2.0.0), and its CHANGELOG says how to move. A database a newer release
upgraded is refused by an older one, never opened.

## Documentation

In the [wiki](https://github.com/agugun/arsnt/wiki), for the latest release:

- **[User Guide](https://github.com/agugun/arsnt/wiki/User-Guide)**: for the reservoir engineer. What ARSNT
  does, installing and checking it, and working through a study in Claude and from the terminal, with every command.
- **[Developer Guide](https://github.com/agugun/arsnt/wiki/Developer-Guide)**: for developing and running it.
  Architecture, development setup, tests, releases, installation details, monitoring and troubleshooting.
- [CHANGELOG.md](CHANGELOG.md): what changed in each release. [docs/releasing.md](docs/releasing.md): making a
  release.

## License and credits

ARSNT is free software under the [GNU General Public License v3.0 or later](LICENSE), the same terms as OPM. You
may use, change and share it; what you distribute that builds on it must be under the same license, with its source.

It is built on open-source software only: [OPM](https://opm-project.org) Flow and opm-common (GPL-3.0),
[NeqSim](https://equinor.github.io/neqsim/) (Apache-2.0), [ResInsight](https://resinsight.org) (GPL-3.0), lasio
(MIT), GSTools and segyio (LGPL-3.0), and numpy, scipy, pandas, Jupyter, Plotly and the MCP SDK (BSD, MIT or
Apache-2.0). NeqSim runs on OpenJDK (GPL-2.0 with the Classpath exception).

The sample data is open data with clear terms, downloaded from its sources (Volve: from Equinor's share on
Databricks, with your own login), never redistributed by ARSNT, and each set keeps its own terms
(`arsnt samples list -v` shows each one's licence and credit). `arsnt samples cases build` makes each test case's
input into a folder you can copy into a study's inbox to get the same result; its README and MANIFEST.csv say where
each file comes from, and which are reverse-engineered from a deck rather than measured.

| Data | Licence | Credit |
| --- | --- | --- |
| SPE1, SPE3, SPE9, SPE10 Model 2 and Norne decks ([opm-tests](https://github.com/OPM/opm-tests)) | ODbL (SPE10's properties: public domain) | OPM, the Open Porous Media initiative; SPE10: Christie and Blunt, SPE 72469 |
| Volve's deck and raw data (from Equinor's share on Databricks, with your own login) | Equinor Open Data Licence (based on CC BY 4.0): credit required, may not be sold | Equinor and the former Volve licence partners (ExxonMobil Exploration & Production Norway AS, Bayerngas Norge AS) |

Eclipse and Petrel are trademarks of SLB, named only to say which files ARSNT reads and writes. ARSNT is not
affiliated with SLB, Equinor or the OPM initiative.

## Help, contributing and the roadmap

- **Questions** go to [Discussions](https://github.com/agugun/arsnt/discussions) (Q&A), **bugs** to an
  [issue](https://github.com/agugun/arsnt/issues/new/choose). ARSNT has one maintainer and help is best effort:
  [SUPPORT.md](SUPPORT.md).
- **Contributing:** every change starts as an agreed issue, then a branch and a pull request with its tests and
  CHANGELOG entry: [CONTRIBUTING.md](CONTRIBUTING.md). Everyone follows the [Code of Conduct](CODE_OF_CONDUCT.md).
- **Security problems** are reported privately: [SECURITY.md](SECURITY.md).
- **Where it's going:** [ROADMAP.md](ROADMAP.md), release by release.
