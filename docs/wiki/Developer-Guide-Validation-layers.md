Data passes four gates before a simulation runs: the modeler's own validator, the server's re-run of it, your review, and the deck builder's cross-model checks.

| Layer | Owner | Checks |
| --- | --- | --- |
| Fluid | Fluid modeler, re-run by data server | PVTO: Rs and Bo rise along the saturated line; Bo falls and oil viscosity rises above Pb; undersaturated branch at least for the highest Rs. PVDG: Bg falls and gas viscosity rises with pressure. PVTW, DENSITY plausible. RSVD/PBVD within table ranges. One table set per PVTNUM. |
| Geo | Geo modeler, re-run by data server | Array length = nx·ny·nz; porosity and NTG in 0–1; permeability ≥ 0; ACTNUM 0/1. PVTNUM numbered from 1 with no gaps. Faults and fault multipliers on existing cells and faults. |
| Res | Res modeler, re-run by data server | Region arrays as long as the geo grid, integers numbered from 1 with no gaps; SWATINIT in 0–1. SWOF/SGOF per SATNUM monotonic with zero end points, kro at connate water consistent between them; a table for every SATNUM used. ROCK present; contacts for every EQLNUM, datum within the grid. Aquifer connections inside the grid. |
| Well | Well modeler, re-run by data server | Unique names ≤ 8 characters; group tree rooted at FIELD, no loops. TVD ≤ MD, perforations inside the trajectory. Event dates not before start. Each control mode has its required values; THP control has an existing VFP table. Injectors have a rate; producers a BHP limit in prediction. |
| QC notebook | Modeler, for your review | Fluid, geo and well: pass / warn / fail findings beyond the rules (lab vs model, logs vs model, volumes the deck applies vs measured, and more); they don't block, they go to the reviewer. |
| Human review | You | QC report and findings; approve or reject with a comment. |
| Cross-model | Deck builder | Same unit system; PVT pressure range covers initial pressure and BHP limits; table counts match the highest region numbers; well and res models on the deck's geo version; completions land in the grid; OPM parser passes. |

Validator results are stored in `qc_json`, so every approved version shows why it passed.
