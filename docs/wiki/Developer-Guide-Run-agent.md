The run agent runs validated decks with the release OPM Flow and stores the results.

1. **Run.** `run_simulation` starts OPM Flow as a background process in its own run folder, capped by `max_parallel`, and records it in `runs`.
2. **Progress.** From Flow's log: report step, simulated date, percent of simulated time and time left. `job_status` and `arsnt runs watch` follow it, warn after 2 minutes without new output, and show the last log lines if Flow exits early.
3. **Store and compare.** Summary vectors go to `results` (run, vector, time), to query and compare runs.
4. **Study compare.** For a study rebuilt from a deck: the generated deck against the source deck (parsed, no run), then the runs (static, initial state, every summary vector).

Runs always use the release Flow (`[paths] flow_bin`); a config whose `flow_bin` points at the Debug build is refused, because a Debug build is many times slower. The Debug build is only for debug mode.

## Debug mode

With `debug`, the run agent doesn't run the deck: it opens VS Code on your OPM source tree with a ready debug configuration that runs a Debug build of OPM Flow on that deck. You press F5 and step through the OPM code as it processes the deck.

**What the agent does**

1. Copies the deck and its include files into a debug folder (`<file_store>/debug/<deck>/`) so the original stays untouched.
2. Writes `.vscode/launch.json` in your OPM workspace: program = your Debug `flow` binary, args = the deck path plus `--output-dir` in the debug folder, single process (no MPI) and one thread, so stepping is predictable.
3. Adds gdb break commands for the stop point you choose:
   - `parse`: keyword parsing of the deck (`Opm::Parser::parseFile`).
   - `state`: building grid, properties and PVT from the deck (`Opm::EclipseState` constructor).
   - `schedule`: processing the SCHEDULE section (`Opm::Schedule` constructor).
   - `custom`: any function or `file:line` you give.
4. Opens VS Code (`code <opm workspace>`) and tells you which configuration to start.

The agent cannot press F5 or drive the debugger; you debug interactively. The symbol names above are starting points to confirm against your OPM version.

**Requirements**

- OPM built from source (opm-common, opm-grid, opm-simulators) with `CMAKE_BUILD_TYPE=Debug` or `RelWithDebInfo`. The packaged `flow` has no debug symbols.
- VS Code with the C/C++ extension, and gdb.
- The agent must run on the same machine as VS Code. From a cloud session it can only prepare the folder and launch config for you to open.

**Config:** `opm_source_root`, `opm_debug_flow` (path to the Debug binary), `vscode_bin`.
