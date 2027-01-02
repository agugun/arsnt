## 8.1 Finite-volume discretization

Resource check: the automatic geo static view and initialization view estimate 3,000 bytes per cell using Linux MemAvailable (swap excluded). A view can be skipped when the estimate exceeds available RAM; if memory cannot be read, the check returns without refusal. This estimate is empirical, not a guarantee for full simulation runs or multiple processes. Source: [<u>memory.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/sim/memory.py).

**UPSTREAM REFERENCE.** The [<u>OPM Flow Reference Manual</u>](https://opm-project.org/?page_id=955) and simulator source document control-volume conservation, face fluxes, transmissibilities and spatial discretization. ARSNT does not implement the reservoir flow solver.

## 8.2 Fully implicit nonlinear solution

![Engineering Methods and References illustration 3](images/engineering-methods-and-references-003-1dd91b959089.png)

*Figure E-3. Fully implicit numerical solution in OPM Flow.*

**UPSTREAM REFERENCE.** OPM Flow handles fully implicit time integration, Newton iterations, sparse linear systems and timestep control. Consult the matching release's manual and source for available solver options. The conceptual diagram summarizes this process, not an independent ARSNT solver implementation.

**DOCUMENTED IMPLEMENTATION.** OPM Flow is the fully implicit black-oil simulator. ARSNT manages validated decks, execution and result viewing. The simulation server requires validated status and accepted initialization, and limits simultaneous active runs (default 2). The runner prefers the configured Flow executable and can fall back to opm.simulators Python bindings if unavailable; study-specific command options apply only to the binary. It copies the main deck to a run folder, links sibling inputs and writes run.log. A wait timeout returns a still-running status rather than necessarily terminating the job. Success requires a zero return code and an SMSPEC file during normal tracked execution. When settling an interrupted job, Core also needs evidence in the Flow log that the simulation reached its end. Check end date and log independently. Source: [<u>arsnt/servers/sim_server.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/servers/sim_server.py#L50-L193). The documented debug mode helps inspect engine behavior. Do not attribute OPM's discretization, Jacobian assembly or solver implementation to ARSNT's AI agents.

**REVIEW.** Inspect termination status, timestep cuts, convergence warnings, material balance, well-control switching, physical bounds and sensitivity to grid/time resolution. Not all diagnostics are automatically extracted by ARSNT. SPE10 Model 2 tests large-grid completion of a run with documented keyword/consistency-check exceptions, not external numerical agreement.
