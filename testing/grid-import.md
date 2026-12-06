# Bring your own geo model

A grid made in other software (Petrel, RMS, ResInsight, resqpy) imported as the study's geo model (#151): GRDECL,
EGRID with its INIT, or RESQML 2.0.1. The import checks it (units, orientation, active cells, porosity and
permeability ranges, faults, wells against the grid) in a QC report, and the res, well and deck steps work on it as on
a grid the geo modeler built.

## Norne, scripted

Norne's deck (opm-tests) includes its grid as Petrel exported it: the geometry (`IRAP_1005.GRDECL`), ACTNUM, the
faults and their multipliers, and the property files. The script makes two studies from the deck: `NORNE_D`, every
model rebuilt from the deck, and `NORNE_G`, the same but with its geo model imported from those grid files with
`arsnt geo import` (with the deck's MINPV 500 and PINCH 0.001). Both decks are initialised in Flow and compared.

```bash
testing/grid_import_check.py --fields norne      # about 45 s; --keep keeps the workspace
```

Passed when the import's QC has no failing finding and both decks start the same: active cells, PORV, DEPTH,
EQLNUM, FIPNUM, initial pressure, saturations and RS, and fluids in place in the field and in every region. The
script doesn't accept either initial state: it compares Flow's initialisation of both.

**Last run (2026-12-06): 29 of 29.** The import: 46 × 112 × 22, 44,927 active cells, pore volume 673.3 million rm³,
61 faults, QC 14 pass and 2 warnings (74 thin active cells; layer 4 has no active cells). Both decks: 44,431 active
cells after MINPV, every compared array and every in-place volume equal (largest difference 0).

What differs on purpose: arrays Norne's deck makes with edits (PERMY and PERMZ by COPY and MULTIPLY, MULTREGT)
aren't in its grid files; they change flow, not the initial state. The import fills PERMY = PERMX and
PERMZ = 0.1 × PERMX and says so.

## Volve, scripted

Volve's deck includes its grid as RMS exported it (`GRID_postF1B_Nov2013_locupd_12112013.grdecl`, ACTNUM, faults,
PHIF, KLOGH, PERMZ, the region arrays). Needs Volve's model (the data library: `source arsnt-data.env`, or
`arsnt samples fetch volve --from …`):

```bash
testing/grid_import_check.py --fields volve        # about 3 min
```

The deck then edits the exported grid in its GRID section: four `ADDZCORN` files move corners of fault blocks and
contacts, and `MULTIPLY` and `EQUALS` change PERMX. Those edits aren't in the export, so they aren't in the import.
The script finds the `ADDZCORN` files in the deck and then requires the same active cells, PORV, DZ and regions,
and reports the cells at another depth and what follows from them (pressure, RS, fluids in place) as notes, not
failures.

**Last run (2026-12-06): passed (with Norne, 50 of 50).** The import: 108 × 100 × 63, 386,892 active cells, pore
volume 120.8 million rm³, QC 11 pass, 3 warnings, no failure. Both decks: 183,545 active cells after MINPV, PORV,
DZ, PORO and the regions equal everywhere; 2,862 cells (1.6 %) at another depth, by +20 to −10 m, the corner moves
of the deck's ADDZCORN averaged over each cell; from them initial pressure differs by up to 1.1 % and RS by up to
4.1 % in those cells, and fluids in place by at most 4e-4 in any region.

## RESQML: the CompStrat fluvial-deltaic sector model

An open model from Chevron's computational stratigraphy work (Li, Li, Wen and Sun, SPE Journal 2023,
doi:10.2118/212244-PA), on [Mendeley Data](https://data.mendeley.com/datasets/rs38hnh5ft/2) under CC BY 4.0, exported
by Petrel 2022 three ways: RESQML 2.0.1, EGRID with a GRDECL property file, and GRDECL. Download
`CompStratFluvialDeltaicModel.zip` (131 MB, sha256 `4de7b6b5…86f1`) and unpack it (840 MB).

```bash
arsnt geo import FluvialDeltaSector.epc --name CS_RESQML      # RESQMLv2/; about 2 min, 6.5 GB of memory
```

**Last run (2026-12-06), passed:**

| Check | Result |
| --- | --- |
| The RESQML package imports | 40 × 40 × 2801 (4,481,600 cells), z up (elevations) turned into depth, permeability from m² to mD |
| Cells without values made inactive | 2,529 (NaN in RESQML, −9999 in the Eclipse files): 4,479,071 active, the readme's "defined cells" |
| The same grid as its EGRID export | corner points equal in map coordinates (the EGRID is in MAPAXES axes with y to the south, j numbered the other way), PORO equal to 5e-7 |
| The QC report | 11 pass, 2 warnings (3.9 million cells thinner than 1 cm: 2,801 layers in 18 m; the last layer has no active cell), 6.5 MB |
| The static view | not made on a 14.6 GB laptop: OPM Flow needs about 12 GB for this grid; the import says so and how to make it later |

Before the memory check, Flow's dry run of this grid was stopped by the kernel's OOM killer, and the session that
started it with it.

## By hand, from a terminal

```bash
arsnt geo import IRAP_1005.GRDECL ACTNUM_0704.prop FAULT_JUN_05.INC FAULTMULT_AUG-2006.INC PORO_0704.prop \
  NTG_0704.prop PERM_0704.prop EQLNUM_0704.prop FIPNUM_0704.prop --name NORNE_Geo --units METRIC --minpv 500 --pinch 0.001
```

You should see the grid size, the active cells, the pore volume, the faults, and the QC report's path. Open the
report: the Grid, Properties, Faults, Wells, Volumes and Files sections, each with its findings. `arsnt results open
--geo <version id>` opens the static model in ResInsight.

## With Claude

In a study whose grid files are filed (`data load`, format `grid`): "use the grid from Petrel for the geo model".
The geo modeler imports it (`study build geo <study> --import`), says what the QC found, and the study goes on to the
res model; region arrays in the grid (EQLNUM, SATNUM, FIPNUM) are offered to it.
