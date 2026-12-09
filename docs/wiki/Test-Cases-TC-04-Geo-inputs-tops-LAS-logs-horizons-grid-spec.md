Volve's real picks, surveys, logs and depth horizon build a Hugin geo model whose top lies within 0.5 m of its tops on average: all 8 checks pass (8 December 2026).

**Data.** Volve's raw data (Equinor's open licence): the OpenWorks well picks, the Landmark EDM export (wells and definitive surveys), every petrophysical LAS of the extract (15/9-F-1 C, F-11, F-12, F-14) and the Hugin's depth horizons. One file is an engineer's: VOLVE\_GEO's geo.json (Hugin top to base, 10 layers, 100 m cells a kilometre around the F wells' Hugin picks, the top from its depth horizon). Case folder: volve-geo.

**Process.** Two studies (`arsnt verify TC-04`, or testing/geo\_inputs\_check.py): GEO\_INPUTS takes the picks, EDM and the LAS files as they came; VOLVE\_GEO what a geo model of the Hugin needs, and builds it.

| Check | Result |
| --- | --- |
| Tops: stored and read back, each pick's x, y and TVDSS as in the export | pass: 320 picks, 34 wells, 16 surfaces |
| Tops: the picks left out (eroded, faulted out, not reached, crossed again) said | pass: 89 rows |
| Logs: each LAS stored byte for byte, tied to its well | pass: 7 files, 4 wells |
| Logs: porosity looked for per well | pass: F-1 C and F-12 have it (PHIF); F-11 and F-14 have none in the extract, and that is said |
| VOLVE\_GEO: geo ready, and built | pass: 45 × 47 × 10, pore volume 214.2 million rm³ |
| Consumed: the Hugin top from its depth horizon, how far it is from the tops said | pass: +0.5 m from its 17 tops on average, 9.8 m at most (F-1 C) |
| Consumed: logs in MD placed in TVD with EDM's surveys, porosity from PHIF | pass: F-1 C 2836–3071 m TVD, F-12 2782–2999 m |

The geo QC notebook flags one fail (11 pass, 3 warn): the case checks the build; the QC finding is the engineer's to read.

**Found and fixed** before 1.0, on the earlier wells: a published tops workbook wasn't read as tops (#109); the QC compared tops at the cell centre, not the pick (#110); without contacts the whole pore volume was called hydrocarbon (#111); tops of wells outside the grid pulled the surfaces off (#113).
