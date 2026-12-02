![System architecture by workflow stage · 8 stages, 10 agents, 1 database, human gates at stages 3 and 6](images/system-architecture-by-workflow-stage-8-stages-10-agents-1-database-human-gates.png)

The architecture follows the eight stages of a simulation study. Each agent exists to solve one stage's problem: it decides what to do (which data, which tool, what to ask), and deterministic code and engines compute the result. Everything lands in one SQLite database and file store, which is the only way agents share work. You decide at stage 3 (approve each model version) and stage 6 (accept a match proposal); the database refuses those decisions from an agent. The deck importer enters at stage 1 when the study starts from an existing deck, and the results viewer opens runs from stages 5 and 8 in ResInsight.

| Stage | Problem it solves | Agent | Why an agent, not only a script |
| --- | --- | --- | --- |
| 1. Prepare data | Raw files arrive in many forms, with gaps | Data manager (deck importer for an existing deck) | Recognises files by content, explains gaps per modeler, raises requests |
| 2. Build models | Data must become fluid, geo, res and well models | Fluid, geo, res, well modelers | Choose methods and parameters from the data, explain QC findings, answer review comments |
| 3. Review and approve | Only sound models may reach a deck | You (reviewer) | A human decision by design |
| 4. Build deck | Four approved models must become one valid deck | Deck builder | Writes the deck spec from the study requirement; reads cross-model checks |
| 5. Run history period | Simulate the produced period | Run agent | Runs, watches progress, diagnoses failures, compares runs |
| 6. History match | Simulated and measured history differ | History matcher | Picks parameters, plans sensitivities, judges proposals before you see them |
| 7. Confirm the match | Prove the rebuilt deck reproduces the proposal | History matcher | Coordinates the modelers' new versions and the confirming run |
| 8. Predict | Forecast under future controls | Run agent, results viewer | Runs the forecast and presents it; no gate yet |
