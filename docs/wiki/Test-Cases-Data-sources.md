![Test Cases illustration 3](images/test-cases-003-4be4d699c99c.png)

*Figure T-3. Benchmark data coverage.*

All open data with clear terms, to share with its credit; none is committed to the repository. ARSNT downloads them from their sources into `~/.local/share/arsnt/samples/` (arsnt samples list -v: each data set's source, licence and credit; arsnt samples verify checks every file), the OPM decks too, in `opm-tests/` (`arsnt samples fetch; --from installs from a local copy`; Volve's deck and raw data come from Equinor's share on Databricks with a person's own login, arsnt samples fetch volve volve-raw --databricks \<profile\>, after Get instant access to the Volve Data Village listing (#271), or --from a copy).

| Source | What was used | Licence | Cases |
|----|----|----|----|
| [<u>OPM opm-tests</u>](https://github.com/OPM/opm-tests) | SPE1, SPE3, SPE9, SPE10 Model 2 and Norne decks; Norne's EGRID and GRDECL; the Eclipse runs of Norne (its history vectors too) and SPE3 | ODbL; SPE10's properties public domain (Christie and Blunt, SPE 72469) | TC-02, TC-06, TC-07, NORNE-ECL, SPE3-ECL, SPE10 |
| [<u>Equinor Volve</u>](https://www.equinor.com/energy/volve-data-sharing) | VOLVE_2016 reservoir model deck; the raw data: the production workbook, OpenWorks picks, perforations and horizons, the EDM export, LAS logs, the VSP (an extract of 102 files) | Volve licence (CC BY 4.0 based; credit Equinor and partners; not for sale) | TC-02, TC-04, TC-05, TC-07, TC-08, TC-09 |

Made by ARSNT from these: Norne's history as a plain monthly table (`arsnt samples derive`, in `arsnt/samples/derived.py`). The rest of a case's input that isn't original is made by the case's own code, and its MANIFEST.csv says how: Volve's EDM wells and surveys tied to the picks, its perforations and production in a study's form (derived), and, in TC-08 only, what Volve's raw data lacks, taken from its deck (reverse-engineered: from a simulation deck, not measured).

## Case folders

`arsnt samples cases build --to <folder>` writes one folder per case: its inbox (one per study where a case has several), ready to copy into a new study's inbox; `reference/` with the results it is compared with; a README with the commands and the numbers to expect; and MANIFEST.csv, each file's provenance, source, licence, sha256 and how it was made.

A rebuild is exact: the same sample data gives the same bytes, README.md and MANIFEST.csv included. ARSNT keeps the sha256 of every file of the opm-tests cases (spe1, spe3, spe9, spe10, norne) and of TC-07's `files` in `arsnt/samples/cases.json`, so anyone can check that a folder they built is the one these cases were verified on: `arsnt samples cases check --to <folder>` (or `build --check`) says each case matches, or names each file changed, missing or not in the case. A case needs only its own opm-tests folders, and `arsnt samples verify` reports a file edited in the opm-tests checkout. The Volve cases join when their data can be fetched (#271).

| Folder | Case | Input | Provenance |
|----|----|----|----|
| spe1 | TC-02, the SPE1 sample study (recommended to start) | SPE1CASE1.DATA | original |
| spe3 | TC-02, SPE3-ECL | SPE3CASE1.DATA; Eclipse's run in reference/ | original |
| spe9 | TC-02, the SPE9 sample study | SPE9.DATA and its two includes | original |
| spe10 | SPE10, the SPE10 sample study | SPE10-MOD02-01.DATA and its properties | original |
| norne | TC-02, NORNE-ECL, the Norne sample study | NORNE_ATW2013.DATA and its 103 includes; Eclipse's run in reference/ | original |
| volve-geo | TC-04 | GEO_INPUTS: picks, EDM, LAS; VOLVE_GEO: picks, EDM, two wells' LAS, the Hugin horizons, geo.json | original; geo.json the engineer's |
| volve-wells | TC-05 | EDM, perforations, production workbook | original |
| files | TC-07 | the VSP, two horizons, Norne's EGRID and GRDECL, the PUD | original |
| volve-whole | TC-08 | the raw data; EDM's wells and surveys tied to the picks, perforations and production in a study's form; geo.json, wells and perforations from the deck | original, derived, reverse-engineered |

A sample study's inbox is its case folder's inbox: `arsnt study init <name> --sample <sample>` fills it from the same definition. The opm-tests files each case reads are recorded with ARSNT (`arsnt/samples/case_sources.json`, written by `arsnt samples cases build --record`), and `arsnt samples fetch --for <sample>` fetches only those: SPE1 one 12 KB deck, Norne 60 MB rather than all of opm-tests.
