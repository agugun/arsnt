Volve's EDM export, perforations and production workbook give each well its wellhead, survey, type and perforations: all 5 checks pass (8 December 2026).

**Data.** Volve's raw data: EDM.XML (the wells, their wellheads and KB, the definitive surveys in metres, TVDSS), the OpenWorks perforations and the daily production workbook (each well's type and phase). Nothing typed in by hand. Case folder: volve-wells.

**Process.** One study, WELL\_INPUTS (`arsnt verify TC-05`, or testing/well\_inputs\_check.py): load the three files, read them back, and let the well modeler take each completed well's trajectory.

| Check | Result |
| --- | --- |
| Wells: every named wellbore of EDM with its wellhead and KB | pass: 31 wells; 28 unnamed wellbores left out and said |
| Surveys: the definitive surveys stored and read back as EDM gives them | pass: 4,452 stations, 26 wells |
| Type and phase from the production workbook | pass: 15/9-F-12 producer, F-4 and F-5 injectors |
| Perforations: stored, the undated ones from the well's first production | pass: 44 intervals, 9 wells |
| Consumed: the well modeler reads them, a trajectory for each completed well with a survey | pass: 9 wells, 9 trajectories |

What the data lacks is said, not filled: wells that produce with no perforation in the export (F-1 C, F-11, F-12, F-14, F-15 D), and perforated wells with no production (B-6, A-15, C-2H: other platforms; F-11 B, F-1 B).

**Found and fixed** before 1.0, on the earlier wells: a wellhead list wasn't read as a wells table, and any type but INJECTOR was taken as a producer (#118); inclination/azimuth surveys started at x = 0, y = 0 without a wellhead and lay one KB below TVDSS (#119).
