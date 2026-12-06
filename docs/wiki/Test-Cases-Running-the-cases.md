Each script makes its own throwaway workspace (`--ws`, default `~/arsnt-testing/<case>-<time>`), prints PASS or FAIL per check and a total, and deletes the workspace when everything passes (`--keep` keeps it).

```bash
cd ~/repo/arsnt
testing/deck_study_check.py --decks spe9,norne        # TC-02
testing/deck_study_check.py --ws ~/arsnt-testing/deck-volve --decks volve                 # TC-02 Volve, phase 1
testing/deck_study_check.py --ws ~/arsnt-testing/deck-volve --decks volve --after-accept  # TC-02 Volve, phase 2
testing/scal_contacts_check.py                        # TC-03
testing/geo_inputs_check.py                           # TC-04
testing/well_inputs_check.py                          # TC-05
testing/history_check.py                              # TC-06
testing/file_data_check.py                            # TC-07
testing/whole_study_check.py --ws ~/arsnt-testing/whole-troll                  # TC-08, phase 1
testing/whole_study_check.py --ws ~/arsnt-testing/whole-troll --after-accept   # TC-08, phase 2
testing/volve_raw_check.py --ws ~/arsnt-testing/volve-raw                     # TC-09, phase 1
testing/volve_raw_check.py --ws ~/arsnt-testing/volve-raw --after-accept      # TC-09, phase 2
testing/forecast_check.py --from ~/arsnt-testing/whole-troll                 # forecast scenarios, after TC-08
testing/grid_import_check.py                                                  # bring your own geo model: Norne, Volve
testing/study_report_check.py --ws ~/arsnt-testing/whole-troll               # study report, after TC-08
```

They need the sample data (`arsnt samples fetch all --derive`) and find it there by themselves; the environment variables each script names still point them elsewhere. TC-01 is followed by hand (`testing/data-management.md`, "PVT lab report"). TC-08's phase 2 runs only after a person has accepted the deck's initial state; between the phases the script prints the commands. TC-09 needs the Volve extract and deck, which aren't in the sample catalog ($VOLVE\_RAW and $VOLVE\_DECK; testing/data-management.md says which files); its phase 2 too waits for a person.
