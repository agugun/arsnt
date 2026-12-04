All eight data-management cases pass on the latest run (4 December 2026); 24 issues they found were filed and fixed in 0.5.0, and two (Volve's deck, #92 and #93) wait for 0.6.0.

| Case | Data | Modeler | Script (`testing/`) | Last result | Issues found |
| --- | --- | --- | --- | --- | --- |
| TC-01 PVT lab report | Sodir 15/12-4 PVT report | fluid | by hand (`data-management.md`) | 4 of 4; Bo −1.4 %, Rs +2.4 %, viscosity +5.5 % | #70–#73, #82, #84; #74 (idea) |
| TC-02 Study input from a deck | SPE9, Norne (opm-tests); Volve | all four, deck builder | `deck_study_check.py` | SPE9, Norne 74 of 74; Volve refused | #90, #91; #92, #93 (0.6.0) |
| TC-03 SCAL workbook and contacts | Sodir 31/2-5 SCAL; Norne EQUIL | res | `scal_contacts_check.py` | 38 of 38 | #98–#102 |
| TC-04 Geo inputs | FORCE 2020 logs; Sodir tops (Troll West) | geo | `geo_inputs_check.py` | 17 of 17 | #109–#111, #113 |
| TC-05 Well inputs | FORCE 2020 positions (Troll West) | well | `well_inputs_check.py` | 12 of 12 | #118, #119 |
| TC-06 Production history | Norne per-well history | well | `history_check.py` | 7 of 7 | #123, #124 |
| TC-07 File data | USGS SEG-Y; Norne grids; Sodir reports and photos | catalog, geo | `file_data_check.py` | 12 of 12 | #128, #129 |
| TC-08 The whole study | Troll West, all of the above | all, deck builder, Flow | `whole_study_check.py` | 20 of 20, then 5 of 5 | #133 |

The five engine scenarios (SPE9 loop, geo static view, initialisation view, review loops, history matching on Norne) are in their own section below.
