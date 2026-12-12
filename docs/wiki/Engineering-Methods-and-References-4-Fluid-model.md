## 4.1 Equation of state and equilibrium

**UPSTREAM REFERENCE. The [<u>NeqSim Reference Manual</u>](https://equinor.github.io/neqsim/manual/neqsim_reference_manual) and [<u>Flash Calculations Guide</u>](https://equinor.github.io/neqsim/thermo/flash_calculations_guide.html) describe cubic EOS, mixing rules, characterization and equilibrium calculations. Peng and Robinson (1976) is the original PR EOS reference. ARSNT delegates thermodynamic calculations to NeqSim.**

## 4.2 Lab data and black-oil tables

![Engineering Methods and References illustration 2](images/engineering-methods-and-references-002-4689621da1ff.png)

*Figure E-2. Fluid characterization, laboratory tuning and black-oil table generation.*

ARSNT accepts a structured lab workbook with composition, reservoir conditions and available CCE, differential liberation and viscosity data. The modeler characterizes the fluid, tunes saturation pressure and generates black-oil tables using the documented depletion-plus-separator method. With incomplete lab data, an explicitly selected analogue may be recombined to match the available GOR target; assumptions must remain visible.

**DOCUMENTED IMPLEMENTATION.** ARSNT uses NeqSim for fluid characterization and saturation-pressure tuning and its own depletion-plus-separator export for black-oil tables. The Developer Guide documents Peng–Robinson options, C7+ splitting and default six pseudo-components. With DL data, a Bo/Rs tolerance miss triggers optional EOS regression to DL and Psat; a viscosity miss with at least five valid oil-viscosity observations triggers LBC regression. With no DL, available separator GOR and Bo at bubble point can drive light-end recombination and EOS regression. Density is not a separate fitting target in this tuning path. Source: [<u>arsnt/servers/pvt_server.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/servers/pvt_server.py#L120-L189). PVTO, PVDG, PVTW and DENSITY are among the output keywords. Analogue composition/recombination may be used where lab data are incomplete, with assumptions recorded. A black-oil table is an approximation to the phase behavior, not a compositional reservoir model.

**REVIEW.** Compare Psat, Bo, Rs and viscosity against independent measurements where available. The documented default tolerances are Psat ±2%, Bo ±2%, Rs ±3% and oil viscosity ±10%; consult the installed configuration. Check table monotonicity and phase coverage, density plausibility and extrapolation. Missing lab observations make some tests not applicable, not passed evidence. Retired TC-01 and TC-03 should not be cited as current independent PVT/SCAL validation.
