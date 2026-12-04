Twelve real files are kept byte for byte, catalogued by kind and well, found by the geo modeler, and open in their readers: all 12 checks pass.

**Data.** A SEG-Y line from USGS Open-File Report 99-449 (Gulf of Mexico, 1997; 334 traces, 8,000 samples at 0.5 ms); Norne's EGRID and GRDECL; Sodir's 31/2-5 SCAL and 15/12-4 PVT reports (PDF); three core photos of 31/2-5 in an inbox folder named `31_2-5/`, with its wellhead from Sodir FactMaps; and Troll West's Sognefjord and Fensfjord surfaces in IRAP and ZMAP, derived from TC-04's geo model (no real open non-Volve surface was found). No real open Word document was found.

**Process.** `testing/file_data_check.py`: load the inbox, then check the catalog, `study_files` by category and by well, the SEG-Y inspection against segyio, and that each stored file opens (segyio; `opm.io` for EGRID and GRDECL; headers and signatures for the rest; ResInsight isn't used by the script).

| Check | Result |
| --- | --- |
| Stored: each file in `data/<category>/`, byte for byte, sha256 catalogued | pass (12 files) |
| Stored: the core photos tied to 31/2-5; `study_files(well="31/2-5")` finds them | pass |
| Read back: `study_files` by category; the SEG-Y inspection matches segyio | pass |
| Consumed: the geo modeler finds the grids and surfaces; every file opens | pass: Norne 46 × 112 × 22, 44,431 active |

**Found and fixed.** A file couldn't be tied to a well; now an inbox folder named after one of the study's wells does it ([#128](https://github.com/agugun/arsnt/issues/128)); SEG-Y inspection needed segyio, which wasn't a dependency, and failed silently ([#129](https://github.com/agugun/arsnt/issues/129)).
