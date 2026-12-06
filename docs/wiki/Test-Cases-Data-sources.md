All public; none is committed to the repository. ARSNT downloads them from their sources into `~/.local/share/arsnt/samples/` (arsnt samples list -v: each data set's source, licence and credit; arsnt samples verify checks every file), the OPM decks too, in `opm-tests/` (`arsnt samples fetch; --from installs from a local copy`).

| Source | What was used | Licence | Cases |
| --- | --- | --- | --- |
| [Sodir FactPages](https://factpages.sodir.no) wellbore documents | PVT reports 15/12-4 (Statoil Lab, 1984) and 31/2-14 (GECO); SCAL report 31/2-5 (Core Laboratories UK) | NLOD; reports may carry third-party rights | TC-01, TC-03, TC-07, TC-08 |
| Sodir FactMaps | 31/2-5 wellhead and KB; core photos of 31/2-5 (cores 7, 15, 28); wellbore histories (contacts) | NLOD | TC-07, TC-08 |
| [FORCE 2020 dataset](https://zenodo.org/records/4351156) (Zenodo) | LAS logs of 118 North Sea wells (six Troll West wells used); Sodir's formation tops for them | NLOD 2.0 (logs); record CC BY 4.0 | TC-04, TC-05, TC-07, TC-08 |
| [OPM opm-tests](https://github.com/OPM/opm-tests) | SPE9 and Norne decks; Norne's EGRID, GRDECL, EQUIL and Eclipse run (history vectors) | ODbL (Norne) | TC-02, TC-03, TC-06, TC-07 |
| [Equinor Volve](https://www.equinor.com/energy/volve-data-sharing) | VOLVE\_2016 reservoir model deck; the raw data: the production workbook, OpenWorks picks, perforations and horizons, the EDM export, LAS logs, the VSP (an extract of 102 files) | Volve licence (CC BY 4.0 based; credit Equinor and partners; not for sale) | TC-02, TC-09 |
| [USGS Open-File Report 99-449](https://pubs.usgs.gov/of/1999/of99-449/) | SEG-Y line 4, Bryant Canyon, Gulf of Mexico (1997) | US Government work, public domain | TC-07 |

**Prepared by hand** (scripts in `arsnt/samples/derived.py, run by arsnt samples derive`): the typed PVT workbooks (`type_pvt_15_12_4.py`, `type_pvt_31_2_14.py`, with a derived C10+ density); the typed SCAL tables and their Corey fit (`type_scal_31_2_5.py`, `fit_corey_31_2_5.py`); the Troll West log interpretation (PHIE, VSH, PERM) and surveys (`interpret_force_31_2.py`, `troll_well_tables.py`); Norne's history as a plain table (`norne_history_table.py`); Troll surfaces as IRAP and ZMAP (`troll_surfaces.py`); and an engineer's development plan (`troll_development_plan.py`).
