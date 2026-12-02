The res modeler (reservoir engineer) builds the dynamic model on one geo version's grid: everything that sets how fluids flow and where they start. A deck takes four approved models, and the res version must be defined on the deck's geo version.

**Pipeline**

1. **Read.** The geo version (grid size, zones, layer depths), contacts and datum pressure from the study data, the SCAL from the study's SCAL workbook (`data_scal`, loaded by the data manager from `arsnt res template`'s format: rock types per SATNUM as Corey parameters or measured SWOF/SGOF, with their source), else the `scal` of `res.json` or geo.json, and the engineer's rock and region choices.
2. **Build.**
   - SWOF and SGOF per SATNUM: Corey parameters (the defaults used are listed in the assumptions) or measured tables.
   - ROCK per region; contacts and datum per EQLNUM (they feed EQUIL).
   - Region arrays SATNUM, EQLNUM, FIPNUM, ROCKNUM by geo zone or layer range, written as arrays on the geo grid; SWATINIT from imported decks.
   - Analytical aquifers (Fetkovich, or Carter-Tracy with the built-in influence table) with their connections to grid faces: a face alone is that edge of the grid, narrowed by i, j, layers or a geo zone. The datum defaults to the OWC and the initial pressure to equilibrium. The deck builder renders AQUDIMS, AQUFETP, AQUCT and AQUANCON, and adds AAQR, AAQT and AAQP per aquifer to the summary.
3. **Validate.** Res rules (Validation layers), checked against the geo grid.
4. **QC notebook.** `res_qc.ipynb` runs on the geo version's static view, which is now made before QC, with this version's regions, so it sees PORV, DEPTH, SATNUM, EQLNUM and FIPNUM as Flow does on any grid. It checks the SCAL end points per SATNUM, the mobile oil window, kro at connate water in SWOF against SGOF, SGOF within 1 - Swc, and Pcow. It checks the region values against the tables, flags unused tables, and gives pore volume per region. It places the datum and contacts against the cells' faces, checks the rock compressibility range, and checks that aquifer connections are on active cells, with each aquifer's size against the reservoir. Investigation notebooks and `run_qc_notebook` work as for fluid, geo and well. An imported deck's AQUFETP, AQUCT and AQUANCON become its res model's aquifers; other aquifer forms stay passthrough.
