# Roadmap

Where ARSNT is going, release by release. Each release is a
[milestone](https://github.com/agugun/arsnt/milestones): the issues planned for it, open and done. Plans change
with what users find, so this is the intent, not a promise of dates; [CHANGELOG.md](CHANGELOG.md) says what each
release brought. Ideas and wishes are welcome in
[Discussions › Ideas](https://github.com/agugun/arsnt/discussions/categories/ideas).

## Released

- **0.5.0** and earlier: the study workflow from raw field data to a validated, simulated and history-matched
  black-oil model, with ten agents, the approval rules and the terminal commands.
- **0.6.0: known data, Volve and the sample data.** Volve's raw data end to end (#92, #93, #95), the open sample
  data managed by ARSNT with a guided first study (#144), and guides that show what the terminal does and what
  Claude adds (#143).
- **0.7.0 and 0.7.1: easy to install, on Windows too.** The apt package from ARSNT's own signed repository, with
  Java and OPM Flow (#140), `pipx install "arsnt[geo,opm]"` from PyPI (#139), Windows through WSL2 with one
  installer (#141), and the community files and roadmap for a public launch (#147); 0.7.1 fixed `get.sh`'s apt
  install (#220) and the move from a 0.6 install (#222).

## Released — 0.8.0: real field work

- forecast scenarios from the matched model (#149)
- a study report at the end of a study (#150)
- bring your own geo model: a grid from Petrel or other software (#151)
- a guide for your first own study (#156)
- release checks: a wheel holds only the arsnt package (#225)

## Released — 0.9.0: other AI tools

- ARSNT with additional AI clients (#142). The current release supports Claude Code, GitHub Copilot, Codex CLI and Antigravity CLI.

## Released — 1.0.0: trust, and the public launch

- anyone can reproduce ARSNT's test results: `arsnt verify` (#145)
- upgrades never lose a study (#157)
- testing what the agents do, with each supported AI tool (#158)
- plain answers on data privacy, validation, cost and licences (#146)
- a demo, an outside install test, and the public beta announcement (#148)

## Released — 1.0.1 and 1.1.0

- Multi-client setup and workspace updates, improved installation and upgrade checks (1.0.1).
- SPE1 sample studies replace the retired HELLO commands; concurrent client verification, Antigravity tool permissions and named missing-INCLUDE errors (1.1.0).
- See the [versioned CHANGELOG](CHANGELOG.md) and [releases](https://github.com/agugun/arsnt/releases).

## Unreleased maintenance

Google Drive publication automation and shared contributor governance are merged; first reviewed publication and live local OAuth acceptance are pending. Open-source readiness improvements do not establish a release date or new simulation scope.

## Future ideas

Ideas (the [`idea`](https://github.com/agugun/arsnt/issues?q=is%3Aopen+label%3Aidea) label), in no order yet:
what users ask for after the launch decides which come first.

- uncertainty: an ensemble of matched models and P10/P50/P90 forecasts (#152)
- a geo builder for real fields: faults and seismic surfaces (#153)
- well performance: VFP lift curves and multi-segment wells (#154)
- parallel runs for larger models, with MPI (#155)
- gas condensates (dew-point fluids) in the fluid modeler (#74)
- a fully open and offline path, with a local open-weight AI model (#159)
- writing the matched model back to Petrel (GRDECL, RESQML) (#160)
- company templates for the study report (#161)
- installing without internet access (#162)
- runs on a cluster or a cloud machine (#163)

