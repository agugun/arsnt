Six real files are kept byte for byte, catalogued by kind, found by the geo modeler, and open in their readers: all 9 checks pass (8 December 2026).

**Data.** A VSP of well 15/9-F-15 A, SEG-Y as recorded; Volve's Hugin top and Seabed depth horizons (the Seabed export holds two horizons, depth and time); Norne's NORNE_ATW2013.EGRID and IRAP_1005.GRDECL (OPM, ODbL); Volve's plan for development and operation, the PUD (PDF). No open image with clear terms is in the library, so the image path stays with the unit tests. Case folder: files.

**Process.** One study, FILES_REAL, its inbox the six files by category (`arsnt verify TC-07`, or testing/file_data_check.py): load the inbox, then check the catalog, study_files by category, the SEG-Y inspection against segyio, and that each stored file opens.

| Check | Result |
|----|----|
| Stored: each file catalogued in its folder (seismic, surfaces, grids, documents), byte for byte with its sha256 | pass: 6 files |
| Read back: study_files by category lists each | pass: 1, 2, 2 and 1 |
| Read back: the SEG-Y inspection matches segyio | pass: 312 traces, 1,997 samples, 0.25 ms |
| Consumed: the geo modeler finds the grids and surfaces | pass: 4 of 4 |
| Consumed: every stored file opens | pass: the VSP in segyio; the Hugin top and the Seabed's 2 horizons in ARSNT's reader; the EGRID (46 × 112 × 22, 44,431 active) and the GRDECL in opm.io; the PUD's PDF signature |

**Found and fixed.** A file couldn't be tied to a well; now an inbox folder named after one of the study's wells does it ([<u>\#128</u>](https://github.com/agugun/arsnt/issues/128)); SEG-Y inspection needed segyio, which wasn't a dependency, and failed silently ([<u>\#129</u>](https://github.com/agugun/arsnt/issues/129)).
