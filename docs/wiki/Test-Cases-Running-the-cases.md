**With** `arsnt verify` (1.0.0, \#145), anyone with ARSNT installed runs the cases on their own machine, with no clone of the repository. The command needs only the sample data (`arsnt samples fetch all --derive`); the Volve cases also need Volve's deck and raw data, fetched with arsnt samples fetch volve volve-raw --databricks \<profile\> (or --from a copy you have). Each case's input can also be built as a folder to copy into a study's inbox yourself (arsnt samples cases build --to \<folder\>, Case folders, above) and writes a report:

    arsnt verify list            # the cases, the samples each needs, and whether they are here
    arsnt verify all             # TC-02, TC-06, and Norne and SPE3 against Eclipse
    arsnt verify volve           # TC-04, TC-05, TC-07, TC-08, TC-09: Volve's data, fetched with your Databricks login (--databricks) or --from a copy
    arsnt verify SPE10 NORNE-HM  # only when named: SPE10 Model 2's 1.1 million cells, and the Norne history match

Each case runs in its own throwaway workspace under the output folder (`--out`, default `./arsnt-verify-<date-time>`), which is kept when the case fails (`--keep` keeps them all). The report, `report.md` and `report.json`, gives each check's PASS or FAIL. For each number it gives the value measured, the reference, the tolerance and why (References and tolerances, below). It also names the environment: ARSNT and its commit, OPM Flow, NeqSim, Python, the OS, and each sample file's sha256. The release workflow runs `arsnt verify all` on every release and attaches the report to it (`arsnt-verify-<version>.md`).

In its own workspace, `arsnt verify` accepts TC-08's initial state when it matches the reference: FOIP, FGIP and FWIP within 0.1 %, FPR within 0.1 bar. The review is recorded as `arsnt verify (reference match)`. Anywhere else, `review accept-init` still needs a person. The case also checks that the gate stops the run before acceptance.

The scripts below run the same code (it lives in `arsnt/verify/`) for developers working from the repository.

Each script makes its own throwaway workspace (`--ws`, default `~/arsnt-testing/<case>-<time>`), prints PASS or FAIL per check and a total, and deletes the workspace when everything passes (`--keep` keeps it).

    cd ~/repo/arsnt
    testing/deck_study_check.py --decks spe1,spe3,spe9,norne   # TC-02
    testing/deck_study_check.py --ws ~/arsnt-testing/deck-volve --decks volve                 # TC-02 Volve, phase 1
    testing/deck_study_check.py --ws ~/arsnt-testing/deck-volve --decks volve --after-accept  # TC-02 Volve, phase 2
    testing/geo_inputs_check.py                           # TC-04
    testing/well_inputs_check.py                          # TC-05
    testing/history_check.py                              # TC-06
    testing/file_data_check.py                            # TC-07
    testing/whole_study_check.py --ws ~/arsnt-testing/whole-volve                  # TC-08, phase 1
    testing/whole_study_check.py --ws ~/arsnt-testing/whole-volve --after-accept   # TC-08, phase 2
    testing/volve_raw_check.py --ws ~/arsnt-testing/volve-raw                     # TC-09, phase 1
    testing/volve_raw_check.py --ws ~/arsnt-testing/volve-raw --after-accept      # TC-09, phase 2
    testing/forecast_check.py --from ~/ars-agents                               # forecast scenarios, on the Norne study's run
    testing/grid_import_check.py                                                  # bring your own geo model: Norne, Volve
    testing/study_report_check.py --ws ~/ars-agents                       # study report, on the Norne study

They need the sample data (`arsnt samples fetch all --derive`) and find it there by themselves; the environment variables each script names still point them elsewhere. TC-08's phase 2 runs only after a person has accepted the deck's initial state; between the phases the script prints the commands. TC-04, TC-05, TC-07, TC-08 and TC-09 need Volve's raw data and deck (arsnt samples fetch volve-raw volve --databricks \<profile\>, or --from a copy you have; testing/data-management.md says which files); TC-09's phase 2 too waits for a person.

**Release verification versus extended cases**

The default release verification suite is TC-02, TC-06 and Norne and SPE3 against Eclipse. Volve cases TC-04, TC-05, TC-07, TC-08 and TC-09 require separately obtained data; SPE10 and NORNE-HM run when explicitly selected. The agent-behavior report is a separate release artifact. Record whether a case was executed, skipped because inputs were unavailable, or stopped for human acceptance; do not interpret an unexecuted case as passing.
