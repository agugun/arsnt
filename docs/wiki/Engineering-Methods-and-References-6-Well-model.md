## 6.1 Trajectories and completion geometry

ARSNT processes survey coordinates and reference depths before completion mapping. Preserve MD, inclination, azimuth, TVD/TVDSS, coordinate datum and well-name mappings. For inclination/azimuth inputs ARSNT implements minimum curvature: cosβ = cos I₁ cos I₂ + sin I₁ sin I₂ cos(A₂−A₁), RF = 2 tan(β/2)/β (1 for β \< 10⁻⁹ rad). Integrate east/north/TVD increments using the mean directional cosines times ΔMD × RF. The first station assumes vertical above it (TVD = first MD); subtract KB to obtain TVDSS. Missing starting coordinates are a required gap, missing KB a warning; complete x/y/TVD inputs are used directly. Source: [<u>arsnt/well/ingest.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/well/ingest.py#L81-L128).

Completion mapping intersects the trajectory interval with active grid cells and assigns connection geometry and controls. Depth datum, coordinate reference system, survey tie corrections and cell-boundary cases can all affect the mapping.

## 6.2 Well productivity and controls

**UPSTREAM REFERENCE.** The [<u>OPM Flow Reference Manual</u>](https://opm-project.org/?page_id=955) describes well equations, connection factors, BHP/rate controls and schedule keywords. Peaceman (1978) supplies well-block pressure theory. ARSNT maps completions and controls into the deck; OPM Flow evaluates coupled well/reservoir behavior.

**DOCUMENTED IMPLEMENTATION.** ARSNT reads wellheads, surveys, perforations and history, creates grid completions and generates schedule controls. OPM Flow calculates coupled well/reservoir behavior under the deck's well index, rate, BHP and other supported controls. Do not infer that ARSNT independently implements Peaceman's formula or all survey algorithms. Schedule keywords include WELSPECS, COMPDAT, WCONHIST, WCONINJH, WCONPROD and WCONINJE.

**REVIEW.** Check coordinate/datum consistency, name mapping, perforation intervals, active-cell intersections, rates, well status, BHP limits, injection phase and constraint switching. An imposed historical rate is not an independent predicted response. TC-05 and TC-06 cover well input and history; TC-08/09 exercise integrated field input with documented survey disagreements.
