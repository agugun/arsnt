## 1.1 Upstream physics reference

**UPSTREAM REFERENCE. Use the [<u>OPM Flow Reference Manual</u>](https://opm-project.org/?page_id=955) for black-oil component conservation, Darcy flow, phase pressures, capillarity, PVT and well coupling. Select the manual matching the actual simulator binary; the Test Cases guide identifies Flow 2026.04 for the SPE10 run.** For the ARSNT 1.2.0 verification run, the [<u>engineering report</u>](https://github.com/agugun/arsnt/releases/download/v1.2.0/arsnt-verify-1.2.0.md) records OPM Flow 2026.10, opm-tests 3cc7aa8 and Ubuntu 24.04.5 LTS.

## 1.2 ARSNT integration boundary

![Engineering Methods and References illustration 1](images/engineering-methods-and-references-001-94b04fbaab43.png)

*Figure E-1. Boundary between ARSNT inputs and OPM Flow's physical model.*

OPM Flow performs the numerical solution. ARSNT prepares approved model inputs, constructs and validates the deck, coordinates initialization and execution, and preserves results and lineage.

**DOCUMENTED IMPLEMENTATION.** ARSNT prepares the geometry, rock, PVT, saturation functions and well controls; OPM Flow solves the coupled equations. AI agents coordinate tool use and review, not conservation-law arithmetic. See [<u>OPM Flow documentation</u>](https://opm-project.org/?page_id=19) for the exact supported formulation.

**REVIEW.** Confirm units, component definitions, phase saturation bounds, initial conditions and mass balance. SPE1 exercises a simple black-oil case; SPE3 exercises a gas-cycling black-oil representation. Neither alone validates every fluid or flow regime.
