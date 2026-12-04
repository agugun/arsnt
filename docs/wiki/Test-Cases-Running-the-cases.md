Each script makes its own throwaway workspace (`--ws`, default `~/arsnt-testing/<case>-<time>`), prints PASS or FAIL per check and a total, and deletes the workspace when everything passes (`--keep` keeps it).

```bash
cd ~/repo/arsnt
testing/deck_study_check.py --decks spe9,norne        # TC-02
testing/scal_contacts_check.py                        # TC-03
testing/geo_inputs_check.py                           # TC-04
testing/well_inputs_check.py                          # TC-05
testing/history_check.py                              # TC-06
testing/file_data_check.py                            # TC-07
testing/whole_study_check.py --ws ~/arsnt-testing/whole-troll                  # TC-08, phase 1
testing/whole_study_check.py --ws ~/arsnt-testing/whole-troll --after-accept   # TC-08, phase 2
```

They need the data in `~/subsurface-data-sample/` and the open decks (`tools/fetch_open_data.sh`); the environment variables each script names point them elsewhere. TC-01 is followed by hand (`testing/data-management.md`, "PVT lab report"). TC-08's phase 2 runs only after a person has accepted the deck's initial state; between the phases the script prints the commands.
