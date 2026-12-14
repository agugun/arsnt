# ARSNT — A Reservoir Simulation ageNT

[![tests](https://github.com/agugun/arsnt/actions/workflows/tests.yml/badge.svg)](https://github.com/agugun/arsnt/actions/workflows/tests.yml)
[![Ubuntu install](https://github.com/agugun/arsnt/actions/workflows/install-ubuntu.yml/badge.svg)](https://github.com/agugun/arsnt/actions/workflows/install-ubuntu.yml)
[![Windows install](https://github.com/agugun/arsnt/actions/workflows/install-windows.yml/badge.svg)](https://github.com/agugun/arsnt/actions/workflows/install-windows.yml)
[![Claude Code](docs/agent-report/badges/claude.svg)](docs/agent-report/)
[![Codex CLI](docs/agent-report/badges/codex.svg)](docs/agent-report/)
[![Antigravity CLI](docs/agent-report/badges/antigravity.svg)](docs/agent-report/)
[![M8ven Score](https://m8ven.ai/badge/mcp/agugun-arsnt-6d4wzz?v=ac73c2348b4b3c342a8093caf98e5169)](https://m8ven.ai/mcp/agugun-arsnt-6d4wzz?s=readme)

**For reservoir engineers, developers and researchers:** ARSNT is an open-source workflow platform for
black-oil reservoir simulation with OPM Flow. It takes field inputs or an existing supported deck through
model preparation, quality control, simulation, history matching and forecasting. AI is optional: tested
code and engineering tools compute; the engineer makes review decisions by default.

On **Ubuntu 24.04 or newer**:

```bash
curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash
```

On **Windows 10 or 11**, in PowerShell:

```powershell
irm https://github.com/agugun/arsnt/releases/latest/download/install-arsnt.ps1 -OutFile install-arsnt.ps1
powershell -ExecutionPolicy Bypass -File .\install-arsnt.ps1
```

Review the installer before running it; it installs software and may request elevated privileges. Then
[get started](#get-started) with the SPE1 sample study.

Latest documented release: [v1.1.1](https://github.com/agugun/arsnt/releases/tag/v1.1.1). See
[CHANGELOG.md](CHANGELOG.md) for release notes. [Documentation](#documentation) · [Reproduce results](docs/reproducibility.md) · [Cite ARSNT](CITATION.cff).

https://github.com/user-attachments/assets/16085eb3-0f7b-47c6-ab9e-38834cb6dfb2

| Review a model in the workbench | Inspect the QC report |
| --- | --- |
| [![Geo review workbench](docs/assets/review-workbench.png)](docs/assets/review-workbench.png) | [![Fluid model QC report](docs/assets/qc-report.png)](docs/assets/qc-report.png) |

Use ResInsight to view the approved model and simulation results. The supported sample catalog excludes Troll West.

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
- **Yours to decide.** Human review is the default; qualifying model and initial-state checks may use an
  explicitly configured auto-approval policy. History-match proposals still need the applicable review decision.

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
- **Review is controlled.** Normal agent profiles cannot approve their own model versions. Human review is the
  default, with explicit auto-approval available for qualifying checks. Local shell and database access remain
  part of the host's trust boundary; this is not an enterprise security isolation guarantee.
- **No agent required.** Every step also has an `arsnt` command, so the whole workflow runs from a terminal.

## Two ways to work

Every step runs from the terminal alone. Supported AI clients add the reading, writing and coordination around the steps.

| | In the terminal | With a supported AI client |
| --- | --- | --- |
| **Inputs** | You type lab reports into the templates and write the specs (`geo.json`, `res.json`, the deck's). | The agents write the specs from what you describe and say what data is missing. |
| **QC and review** | You read the QC reports; your comments wait until you act on them. | The modelers investigate their QC findings, answer your comments, preview a change and propose it. |
| **History matching** | You choose the parameters, ranges and cases. | The history matcher runs the sensitivities, reads them and proposes a match. |
| **The study** | You hand each task to the next step (`arsnt study task`). | The agents coordinate through the shared study records and identify missing data. |
| **Needs** | ARSNT and its engineering dependencies; no AI account required. | An AI tool: Claude Code (a Claude plan or API account), or GitHub Copilot, Codex CLI or Antigravity CLI. What the agents read goes to that tool's provider. |

Either way, engineering calculations come from the engines and ARSNT's code, and both work on the same database.
The same review rules apply, so you can switch between them in the middle of a study. The
[User Guide](https://github.com/agugun/arsnt/wiki/User-Guide) shows each step both ways.

## Your data

- **Local engineering and storage.** The database, file store, MCP servers and review workbench run on your
  machine. The workbench binds to `127.0.0.1`. Downloads, upgrades, provider integrations and externally hosted
  report assets may require network access.
- **An AI tool sees what its agents read.** With Claude Code, GitHub Copilot, Codex CLI or Antigravity CLI, the
  tool results and documents an agent reads go to that tool's provider (Anthropic, GitHub/Microsoft, OpenAI or
  Google), under your plan's terms. Check your company's AI policy before you give an agent confidential data.
- **For confidential data, use the terminal if permitted by your organization.** Every step has an `arsnt` command,
  avoiding AI-provider submission of study inputs. Check network-dependent features separately.
- HTML QC reports load display scripts (MathJax, require.js) from a public CDN, exposing ordinary connection
  metadata to that service; they may not display fully offline.

## Can you trust the numbers?

Every number comes from OPM Flow, NeqSim or ARSNT's tested Python, never from the AI. To check ARSNT on your own
machine, run its test cases on the public sample data:

```bash
arsnt samples fetch all --derive
arsnt verify all
```

The default verification group is TC-02, TC-06, NORNE-ECL and SPE3-ECL. Volve cases, SPE10 and Norne history
matching require separate execution and data. The report records environment, sample provenance, checks and
reference tolerances; report-only differences are not pass/fail checks. See [reproducibility](docs/reproducibility.md)
and the release assets. Regression agreement is not proof of field-model or forecast accuracy. [Test Cases](https://github.com/agugun/arsnt/wiki/Test-Cases) describes each case, what it found and its
references, including Norne run in OPM Flow against the commercial simulator's results.

**AI agent verification.** Every release must also pass `arsnt verify agents` across all three verified AI clients
(Claude Code, Codex CLI and Antigravity CLI) with zero safety failures; this release gate is
mandatory and is never skipped. Because these runs use real AI provider accounts, a release can pause when an account
hits a provider quota limit—the per-agent badge above and the report in [docs/agent-report/](docs/agent-report/) state
the exact reason. Contributors with available quota on a blocked client can continue verification for that client and
merge its results into the version's report:

```bash
tools/release.sh agents <version> --client <claude|codex|antigravity>
```

**ARSNT supports engineering work; it doesn't replace engineering judgement.** A qualified engineer should check its
results before they are used for a decision. It comes with no warranty (sections 15 and 16 of the GPL).

## What it costs

ARSNT and the engineering engines have no software license fee under their open-source terms. Optional AI
services, hardware, storage, networking or cloud infrastructure may incur costs. Terminal use requires no AI plan.

## Get started

On **Ubuntu 24.04 or newer**: the apt package, with Java 17 and OPM Flow.

```bash
curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash
```

It also makes the agents' workspace, `~/ars-agents`, and checks it.

On **Windows 10 or 11**: ARSNT runs in Ubuntu under WSL2, set up by one script, with ResInsight for Windows and an
ARSNT entry in the Start menu. In PowerShell:

```powershell
irm https://github.com/agugun/arsnt/releases/latest/download/install-arsnt.ps1 -OutFile install-arsnt.ps1
powershell -ExecutionPolicy Bypass -File .\install-arsnt.ps1
```

Elsewhere, with Python 3.11+ and OPM Flow installed: `pipx install "arsnt[geo,opm]"`.

From your configured workspace (the installer creates `~/ars-agents` by default), start the first study yourself:

```bash
cd ~/ars-agents
arsnt --version
arsnt doctor
arsnt samples studies
arsnt samples fetch --for spe1
arsnt study init MyFirstStudy --sample spe1
arsnt study status MyFirstStudy
```

Open a configured AI client there and ask it to continue MyFirstStudy, or follow the terminal steps in the
[User Guide](https://github.com/agugun/arsnt/wiki/User-Guide). Review the models and initial state before the full run;
AI agents cannot start the study for you. SPE1 is the small published problem to learn the workflow; SPE9, Norne
and SPE10 provide larger examples. Run times depend on hardware, downloads and review. For your own field, start
a study using the terminal and place its inputs in the inbox. Upgrade later with `sudo apt update && sudo apt upgrade`
(or `pipx upgrade arsnt`), then run `arsnt workspace update` and restart the AI client.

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
- **[Troubleshooting](https://github.com/agugun/arsnt/wiki/Troubleshooting)**: errors and recovery.
- **[Test Cases](https://github.com/agugun/arsnt/wiki/Test-Cases)**: benchmark evidence and procedures.
- **Engineering Methods and References** is prepared in the master documentation suite for the next reviewed Wiki publication.
- [Reproducibility](docs/reproducibility.md), [data and licensing](docs/data-and-licensing.md),
  [citation metadata](CITATION.cff), [CHANGELOG](CHANGELOG.md), and [release procedures](docs/releasing.md).

## License and credits

ARSNT is free software under the [GNU General Public License v3.0 or later](LICENSE), the same terms as OPM. You
may use and modify it privately. When conveying covered software or modified versions, comply with the applicable
GPL terms, including corresponding-source and notice obligations. Separate datasets and third-party components
retain their own terms; see [data and licensing](docs/data-and-licensing.md).

It is built on open-source software only: [OPM](https://opm-project.org) Flow and opm-common (GPL-3.0),
[NeqSim](https://equinor.github.io/neqsim/) (Apache-2.0), [ResInsight](https://resinsight.org) (GPL-3.0), lasio
(MIT), GSTools and segyio (LGPL-3.0), and numpy, scipy, pandas, Jupyter, Plotly and the MCP SDK (BSD, MIT or
Apache-2.0). NeqSim runs on OpenJDK (GPL-2.0 with the Classpath exception).

The supported sample data is obtained under its own source terms, downloaded from its sources (Volve: from Equinor's share on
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
