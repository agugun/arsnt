# Deck-extract packages

A study that read a deck (`arsnt data from-deck`) can be rebuilt in another workspace from its inbox alone. Export
the study's data as a package, copy the package into a study's inbox elsewhere, and use the usual commands (#329):

```bash
arsnt data export-deck SRC /media/usb            # writes /media/usb/SRC.deck-extract/
# in the other workspace
cp -r /media/usb/SRC.deck-extract <workspace>/files/studies/DST/inbox/
arsnt data load DST --complete
arsnt study build fluid DST --complete           # then geo, res, well, deck; study run; study compare
```

## What the package holds

| Path | Content |
| --- | --- |
| `manifest.json` | `format` (`arsnt-deck-extract`), `format_version` (1), the exporting ARSNT and study, the source deck's name and SHA-256, the deck spec (dates, schedule mode, passthrough keywords), the coverage report, every file with its SHA-256 and size, and the origin of every table and array. |
| `fluid/`, `res/`, `well/` | One JSON file per table, its rows exactly as the importer stored them: PVTO, PVDG, PVTW, densities, RSVD/PBVD; SWOF, SGOF, SWFN, SGFN, SOF3, rock, contacts, aquifers; wells, groups, completions (by cell, IJK), schedule events. |
| `geo/`, `res/` | `GRID.GRDECL` (corner-point decks) and one include file per cell array: the res model's arrays (SATNUM, EQLNUM, FIPNUM, ROCKNUM, SWATINIT) under `res/`, the rest under `geo/`. |
| `source/` | The source deck and the files it `INCLUDE`s, in their folder layout. Only `study compare` runs it; no model is built from it. Left out with `--no-source`. |

Paths inside the deck spec (the passthrough `INCLUDE`s of edited arrays, the source deck) are written as `{folder}`
and `{source}` and set to the new study's folders on load, so the package holds no path of the workspace it came
from.

## Provenance

Every table and array is **extracted from the deck** by OPM's parser: derived simulation input, not field or lab
measurements. The forward modelers build from measurements (a lab report, tops and logs, perforations by measured
depth), and a deck holds only their results. So the package keeps the deck's tables and arrays as extracted, and
says so, rather than writing them back as lab reports or logs. On load:

- the source file's catalog entry and the deck coverage keep the package's provenance: package, format version,
  exporting ARSNT and study, source deck name and SHA-256, and whether the source deck came along;
- a data issue says the study's data was read from the package and that none of it is a measurement;
- each model version's assumptions name the package and the source deck's SHA-256.

## Checks and refusals

`arsnt data load` (and `data check`, which keeps nothing) on an inbox with a package loads the package alone:

- each file is checked against the manifest's SHA-256 and size. A changed, missing or unknown-version package isn't
  loaded: the study's data is cleared and the reason recorded as a `required` data issue, shown by `data show` and
  by ARSNT Studio's Data Readiness;
- two packages in one inbox are refused the same way;
- other files in the inbox are listed as warnings. A study rebuilt from a deck doesn't read them;
- the warnings of a deck read directly come along: keywords carried verbatim (passthrough), a verbatim schedule,
  keywords OPM's parser tolerated or OPM Flow refuses (dropped), cells that can't be written back bit-exactly;
- without its source deck, the study builds and runs, and `study compare` says it needs the source;
- a source deck whose includes can't be copied (outside its folder, behind a `PATHS` alias, missing) is exported
  without them, and the export and the load both say which.

## Equivalence

"Equivalent" means `arsnt study compare` passes both levels, at the tolerances fixed in
[`arsnt/deck/roundtrip.py`](../arsnt/deck/roundtrip.py) (`TOL`) before any run:

| Level | What is compared | Tolerance (max relative difference, scaled by the array's largest value) |
| --- | --- | --- |
| Deck | Both decks read by OPM's parser: the grid, every table row, every cell array, the schedule (`arsnt/deck/deck_compare.py`). | 1e-9 relative for table numbers (`REL_TOL`); 1e-6 for cell arrays and end-point arrays |
| Static | INIT: PORV, PERMX/Y/Z, PORO, NTG, TRANX/Y/Z, DEPTH, DX/DY/DZ, SATNUM, PVTNUM, EQLNUM, FIPNUM, IMBNUM, end-point arrays | 1e-6 |
| Initial state | First restart step: PRESSURE, SWAT, SGAS, RS, RV | 1e-6 |
| Results | Every summary vector both runs write, at their common times (production, injection, pressure, fluids in place) | 1e-4 |

Tests: `tests/test_deck_extract.py`. SPE1's deck runs in the regular suite (kept under `tests/data`). SPE9 runs when opm-tests is
cached (`arsnt samples fetch opm-tests`, or `OPM_TESTS_DIR`), and Norne with `ARSNT_SLOW=1`. Each exports from one
workspace, moves that workspace's database and file store out of reach, and rebuilds in a new workspace.
