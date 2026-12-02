The fluid modeler tunes a NeqSim EOS to your lab data and generates the black-oil tables with our own depletion-plus-separator method. NeqSim 3.29 runs here, but its built-in Eclipse exporter is not used: in testing its bubble point (78.6 bar) contradicted its own saturation-pressure result (168 bar) and its PVTO repeated Rs rows.

**Pipeline**

1. **Ingest.** From the study's selected lab sample (loaded by the data manager) or an Excel lab report: composition C1 to C6 plus C7+ (MW, SG), reservoir temperature, Psat, CCE, DL, separator test with field stage pressures and temperatures, oil viscosity, water salinity. Output: `fluid_input.json` plus a list of gaps.
2. **Lab data QC (before any EOS work).** Composition sums to 100%; C7+ MW and SG are plausible; CCE Y-function is linear; DL Bo and Rs are consistent and its mass balance closes.
3. **Characterise.** You choose the options per fluid model, recorded in its spec: EOS (Peng-Robinson, PR78 or SRK, with or without volume shift), C7+ splitting method, number of pseudo-components after lumping, and viscosity model. Defaults: Peng-Robinson with volume shift, 6 pseudo-components.
4. **Tune in stages automatically, each recorded before and after. The agent stops and asks you only if a match misses tolerance; you review the result in the final QC report.**
   - Psat: methane / C7+ binary interaction coefficient (built). C7+ molar mass was tested first but moved Psat only 117–142 bar on the demo oil, too little leverage.
   - Bo, Rs, density: volume shift and binary interaction parameters. Currently checked against tolerance, not yet tuned.
   - Viscosity: LBC coefficients. Currently checked against tolerance, not yet tuned.
5. **Generate black-oil tables.**
   - PVTO: deplete the tuned fluid as in a DL; flash each step's oil through the separator train for Rs and Bo; compress each saturated oil for the undersaturated rows.
   - PVDG: from the equilibrium gas at each step, extended above Psat to cover the full pressure range.
   - PVTW: NeqSim water at the stated salinity. DENSITY: stock-tank oil, gas and water.
   - RSVD/PBVD: from depth data if provided, otherwise constant with the assumption logged.
6. **Validate.** Fluid rules (Validation layers) plus a one-cell OPM deck as a smoke test.
7. **QC report.** The standard QC notebook, executed for every version (its HTML export is the report): lab data checks, phase envelope, lab points over model curves for CCE, DL (on the lab's own steps) and viscosity with error tables, and the black-oil tables as stored, checked for what OPM needs. Findings pass, warn or fail.
8. **Write draft, move to `qc_ready`, wait for approval.**

**Default tolerances:** Psat ±2%, Bo ±2%, Rs ±3%, oil viscosity ±10%.
