All seven data-management cases pass on their latest runs (TC-02, TC-04 to TC-08 on 8 December 2026). In 1.0 (#267) the library keeps only data with clear terms: TC-01 and TC-03 were removed (no open PVT or SCAL report has them), TC-04, TC-05, TC-07 and TC-08 moved to Volve, and SPE3 and SPE10 Model 2 were added. The 24 issues they found in 0.5.0 were filed and fixed then; in 0.6.0 Volve's deck passes (#92, #93), and Volve's raw data found 13 more, all fixed (#186–#193, #201–#203, #207, #209).

| Case | Data | Modeler | Script (`testing/`) | Last result | Issues found |
| --- | --- | --- | --- | --- | --- |
| TC-02 Study input from a deck | SPE1, SPE3, SPE9, Norne (opm-tests); Volve | all four, deck builder | `deck_study_check.py` | SPE1, SPE3, SPE9, Norne 148 of 148 (8 December 2026); Volve 35 of 35, then 6 of 6 after its initial states are accepted (passes with its drops named) | #90, #91; #92, #93 (fixed in 0.6.0) |
| TC-04 Geo inputs | Volve: OpenWorks picks, EDM, LAS, depth horizons | geo | `geo_inputs_check.py` | 8 of 8 (on Volve) | #109–#111, #113 |
| TC-05 Well inputs | Volve: EDM, perforations, production workbook | well | `well_inputs_check.py` | 5 of 5 (on Volve) | #118, #119 |
| TC-06 Production history | Norne per-well history | well | `history_check.py` | 7 of 7 | #123, #124 |
| TC-07 File data | Volve's VSP, horizons and PUD; Norne's grids | catalog, geo | `file_data_check.py` | 9 of 9 | #128, #129 |
| TC-08 The whole study | Volve's raw data; its gaps from Volve's deck | all, deck builder, Flow | `whole_study_check.py` | 18 of 18 | #133 |
| TC-09 Volve's raw data | Equinor's Volve extract (102 files); Volve's deck for its gaps | all, deck builder, Flow | `volve_raw_check.py` | 32 of 32, then 3 of 3 | #186–#193, #201–#203, #207, #209 |
| SPE3-ECL SPE3 against Eclipse | SPE3 (opm-tests) and its Eclipse run | all, deck builder, Flow | arsnt verify SPE3-ECL | field oil −0.03 % against Eclipse | — |
| SPE10 SPE10 Model 2 rebuilt and run | SPE10 Model 2 (opm-tests), 1.1 million cells | all, deck builder, Flow | arsnt verify SPE10 | not yet run to its end: OPM Flow 2026.04 refuses its saturation end-points, the original deck's too | OLDTRAN dropped (#267) |

The eight engine scenarios (SPE9 loop, geo static view, initialisation view, review loops, history matching on Norne, forecast scenarios, the study report, bring your own geo model) are in their own section below.
