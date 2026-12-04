Troll West's real logs and tops build a geo model whose surfaces honour the tops within 3.6 m: all 17 checks pass.

**Data.** Six Troll West wells (31/2-1, -7, -8, -9, -10 and the deviated -21 S) from the FORCE 2020 LAS files: raw GR, RHOB, NPHI, resistivity and sonic, in MD from the rig floor, with each sample's position (Z\_LOC = TVDSS). No porosity, permeability or shale volume log. Sodir's formation tops for all 118 FORCE wells (Well identifier, Surface, X, Y, Z negative, MD).

**Process.** Two studies (`testing/geo_inputs_check.py`). **As delivered:** the LAS files and the tops workbook as they came. **Interpreted by hand** (`interpret_force_31_2.py`, derived): PHIE from density porosity, VSH from GR, PERM from a generic transform, and a survey per well from the LAS positions; `geo.json` with Sognefjord, Fensfjord and Krossfjord tops, 10 + 10 layers, 125 m cells.

| Check | Result |
| --- | --- |
| Stored: each LAS byte for byte, sha256 catalogued | pass (6 of 6) |
| Read back: `log_stats` and `log_samples` against lasio, every curve | pass |
| Tops workbook read as published (Z as elevation, the 4 formations picked twice said) | pass: 67 rows for the six wells |
| Gaps: no porosity log is required, per well; tops outside the grid named | pass |
| Consumed: geo built (64 × 200 × 20); logs in MD placed with the surveys; outside wells left out | pass |
| QC: surfaces honour the tops at each pick; model honours the upscaled logs | pass: largest misfit +3.6 m |
| No contacts: the pore volume reported, no HCPV, and said | pass |

**Found and fixed.** Sodir's tops workbook wasn't read as tops ([#109](https://github.com/agugun/arsnt/issues/109)); the QC compared tops at the cell centre, not the pick, +15.5 m on a 0.1 m/m dip ([#110](https://github.com/agugun/arsnt/issues/110)); without contacts the whole pore volume was called hydrocarbon ([#111](https://github.com/agugun/arsnt/issues/111)); tops from 112 wells outside the grid pulled the surfaces off by up to 1,680 m ([#113](https://github.com/agugun/arsnt/issues/113)). At 250 m cells the grid itself misses 31/2-21 S by 10.4 m, so the case uses 125 m.
