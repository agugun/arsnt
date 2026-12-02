The well modeler (or production engineer) defines the wells, how they are completed, and how they are controlled over time.

**Pipeline**

1. **Read.** Wells, deviation surveys (x, y, TVD, or inclination and azimuth by minimum curvature), perforations by MD, production and injection history (daily or monthly; the Volve daily workbook directly), prediction controls, groups.
2. **Build.**
   - Wells (WELSPECS) with group, type, preferred phase and head location; trajectories.
   - Completions over time in MD, so they work with any grid; the deck builder places them in cells. IJK completions only when tied to one geo version.
   - History aggregated to monthly average rates (volume over producing days) as WCONHIST / WCONINJH events; prediction controls as WCONPROD / WCONINJE.
   - Group controls, WECON and VFP tables come through imported decks.
3. **Validate.** Well rules (Validation layers).
4. **QC notebook.** Heads against the surveys, wells inside the geo grid, station spacing and dogleg severity; perforations open before a well first flows and, with a geo version, placed in its cells (length outside the layers, tight cells, producers below the OWC or above the GOC of the res model); the volume the deck applies against the measured volume per well and phase (WCONHIST applies volume over producing days for the whole month, so downtime adds volume), missing months, spikes, missing BHP; prediction against the history.
