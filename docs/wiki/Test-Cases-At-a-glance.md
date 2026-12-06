All nine data-management cases pass on their latest runs (TC-09 on 6 December 2026). The 24 issues they found in 0.5.0 were filed and fixed then; in 0.6.0 Volve's deck passes (#92, #93), and Volve's raw data found 13 more, all fixed (#186–#193, #201–#203, #207, #209).

| Case | Data | Modeler | Script (`testing/`) | Last result | Issues found |
| --- | --- | --- | --- | --- | --- |
| TC-01 PVT lab report | Sodir 15/12-4 PVT report | fluid | by hand (`data-management.md`) | 4 of 4; Bo −1.4 %, Rs +2.4 %, viscosity +5.5 % | #70–#73, #82, #84; #74 (idea) |
| TC-02 Study input from a deck | SPE9, Norne (opm-tests); Volve | all four, deck builder | `deck_study_check.py` | SPE9, Norne 74 of 74; Volve 35 of 35, then 6 of 6 after its initial states are accepted (passes with its drops named) | #90, #91; #92, #93 (fixed in 0.6.0) |
| TC-03 SCAL workbook and contacts | Sodir 31/2-5 SCAL; Norne EQUIL | res | `scal_contacts_check.py` | 38 of 38 | #98–#102 |
| TC-04 Geo inputs | FORCE 2020 logs; Sodir tops (Troll West) | geo | `geo_inputs_check.py` | 17 of 17 | #109–#111, #113 |
| TC-05 Well inputs | FORCE 2020 positions (Troll West) | well | `well_inputs_check.py` | 12 of 12 | #118, #119 |
| TC-06 Production history | Norne per-well history | well | `history_check.py` | 7 of 7 | #123, #124 |
| TC-07 File data | USGS SEG-Y; Norne grids; Sodir reports and photos | catalog, geo | `file_data_check.py` | 12 of 12 | #128, #129 |
| TC-08 The whole study | Troll West, all of the above | all, deck builder, Flow | `whole_study_check.py` | 20 of 20, then 5 of 5 | #133 |
| TC-09 Volve's raw data | Equinor's Volve extract (102 files); Volve's deck for its gaps | all, deck builder, Flow | `volve_raw_check.py` | 32 of 32, then 3 of 3 | #186–#193, #201–#203, #207, #209 |

The five engine scenarios (SPE9 loop, geo static view, initialisation view, review loops, history matching on Norne) are in their own section below.
