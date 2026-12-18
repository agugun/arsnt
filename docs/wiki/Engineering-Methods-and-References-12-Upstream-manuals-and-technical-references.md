Version selection: use [<u>OPM reference-manual releases</u>](https://github.com/OPM/opm-reference-manual/releases) (including 2026.04), the [<u>NeqSim manual index</u>](https://equinor.github.io/neqsim/REFERENCE_MANUAL_INDEX.html), [<u>SciPy least_squares</u>](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.least_squares.html) and [<u>ResInsight documentation</u>](https://opm.github.io/ResInsight-UserDocumentation/). The package declares minimum NeqSim 3.29 and optional OPM bindings 2025.10, not exact installed dependency versions; use the release report or installed environment to reproduce a run. The ARSNT 1.2.0 [<u>engineering report</u>](https://github.com/agugun/arsnt/releases/download/v1.2.0/arsnt-verify-1.2.0.md) records Flow 2026.10, opm-tests 3cc7aa8 and Ubuntu 24.04.5 LTS. The separate [<u>agent report</u>](https://github.com/agugun/arsnt/releases/download/v1.2.0/arsnt-agents-1.2.0.md) identifies the pre-tag build used for the client tests.

[<u>OPM Flow Reference Manual</u>](https://opm-project.org/?page_id=955) — black-oil formulation, deck keywords, well models, initialization and numerical methods. Use the release-matched manual; the landing page links versions.

[<u>NeqSim Reference Manual</u>](https://equinor.github.io/neqsim/manual/neqsim_reference_manual) — thermodynamic models, characterization, phase equilibrium and flash operations. The Developer Guide documents NeqSim 3.29; use matching documentation or tagged source where available.

[<u>GSTools ordinary kriging documentation</u>](https://geostat-framework.readthedocs.io/projects/gstools/en/stable/examples/05_kriging/01_ordinary_kriging.html) — covariance-based spatial estimation and variogram/kriging options. Select the installed library version rather than assuming the stable site matches the tested release.

Peaceman, D. W. (1978). Interpretation of Well-Block Pressures in Numerical Reservoir Simulation. Society of Petroleum Engineers Journal, 18(3), 183–194. DOI: [<u>10.2118/6893-PA</u>](https://doi.org/10.2118/6893-PA).

Peng, D.-Y. and Robinson, D. B. (1976). A New Two-Constant Equation of State. Industrial & Engineering Chemistry Fundamentals, 15(1), 59–64. DOI: [<u>10.1021/i160057a011</u>](https://doi.org/10.1021/i160057a011).

Aziz, K. and Settari, A. (1979). Petroleum Reservoir Simulation. Applied Science Publishers.

Chen, Z., Huan, G. and Ma, Y. (2006). Computational Methods for Multiphase Flows in Porous Media. SIAM.

For release-specific behavior, use the companion guides, actual source and configuration, and verification reports. Consult matching dependency versions. This guide intentionally avoids reproducing upstream solver or thermodynamic derivations. Update ARSNT-specific methods, assumptions, QC and evidence when implementation changes.
