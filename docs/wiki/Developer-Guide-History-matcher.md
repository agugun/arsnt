The history matcher compares a finished run with the measured history, well by well, and searches for parameter changes that bring them together. It never edits a model: it proposes, the engineer decides, and the owning modelers build new versions ([design](https://github.com/agugun/axscnt-agents/blob/main/docs/design/history-match.md)).

**Pipeline**

1. **Observations and misfit.** Measured rates and pressures come from `data_production` (or the deck's `W*H` vectors, or another run). Misfit is computed per well and quantity; quantities the history control honours (month by month) are reported but not counted.
2. **Setup.** Parameters are checked against the deck's models (`hm_targets`): PERMX/PERMZ/PORO multipliers by zone or layer, MULTFLT, Corey parameters per SATNUM, aquifer volume and PI. A parameter whose keyword the deck's passthrough rewrites is refused.
3. **Base case and sensitivity.** Variant decks render the approved deck with values applied in memory; they write no model, deck or run. Variants run in Flow in parallel within `[hm]` capacity, after memory and free-disk checks; jobs can be stopped and restarted, and no case runs twice.
4. **Optimise and propose.** Bounded least squares with a parallel finite-difference Jacobian; `hm_propose` rounds values to what a modeler types and runs the proposal as its own case.
5. **Review.** The engineer accepts or rejects (`arsnt review hm`); acceptance raises requests to each parameter's model owner.
6. **Confirm.** After the new versions are approved and the deck rebuilt and run, `hm_confirm` checks that run equals the proposal. The optional study task `match` completes only with a confirmed proposal, or is skipped when there is no history.

## Prediction

A prediction is a run of the matched deck past the end of the history: the well model's prediction events (from the controls table) follow the history events in the SCHEDULE, and the run agent runs and stores it like any other run. There is no separate study task or gate for it yet, and no automated test.
