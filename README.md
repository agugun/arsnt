# ARSNT — A Reservoir Simulation ageNT

[![tests](https://github.com/agugun/arsnt/actions/workflows/tests.yml/badge.svg)](https://github.com/agugun/arsnt/actions/workflows/tests.yml)

ARSNT runs the reservoir simulation workflow, from raw field data to a validated, simulated and history-matched
model, on **free and open-source software and its own custom logic**, with **agentic AI as the integrator and
orchestrator** that joins them into one workflow. You make the engineering decisions.

Version 0.9.0: see [CHANGELOG.md](CHANGELOG.md).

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

- **Agents orchestrate, engines and code compute.** Agents run in [Claude Code](https://claude.com/claude-code) and
  reach the engines and the custom logic only through their own [MCP](https://modelcontextprotocol.io) tools. Every
  number comes from OPM, NeqSim or tested Python.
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
| **Needs** | Nothing beyond ARSNT: everything stays on your machine. | Claude Code and a Claude plan or API account; what the agents read goes to Anthropic. |

Either way, every number comes from the engines and ARSNT's code, only you approve a model, and both work on the
same database, so you can switch between them in the middle of a study. The
[User Guide](https://github.com/agugun/arsnt/wiki/User-Guide) shows each step both ways.

## Get started

On **Ubuntu 24.04 or newer**: the apt package, with Java 17 and OPM Flow.

```bash
curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash
arsnt workspace create ~/opm-agents      # the agents' workspace, checked end to end with a short demo
```

On **Windows 10 or 11**: ARSNT runs in Ubuntu under WSL2, set up by one script, with ResInsight for Windows and an
ARSNT entry in the Start menu. In PowerShell:

```powershell
irm https://github.com/agugun/arsnt/releases/latest/download/install-arsnt.ps1 -OutFile install-arsnt.ps1
powershell -ExecutionPolicy Bypass -File .\install-arsnt.ps1
```

Elsewhere, with Python 3.11+ and OPM Flow installed: `pipx install "arsnt[geo,opm]"`.

Then start Claude Code in the workspace and ask, for example, *"start a study FieldA_WF: waterflood with 2
injectors, 20 years"*. Upgrade later with `sudo apt update && sudo apt upgrade` (or `pipx upgrade arsnt`).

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

## License

ARSNT is free software under the [GNU General Public License v3.0 or later](LICENSE), the same terms as OPM. You
may use, change and share it; what you distribute that builds on it must be under the same license, with its source.

## Help, contributing and the roadmap

- **Questions** go to [Discussions](https://github.com/agugun/arsnt/discussions) (Q&A), **bugs** to an
  [issue](https://github.com/agugun/arsnt/issues/new/choose). ARSNT has one maintainer and help is best effort:
  [SUPPORT.md](SUPPORT.md).
- **Contributing:** every change starts as an agreed issue, then a branch and a pull request with its tests and
  CHANGELOG entry: [CONTRIBUTING.md](CONTRIBUTING.md). Everyone follows the [Code of Conduct](CODE_OF_CONDUCT.md).
- **Security problems** are reported privately: [SECURITY.md](SECURITY.md).
- **Where it's going:** [ROADMAP.md](ROADMAP.md), release by release.
