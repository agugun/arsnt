# Testing scenarios

Scenarios anyone can follow to check that arsnt's logic works end to end, with the agents or from a terminal.
Each one says what to do, what you should see, and when it counts as passed.

| Scenario | What it checks | Time |
| --- | --- | --- |
| [SPE9 reverse loop](spe9-reverse-loop.md) | A deck read into study input gives the same models, and the same deck again. Running that deck gives the same results. | about 10 min by hand, under a minute scripted |
| [Geo static view](geo-static-view.md) | The geo modeler's static model opens in ResInsight before any simulation, and is the model as OPM sees it: SPE9's and Norne's static views give their own decks' INIT exactly. | about 10 min by hand, about 25 s scripted |
| [History matching on Norne](history-match-norne.md) | The history matcher on a real field: Norne imported, rebuilt and run, its misfit against its own 1997-2006 history, and a sensitivity on PERMX per formation and four faults. Reported, not a pass mark. | about 45 min scripted |
| [Review loops](geo-review.md) | The engineer and the geo, res and well agents go back and forth in the review workbench: pinned comments, the agents' replies with views, proposals accepted and built (geo and res), what-if previews (the engineer's own changes built and equal to their previews), diffs, sessions ended; well reviewed without proposals. | about 10 min by hand, about 50 s scripted |
| [Initialisation view](init-view.md) | The dynamic model (fluid, geo, res, well in a deck) initialises as its models say, and opens in ResInsight at time zero: SPE9's and Norne's rebuilt decks start exactly as their own decks do. | about 15 min by hand, about 45 s scripted |
| [Forecast scenarios](forecast-scenarios.md) | A study's forecast cases from its base: the Norne sample study run on after its history and with an infill producer added, refused when a scenario touches the base's wells, the initial state carried over, the comparison report; Norne's verbatim deck with an infill producer after its history. Then the study report, every number traced to the database. | about 15 minutes, then seconds (Norne) |
| [Bring your own geo model](grid-import.md) | A grid made in other software imported as the geo model: Norne's Petrel export and Volve's RMS export imported, QC'd, and built into decks that start as the decks rebuilt from their own models (Volve's own corner edits said); a RESQML model from Petrel (CompStrat, 4.5 million cells). | about 4 min scripted, CompStrat about 2 min |
| [Data management on real data](data-management.md) | Each data type the agents use, from real open data with clear terms (opm-tests and Volve): stored, read back by the modelers' data tools, and consumed by its modeler; then Volve's whole study to a Flow run. Decks, geo, wells, history, files, the whole study, and Volve's raw data with every type together; a check script for each (`testing/*_check.py`). | the scripts: minutes each; the whole study a few minutes plus your look at its initial state |

**Default verification group, with a report:** `arsnt verify all` (#145) runs TC-02, TC-06, and Norne and SPE3 in Flow
against Eclipse on the sample data, each in its own throwaway workspace, and writes a report: each check, its value, the
reference and tolerance (`arsnt/verify/references.json`), PASS or FAIL, and the environment. `arsnt verify list` says
which cases are ready; `arsnt verify volve` (TC-04, TC-05, TC-07, TC-08, TC-09: Volve requires authorized Databricks access or a local copy),
`SPE10` (1.1 million cells) and `NORNE-HM` (the history match, about 45 min) run only when named. Each case's input
is also a folder you can copy into a study's inbox: `arsnt samples cases build --to <folder>` (#267). The data-management scripts here (`*_check.py`) run the same code from `arsnt/verify/`, for one case at a time
and with the steps where you accept an initial state yourself.

The automated test suite (`pytest`) covers the same logic on small decks. Reference comparisons and report-only differences do not independently validate every engineering model or forecast. These scenarios run it on a real deck,
through the steps an engineer takes, and show the results you can look at (QC reports, ResInsight).

## Before any scenario

1. **arsnt installed** from this repo, in a virtual environment:
   ```bash
   python -m venv .venv && source .venv/bin/activate && pip install -e .
   ```
2. **OPM Flow** on `PATH` (`flow --version`). `arsnt doctor` checks the rest.
3. **The sample data** (SPE1, SPE9, Norne from OPM's opm-tests, and the open field data the checks use), downloaded
   from the sources and checked against their sha256:
   ```bash
   arsnt samples fetch all --derive  # into ~/.local/share/arsnt/samples (or $ARSNT_SAMPLES); --from <folder> for a copy
   arsnt samples list -v             # each data set: source, licence, credit, what it holds
   ```
   The scripts find cataloged data there; scenario-specific variables may override paths as documented in each
   scenario. Volve is separate: with the authorized Equinor share and a configured Databricks CLI profile, run
   `arsnt samples fetch volve volve-raw --databricks <profile>`, or supply each authorized copy via `--from`.
   See [reproducibility](../docs/reproducibility.md).
4. **ResInsight**, to look at runs. Optional; the scenarios say what to do without it.
5. **A workspace just for testing**, so the test studies stay out of your real one:
   ```bash
   arsnt setup ~/arsnt-testing
   export ARSNT_CONFIG=~/arsnt-testing/arsnt.toml
   ```
   In `~/arsnt-testing/arsnt.toml`, set the ResInsight path under `[viewer]`. If you won't review each model
   yourself, also set `[study] auto_approve = true`.

## Recording a result

When you run a scenario, note:
- the date
- the commit (`git rev-parse --short HEAD`)
- PASS or FAIL for each success criterion
- the report files it names

A FAIL report should include the differences the compare printed and the JSON report.
