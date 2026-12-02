# ARSNT — A Reservoir Simulation ageNT

ARSNT takes a reservoir simulation study from raw field data to a validated, simulated and history-matched
[OPM Flow](https://opm-project.org) model. AI agents do the routine work around each step: reading and checking
field data, building the models, writing QC reports, running and comparing simulations. You make the engineering
decisions.

Version 0.4.0: see [CHANGELOG.md](CHANGELOG.md).

## Why

Most of a simulation study's effort is coordination, not computing: finding what data is missing, reformatting
tables, rebuilding a model after a review comment, re-running QC and writing down why. ARSNT gives that work to
agents and keeps the calculations in open-source engines and tested code, so a study is:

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

- **Agents decide, code computes.** Agents run in [Claude Code](https://claude.com/claude-code) and reach the system
  only through their own [MCP](https://modelcontextprotocol.io) tools. Every number comes from NeqSim, the OPM
  parser and Flow, or tested Python.
- **One database.** All work lands in one SQLite database and file store; agents never talk to each other.
- **You approve.** Approvals go through a reviewer session only you have; the database refuses an approval from an
  agent.
- **No agent required.** Every step also has an `arsnt` command, so the whole workflow runs from a terminal.

## Get started

On Ubuntu 22.04 or 24.04, with Python 3.11+:

```bash
curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash
arsnt workspace create ~/opm-agents      # the agents' workspace, checked end to end with a short demo
```

Then start Claude Code in `~/opm-agents` and ask, for example, *"start a study FieldA_WF: waterflood with 2
injectors, 20 years"*. Upgrade later with `~/arsnt/tools/upgrade.sh`.

## Documentation

- **[User Guide](https://claude.ai/artifact/NY3YXVNUeaPvYQz9354zT9)**: for the reservoir engineer. What ARSNT
  does, installing and checking it, and working through a study in Claude and from the terminal, with every command.
- **[Developer Guide](https://claude.ai/artifact/YJTQpNy3WAjp16oEix3enY)**: for developing and running it.
  Architecture, development setup, tests, releases, installation details, monitoring and troubleshooting.
- [CHANGELOG.md](CHANGELOG.md): what changed in each release. [docs/releasing.md](docs/releasing.md): making a
  release.

## License

ARSNT is free software under the [GNU General Public License v3.0 or later](LICENSE), the same terms as OPM. You
may use, change and share it; what you distribute that builds on it must be under the same license, with its source.

## Contributing

Development happens on `main` through pull requests; installs follow tagged releases. Set up a development clone
beside the release with `arsnt mode` (Developer Guide, "Development"), and add each change's entry under
`## Unreleased` in the CHANGELOG.
