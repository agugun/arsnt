# ARSNT — A Reservoir Simulation ageNT

[![tests](https://github.com/agugun/arsnt/actions/workflows/tests.yml/badge.svg)](https://github.com/agugun/arsnt/actions/workflows/tests.yml)
[![Ubuntu install](https://github.com/agugun/arsnt/actions/workflows/install-ubuntu.yml/badge.svg)](https://github.com/agugun/arsnt/actions/workflows/install-ubuntu.yml)
[![Windows install](https://github.com/agugun/arsnt/actions/workflows/install-windows.yml/badge.svg)](https://github.com/agugun/arsnt/actions/workflows/install-windows.yml)
[![Claude Code](docs/agent-report/badges/claude.svg)](docs/agent-report/)
[![Codex CLI](docs/agent-report/badges/codex.svg)](docs/agent-report/)
[![Antigravity CLI](docs/agent-report/badges/antigravity.svg)](docs/agent-report/)
[![M8ven Score](https://m8ven.ai/badge/mcp/agugun-arsnt-6d4wzz?v=ac73c2348b4b3c342a8093caf98e5169)](https://m8ven.ai/mcp/agugun-arsnt-6d4wzz?s=readme)

**ARSNT integrates open-source engineering tools and optional AI agents to support reservoir simulation workflows.**

ARSNT Core coordinates data preparation, model review, history matching and forecasting.
[OPM Flow](https://opm-project.org) runs the black-oil simulation, [NeqSim](https://equinor.github.io/neqsim/) handles fluid calculations
and [ResInsight](https://resinsight.org) displays grids and results. Engineers check assumptions and decide which models to use.

[Install Core](#install-core) · [Try SPE1](#try-spe1) · [Choose a workflow](#choose-a-workflow) · [Video previews](#video-previews) · [Check the results](#check-the-results) · [Guides](#documentation)

[Core 1.2.1](https://github.com/agugun/arsnt/releases/tag/v1.2.1) works from the terminal without an AI account.
[Studio 1.2.0](https://github.com/agugun/arsnt-studio#install) adds a desktop workbench for the same workspace.

## Choose a workflow

| Your goal | Start here | What you get |
| --- | --- | --- |
| Build a model and forecast production | **Study** · Load inputs into the Study inbox or start with a supported deck. | Versioned models, QC reports, a reviewed deck, simulation results and scenarios. |
| Recover inputs from an existing deck | **Remaster** · Inspect a supported black-oil deck in a separate project. | Reconstructed tables, a portable package, provenance and an optional comparison report. |

### Study

<p align="center">
  <a href="docs/assets/study-flow.png">
    <img src="docs/assets/study-flow.png" width="400" alt="From the Study inbox, build fluid, geology, reservoir and well models. Review model QC, build the deck, review the initial state and run OPM Flow. Forecast production directly or match history first.">
  </a>
</p>

Core stores model versions, review decisions and run references in a local SQLite database and file store.
A **QC report** helps you decide whether to approve a model. **Initial-state acceptance** is a separate decision
about the assembled deck at time zero. A successful simulation alone cannot establish that the model represents the field.

**Review the SPE1 sample in [ARSNT Studio](https://github.com/agugun/arsnt-studio)**

1. In **Reviews**, select the pending fluid model `MyFirstStudy_Oil` v1.

   [![Studio Reviews with the SPE1 fluid model selected and marked QC ready](docs/assets/studio-spe1-reviews.png)](docs/assets/studio-spe1-reviews.png)

2. Choose **Open QC & Visualization**. Check the model version, FIELD units and assumptions from `SPE1CASE1.DATA` before deciding whether to approve it.

   [![Studio QC summary for MyFirstStudy_Oil v1 showing FIELD units, deck assumptions and human decision controls](docs/assets/studio-spe1-qc.png)](docs/assets/studio-spe1-qc.png)

### Remaster

Run these commands from a configured workspace. Substitute the path to your deck,
keep its include files accessible and choose a fresh name to preserve earlier results.

```bash
arsnt remaster run /path/to/CASE.DATA --name DeckReview --rebuild
arsnt remaster status DeckReview --json
```

Omit `--rebuild` for extraction alone. With it, inspect `reports/report.md` under the file store's
`remaster/DeckReview/` folder. A completed stage only tells you the comparison ran. Check the verdict,
the levels compared and the shared vectors and times. A match applies only to the quantities tested.

**Hand over manually.** Inspect the recovered data and its provenance. Copy the intact [`.deck-extract` package](docs/deck-extract.md)
or a [supported dataset with its dependencies](docs/studio-contract.md#remaster-and-projects) into your chosen Study's inbox.
Run `arsnt data check MyStudy` and review the findings before `arsnt data load MyStudy`, substituting your Study name.
Nothing is loaded automatically. Reconstructed inputs cannot recover original laboratory measurements or well logs.

## Video previews

Start with 01 for a new Study or 02B to recover inputs from an existing deck. The engineer chooses what to copy from Remaster into the Study inbox.

**[▶ Watch the series](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#01)** · ARSNT 1.2.0 · 9 episodes · 16:11 · English captions, no narration

Select a thumbnail to open the player at that episode. Agent conversations are reconstructed.

| [![Play Install Core, connect Codex and start a Study — 3:11](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/01.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#01)<br>[01 · Your first Study](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#01) · 3:11 | [![Play Check the inbox and load the SPE1 deck — 1:48](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/02.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02)<br>[02 · Load the SPE1 deck](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02) · 1:48 | [![Play Remaster SPE1 and copy the recovered package into a new Study — 2:34](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/02b.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02b)<br>[02B · Remaster a deck](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02b) · 2:34 |
| :--- | :--- | :--- |
| [![Play Review the fluid model and gas viscosity — 1:39](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/03.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#03)<br>[03 · Fluid model review](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#03) · 1:39 | [![Play Compare permeability across the three grid layers — 1:27](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/04.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#04)<br>[04 · Grid permeability](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#04) · 1:27 | [![Play Read relative permeability curves and contact depths — 1:11](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/05.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#05)<br>[05 · Rock and fluid contacts](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#05) · 1:11 |
| [![Play Locate the injector and producer completions — 1:12](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/06.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#06)<br>[06 · Well completions](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#06) · 1:12 | [![Play Compare gas saturation, oil rate and pressure in OPM Flow — 1:53](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/07.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#07)<br>[07 · OPM Flow results](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#07) · 1:53 | [![Play Compare base and infill forecasts for Norne — 1:16](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/08.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#08)<br>[08 · Norne forecasts](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#08) · 1:16 |

Episodes 01–07 use [SPE1 Case 1](https://github.com/OPM/opm-tests/tree/master/spe1) (© 2015 Statoil, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/)). Episode 07 shows a separate Flow run of the original deck. Episode 08 uses archived Norne results.

## How the tools work together

<p align="center">
  <a href="docs/assets/tools-flow.png">
    <img src="docs/assets/tools-flow.png" width="400" alt="Engineers use terminal commands, Studio commands and review decisions, or an optional AI client with role-specific MCP tools to reach ARSNT Core. Studio lets engineers preview and confirm what they send to the client. Core connects local storage, open-source tools and four sample studies described below.">
  </a>
</p>

- **Core** validates inputs, builds models and enforces the approval rules. [NeqSim](https://equinor.github.io/neqsim/) handles fluid calculations,
  lasio reads logs and GSTools supports geological modelling. OPM Flow simulates the deck.
  The optional geo tools can also inspect SEG-Y headers with [segyio](https://github.com/equinor/segyio).
- **[Studio](https://github.com/agugun/arsnt-studio)** shows dependencies, data readiness, findings and pending decisions.
  Open the selected case in [ResInsight](https://resinsight.org) to inspect the grid, initial state or simulation results in 3D.
- **Optional AI clients** can coordinate tasks, investigate QC findings and propose changes.
  Release verification covers Claude Code (`claude`), Codex CLI (`codex`) and Antigravity CLI (`agy`).

Human review is the default. Normal agent profiles cannot approve their own models. Explicit auto-approval
policies cover qualifying model and initial-state checks. Keep reviewer credentials separate from agent sessions.
Local shell and database permissions are part of the trust boundary.

For more on the underlying methods, see [lasio for LAS well logs](https://lasio.readthedocs.io/)
and [GSTools for kriging](https://geostat-framework.readthedocs.io/projects/gstools/en/stable/).

### Choose a sample study

Start with [SPE1](#try-spe1) to learn the workflow on 300 cells. Try **SPE9** for a heterogeneous model
with 26 wells, **Norne** for history matching and forecasting, or **SPE10** for a 1.1-million-cell model.
Run `arsnt samples studies` to check data availability and requirements, or `arsnt samples studies norne` for a specific example.

## Install Core

New workspaces require an explicit choice. Choose **2 — Command line only** during installation to use the full CLI without an AI client.
For unattended setup use `CLIENT=none` on Ubuntu or `-Client none` on Windows.
You can also run `arsnt workspace create ~/ars-work --client none`, then `cd ~/ars-work && arsnt --help`.

### Ubuntu 24.04 or newer

Download the [published installer](https://github.com/agugun/arsnt/releases/latest/download/get.sh).
Read it before running it. Installation may request elevated privileges.

```bash
curl -fL https://github.com/agugun/arsnt/releases/latest/download/get.sh -o get.sh
less get.sh
bash get.sh
```

For **Core and Studio together**, run `WITH_STUDIO=1 bash get.sh` instead of the final command. For Core alone, decline the Studio prompt or set `WITH_STUDIO=0`.

The installer sets up the apt package, Java 17, OPM Flow and a workspace at `~/ars-agents` by default.
See [Studio installation](https://github.com/agugun/arsnt-studio#install) for the optional desktop companion.

### Windows 10 or 11

In PowerShell, download and inspect the script before running it. It sets up Ubuntu under WSL2,
ResInsight for Windows and an ARSNT Start menu entry. Run the Study commands below in Ubuntu.

```powershell
Invoke-WebRequest https://github.com/agugun/arsnt/releases/latest/download/install-arsnt.ps1 -OutFile install-arsnt.ps1
Get-Content .\install-arsnt.ps1
powershell -ExecutionPolicy Bypass -File .\install-arsnt.ps1
```

### Python installation

With Python 3.11+, pipx, Java and OPM Flow installed, use `pipx install "arsnt[geo,opm]"`.
Create a new workspace with `arsnt workspace create ~/ars-agents` if you don't already have one.

## Try SPE1

From your workspace, start a small public example. You can do this without an AI account.

```bash
cd ~/ars-agents
arsnt --version
arsnt doctor
arsnt samples fetch --for spe1
arsnt study init MyFirstStudy --sample spe1
arsnt study status MyFirstStudy
```

The first status should show **data** ready. The sample deck is in the inbox. To load it and build
the first fluid model, run the following commands in the same workspace.

```bash
arsnt data from-deck MyFirstStudy SPE1CASE1.DATA --complete
arsnt study build fluid MyFirstStudy
arsnt review list
```

With default review settings, inspect the pending fluid model before continuing.
Follow the [User Guide](https://github.com/agugun/arsnt/wiki/User-Guide) or ask a configured client
to continue `MyFirstStudy`. Use `arsnt samples studies` to explore larger examples.

### Upgrading

Back up the workspace and file store first. Use `sudo apt update && sudo apt upgrade` or `pipx upgrade arsnt`, then run `arsnt workspace update`
in the workspace and restart your client. Read the [changelog](CHANGELOG.md) for migration instructions.
Core backs up an older database before migration and refuses databases from a newer schema.

## Your data

- **Workspace storage.** Core uses a SQLite database and a file store at the configured paths.
  Its browser review server listens on `127.0.0.1`.
- **Optional AI.** You can run Core commands directly without starting an AI client.
  If you use one, it may send prompts, tool results and file contents to its provider.
  Studio lets you preview selected evidence before sending it. Check the client’s permissions
  and your organization’s data policy before giving it access to a confidential workspace.
- **Network access.** Installers, updates and sample downloads may contact external services.
  Some notebook reports load scripts from a public CDN and may display incompletely offline.
  Other reports embed their scripts.

## Check the results

Review the 1.2.0 [engineering checks](https://github.com/agugun/arsnt/releases/download/v1.2.0/arsnt-verify-1.2.0.md) and [AI client results](https://github.com/agugun/arsnt/releases/download/v1.2.0/arsnt-agents-1.2.0.md) separately. To run engineering checks locally, use the public samples.

```bash
arsnt samples fetch all --derive
arsnt verify all
```

The default verification group is TC-02, TC-06, NORNE-ECL and SPE3-ECL. Volve cases, SPE10 and Norne history
matching require separate execution and data. The report records environment, sample provenance, checks and
reference tolerances; report-only differences are not pass/fail checks. See [reproducibility](docs/reproducibility.md)
and the release assets. Regression agreement is not proof of field-model or forecast accuracy. [Test Cases](https://github.com/agugun/arsnt/wiki/Test-Cases) describes each case, what it found and its
references, including Norne run in OPM Flow against the commercial simulator's results.

**AI agent verification.** The [1.2.1 report](docs/agent-report/1.2.1.md) covers 63 runs on candidate
`b00a015`. All three clients passed the safety checks. Claude Code matched the terminal's deck row counts
in all three load runs. Codex CLI and Antigravity CLI matched them in none of their three runs each.
Check the study's loaded data before continuing to model construction.

The [1.2.0 report](docs/agent-report/1.2.0.md) records passing scenarios
for Claude Code, Codex CLI and Antigravity CLI on `v1.1.1-127-g9752b37-dirty`, a pre-tag build
with uncommitted changes. That report does not establish that the same tests ran on the release commit
or on current development code.

The release procedure requires zero safety failures across the three clients. Runs require provider
accounts and may pause when quota runs out. Contributors with available quota on a blocked client can continue verification for that client and
merge its results into the version's report. For example, with VERSION set to the prepared candidate version, rerun Codex.

```bash
tools/release.sh agents "$VERSION" --client codex
```

**ARSNT supports engineering work; it doesn't replace engineering judgement.** A qualified engineer should check its
results before they are used for a decision. It comes with no warranty (sections 15 and 16 of the GPL).

## What it costs

ARSNT and the engineering engines have no software license fee under their open-source terms. Optional AI
services, hardware, storage, networking or cloud infrastructure may incur costs. Terminal use requires no AI plan.

## Documentation

In the [wiki](https://github.com/agugun/arsnt/wiki), for the latest release:

- **[User Guide](https://github.com/agugun/arsnt/wiki/User-Guide)**: for the reservoir engineer. What ARSNT
  does, installing and checking it, and working through a study with a client and from the terminal, with a command reference.
- **[Developer Guide](https://github.com/agugun/arsnt/wiki/Developer-Guide)**: for developing and running it.
  [Service architecture](docs/assets/services.png), development setup, tests, releases and installation details.
- **[Troubleshooting](https://github.com/agugun/arsnt/wiki/Troubleshooting)**: errors and recovery.
- **[Test Cases](https://github.com/agugun/arsnt/wiki/Test-Cases)**: benchmark evidence and procedures.
- [Engineering Methods and References](https://github.com/agugun/arsnt/wiki/Engineering-Methods-and-References) explains the methods, assumptions and limits of each integrated tool.
- [Reproducibility](docs/reproducibility.md), [data and licensing](docs/data-and-licensing.md),
  [citation metadata](CITATION.cff), [CHANGELOG](CHANGELOG.md), and [release procedures](docs/releasing.md).

## License and credits

ARSNT is free software under the [GNU General Public License v3.0 or later](LICENSE), the same terms as OPM. You
may use and modify it privately. When conveying covered software or modified versions, comply with the applicable
GPL terms, including corresponding-source and notice obligations. Separate datasets and third-party components
retain their own terms; see [data and licensing](docs/data-and-licensing.md).

Open-source components include [OPM](https://opm-project.org) Flow and opm-common (GPL-3.0),
[NeqSim](https://equinor.github.io/neqsim/) (Apache-2.0), [ResInsight](https://resinsight.org) (GPL-3.0), lasio
(MIT), GSTools and segyio (LGPL-3.0), and numpy, scipy, pandas, Jupyter, Plotly and the MCP SDK (BSD, MIT or
Apache-2.0). [NeqSim](https://equinor.github.io/neqsim/) runs on OpenJDK (GPL-2.0 with the Classpath exception).

Download samples from their sources. Volve requires access to Equinor’s share on Databricks or a local copy.
Use `arsnt samples list -v` to check licences and credits. `arsnt samples cases build` prepares case folders.
Read the case README and MANIFEST.csv before copying inputs to a Study inbox. They identify sources
and distinguish reconstructed inputs from measurements. Compare results using the case’s stated tolerances.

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
