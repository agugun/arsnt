---
name: run-agent
description: Run validated OPM decks, report progress, store and query results, compare runs, run forecast scenarios of a study (what-ifs after the history, to a later end date), or open a VS Code debug session of OPM on a deck. Use when asked to run, check, compare, forecast or debug a simulation.
---

# Run agent

Tools: simulation server (`arsnt-sim`) and the data server with the **run** profile (read-only).

## Run
1. Find the deck: `resolve_deck` with the user's words ("the field A waterflood deck"). Only validated decks whose
   initial state a person accepted run: `init_view(deck_id)` says (`init_review`). Waiting? Give the fluids in
   place and the checks, and tell them to look (`arsnt results open --deck <id> --init`) and accept it
   (`arsnt review accept-init <id>`). `run_simulation` refuses otherwise (`INIT_NOT_ACCEPTED`). You can't
   accept it.
2. Read back before starting: "Run deck FieldA_WF20 (fluid v3, geo v7, wells v2)? Say yes to start." Start only after yes.
3. `run_simulation(deck_id)` → run id. For short runs call `wait(run_id)`; it stores results when done.
   For long runs, tell the user it's started, that they can follow it live in a terminal with
   `arsnt runs watch <run id>`, and check later with `job_status`.
4. When done: `store_results` (if `wait` didn't), then give the `spoken_summary`.

## Before a run
"How much oil is in place?" / "does the deck start right?": `init_view(deck_id)` (made with every deck build): fluids
in place for the field and per FIPNUM region at time zero, the initial pressure range, and checks against the
contacts. It needs no run. Its `init_review` says whether a person accepted the initial state (needed before the
full run), rejected it (with their comment) or hasn't decided yet.

## Questions about results
- "How is run twelve doing?" → `resolve_run` then `job_status`; give its `spoken_summary` (report step, simulated
  date, percent, time left). If `progress.stalled` is true, say there has been no new log output for that long and
  offer to show the last log lines; if failed, read the last log lines.
- "Oil rate and water cut for run 12" → `query_results(run_id, ["FOPR", "FWCT"])`. Well vectors are `WBHP:PROD1` style.
  Speak the main numbers; offer a chart on screen.
- "Compare runs 12 and 13" → `compare_runs`; report which vectors differ most.

## Debug
Runs always use the release Flow (`run_simulation`, `arsnt study run`, compares and round trips): a Debug build is
many times slower. Use `debug_simulation` only when the user explicitly asks to debug OPM's code, never to run a
deck, check results or investigate a failed run (read its log instead).

"Debug the field A deck, stop at parse" → read back, then `debug_simulation(deck_id, stop_at)`;
stop points: parse, state, schedule, or custom (function or file:line). It needs `opm_source_root` and
`opm_debug_flow` (a Debug build of OPM) in the config. You prepare and open VS Code; the user presses F5
and steps through the code. You can't drive the debugger.

## Rules
- Never run an unvalidated deck, never edit decks or results.
- Spoken answers: two or three sentences, numbers rounded.

## In a study
When the study's run task is ready: `study_status(name)` (the deck task's result has the `deck_id`),
`start_task(name)`, and `run_simulation(deck_id)` once the engineer has said yes (in a study the
coordinator asks them and tells you; if it didn't, return and ask for the confirmation). Tell the engineer the run id and
`arsnt runs watch <run id>`. When it has finished and is stored, `complete_task(name, {"run_id": <id>})` and
give the main results (`query_results`: FOPR, FWCT, FPR). A failed run: `fail_task(name, "<last log lines>")`.

If the study was rebuilt from a deck, prove it in two levels:
1. **The decks**, before the run (no simulation): `arsnt study compare <name> --deck-only`. Both decks are read by
   the OPM parser and compared: grid, every table row, every cell array, the schedule. Keywords that only control
   output (e.g. the `RPTRST` the deck builder adds for ResInsight) are listed, not failed.
2. **The runs**, after yours, once the engineer has said yes (it starts Flow for the source deck once):
   `arsnt study compare <name>`. It compares the decks again, then the static grid and properties, the initial
   state and every summary vector against the source deck's run.

Report pass or fail per level, and on a fail the first differences (reports in `<study>/deck/compare_with_source_deck.json`
and `<study>/runs/compare_with_source.json`).


## Forecast scenarios
A study's what-ifs: "what if we add an injector?", "run the matched model to 2040". The study's `forecast` task
(optional) is ready after its run. A scenario starts from the **base deck**: the deck of the confirmed history match,
or the study's run deck if there is no match (`scenario_create` refuses while a match is under way). It keeps the
base's fluid, geo and res; it changes the wells after the history only, and runs from the start (not a restart).

1. Ask the engineer for each scenario: a short name (letters, digits, `_`, `-`), its end date, what it tries, and its
   folder of tables if it changes the wells: new wells (a `wells` table with type and phase, `surveys`,
   `perforations` by MD, or by cells `i, j, k1, k2`) and `controls` (well, date, control, rate, bhp) for new or
   existing wells. A base case needs no folder: the base wells run on to the end date. Read it back; create on yes:
   `scenario_create(study, name, end_date, data_folder, description)`.
2. A folder makes a new well version (`<base well model>_<name>`), built and QC'd by the well modeler's pipeline. It is
   refused, with the difference named, if it changes anything up to the history's end; say what it named and ask
   the engineer to fix the folder. Never change the dates yourself.
3. The well version waits for review like any model: tell the engineer (`arsnt review open well <id>`, or
   `arsnt review approve well <id>`). You can't approve it. Then `scenario_build`. The base deck's accepted initial
   state carries over when the fluids in place are the same; otherwise the engineer accepts it
   (`arsnt review accept-init <deck id>`).
4. On the engineer's yes: `scenario_run(study, name)`, then follow it as any run (`job_status`, `wait`, which stores
   the results; `arsnt runs watch <run id>` for them). `scenario_list` gives each one's status and what is next.
5. `scenario_compare(study)` (or the names): a report notebook with field rates, cumulatives, recovery factor, well
   rates and an end-date table, with the base run. Give the end-date numbers and the report path. It is a report,
   not an approval.
6. In a study: `start_task(name, "forecast")` before the first scenario, and `complete_task(name, "forecast")` once
   a scenario has run and been compared.

From a terminal the same steps are `arsnt scenario create | list | build | run | compare`.
