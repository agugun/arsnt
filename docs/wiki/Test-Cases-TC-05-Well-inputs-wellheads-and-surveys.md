A wellhead list and surveys in both forms give each Troll West well its real trajectory, within 0.66 m in TVDSS: all 12 checks pass.

**Data.** The six Troll West wells of TC-04, from the FORCE 2020 position curves (`troll_well_tables.py`, derived): a wellhead list as one comes (Wellbore, Purpose EXPLORATION, Easting, Northing, KB 24–31 m; no phase); x/y/TVDSS surveys for three wells, inclination/azimuth for the other three, and the real trajectory to compare. No open non-Volve source has real perforations and controls, and these wells never produced: those wait for Volve (0.6.0).

**Process.** `testing/well_inputs_check.py`: load the three tables, read them back, and compare each well's trajectory, as the modelers take it, with the real one.

| Check | Result |
| --- | --- |
| Stored and read back: the six wellheads and 488 survey stations; originals in `data/tables/` | pass |
| Consumed: x/y/TVDSS trajectories as given | pass |
| Consumed: inc/azi trajectories across, and in TVDSS | pass: 0.2–0.4 m across, 0.03–0.66 m in TVDSS |
| Gaps: no perforations (required), no controls (reported); well not ready | pass |

**Found and fixed.** A wellhead list wasn't read as a wells table, and any type but INJECTOR was taken as a producer ([#118](https://github.com/agugun/arsnt/issues/118)); inclination/azimuth surveys started at x = 0, y = 0 without a wellhead and lay one KB (25–31 m) below TVDSS ([#119](https://github.com/agugun/arsnt/issues/119)).
