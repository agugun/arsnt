Use this walkthrough to find the next task in a Study, inspect its evidence and decide whether work can continue. The examples use SPE1 and SPE9. The toolbar still says Study when you select a Remaster.

## Open a workspace and select a project

Studio is optional and has its own release schedule. It uses an existing Core workspace. For the examples below, use a disposable workspace and a compatible Core. In the shell that starts Studio, run command -v arsnt to check which executable is on PATH. In the workspace, run arsnt contract --json. For Core and Studio 1.2.0, expect contract 1, schema 25 and workspace.state = current. Upgrade Core first if you have version 1.1.1 or earlier. For the 1.3.0 candidate, check for contract 1, schema 29 and a current workspace. If Core reports a pending migration, back up the workspace and follow its upgrade instructions before opening it in Studio.

If you have already created MyFirstStudy with the Core README, open that Study and skip the two sample commands. Otherwise, fetch SPE1 and create StudioSPE1 below. The download needs internet access.

`arsnt samples fetch --for spe1`

`arsnt study init StudioSPE1 --sample spe1`

Studio is optional on Ubuntu 24.04 or later. With the 1.2.0 installer, answer y at the Studio prompt or run WITH_STUDIO=1 bash get.sh from the directory containing the downloaded installer. Press Enter or use WITH_STUDIO=0 to skip Studio. Unattended installs skip it by default. On Windows, add -Studio to the 1.2.0 PowerShell installer command to use Studio through WSLg. Earlier installers may lack these options. For development, use the source installation below.

For a source installation, use Python 3.11 or later. Start outside the workspace and keep the compatible Core executable on PATH. If Studio is installed already, run only the launch command. Replace ~/ars-agents/arsnt.toml with the configuration file for the workspace you actually used.

`git clone https://github.com/agugun/arsnt-studio.git`

`cd arsnt-studio`

`python3 -m venv .venv`

`source .venv/bin/activate`

`python -m pip install .`

`arsnt-studio --config ~/ars-agents/arsnt.toml`

Use Open Config… (Ctrl+O) to change workspaces. Choose StudioSPE1 or MyFirstStudy in the Study selector. Check the name and board state in Property Editor. Use Refresh (F5) after a change. If the board says STALE, restore the connection and refresh before acting.

A study opens on Readiness. Read the reason and next action for each component. The In use column identifies the revision the study uses. A baseline can remain in use while you work on a replacement. Follow the task in Workflow to build the model. You can complete this path without an AI client.

![User Guide illustration 2](images/user-guide-002-bb58d703a1b2.png)

*Figure S1. A new SPE1 Study. The overview shows zero of ten applicable tasks complete. Data is ready to start. The other rows explain what each task is waiting for.*

## Trace a task back to its inputs

In Project Tree, open Workflow Graph. Select a task to see its prerequisites and the tasks that depend on it. Use the arrow keys to move between nodes. Enter opens the task in the workflow table. Use + and − to zoom and 0 to fit the graph.

For example, select deck and follow each unfinished branch back to its first outstanding task. If a model needs approval, open Reviews. If a dataset is missing, open Data Readiness. The progress count tracks applicable tasks. Use the run log for simulator progress.

To reach the first review from a newly initialized StudioSPE1, run arsnt data from-deck StudioSPE1 SPE1CASE1.DATA --complete in the workspace. Check the readiness findings, then run arsnt study build fluid StudioSPE1 and arsnt review list. With default review settings, the fluid version waits for a human decision. If you already built the model in MyFirstStudy, select the existing version in Reviews.

![User Guide illustration 3](images/user-guide-003-8b1a3f5a30be.png)

*Figure S2. The SPE9 graph shows parallel model tasks joining at deck. The task list on the right gives a text view of the graph. An unavailable workspace disables actions.*

Under Data Readiness, choose Raw Inbox and Check raw inbox… to inspect files on disk. Choose Loaded Inventory and Read loaded inventory… to see what Core has already loaded. A file can appear in the first view before it appears in the second. After loading through Core, refresh and check the required findings again.

## Review a model and record a decision

After a build, select its Workflow row and choose Open Fluid QA/QC, Open Geological QA/QC, Open Rock QA/QC or Open Well QA/QC. If several revisions are waiting, choose the intended name and version ID. Fluid opens the stored PVT evidence. The other three open a live review session. For a list of pending submissions, use Collaboration → Reviews. Verify the model name and version ID against the submission you want to review. Select a view, inspect the axes and units, and compare the plotted values with the QC findings. A message that no findings were recorded does not establish that QC passed. SPE1 video previews cover the [<u>fluid model</u>](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#03), [<u>grid layers</u>](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#04), [<u>rock and fluid contacts</u>](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#05), and [<u>well completions</u>](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#06).

Click a finding or a plot point to pin it. Use Post Review Comment to describe the concern. Use a change comment when a correction is required. Open change comments block approval. After the modeler responds, reload the evidence and check the Human decision bar again.

![User Guide illustration 4](images/user-guide-004-93415d435282.png)

*Figure S3. A fluid review with an open change comment. The decision bar identifies the version and explains why approval is disabled. The example also shows the separate workspace status at the bottom.*

When eligible, verify the target again, enter the confirmation shown and choose Approve or Reject. If Core refuses a changed submission, refresh and inspect the new report before trying again. Accepting a deck’s initial state is a separate human decision.

Use Approve… in the stored Fluid view or the decision bar in a live review. Explain each material warning against the evidence shown. A blocking finding requires correction and new QC. To review several eligible submissions together, choose Approve together… on Readiness. Check every selected revision. If one changes, refresh the entire selection before trying again.

The first eligible approval can complete the component task. Approving a replacement leaves the current baseline in use. On Readiness, select the component, choose Update study baseline…, compare the two revision IDs and check which downstream results need rebuilding. Confirm only if you intend to switch. Earlier runs retain their original inputs.

After building the deck, select its Workflow row and choose Inspect Init & FIP QA/QC. If several decks are waiting, choose the exact deck ID. Check step 0 at day 0, average pressure, fluid inventories, contacts and any failed checks. Choose Accept initial state… only when the evidence supports it. If acceptance is already current, check its recorded origin before proceeding.

When the run task is ready, choose Run Simulation (Flow) and confirm the launch. Studio shows progress in the background. After completion, check the final report step, timestep cuts, summary checks and material balance. Use Export to save available tables. Open Run in ResInsight for spatial inspection when the viewer is installed.

## Ask an AI client about a specific observation

Choose Claude Code, Codex CLI or Antigravity CLI and select Reuse terminal or In-Studio console. In QC & Visualization, pin the relevant point and choose Ask AI…. In Ask AI about Evidence, check the selected attachments. You can also add a selected task, feedback item or artifact.

Choose a request, enter a question and select Build Preview. For example, ask “Which source values explain this jump, and what should I verify before I approve?” Check the workflow, project ID and version. Selected evidence can include comments, values and file paths. Remove confidential material before confirming Send. The client receives the displayed text and may transmit it to its provider. Recheck the board and evidence after the client finishes.

## Inspect a Study in ResInsight

Select a Study. In Open in ResInsight, choose Geo Static View for a geological version, Initial State for a deck at time zero or Run Results for a simulation. Check the ID beside the target. If it is unavailable, check the Study task and output file. After launch, confirm the case, property, units and report date in ResInsight before interpreting the result. Watch the [<u>independent SPE1 Flow run</u>](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#07) or compare [<u>archived Norne forecasts</u>](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#08). Each preview identifies its data source.

## Inspect a Remaster without changing a Study

Select the entry ending in · Remaster and confirm the project ID and source deck. Open Workflow Graph for stage dependencies. Read the Comparison badge beside stage progress. A completed stage can still report differences. For example, “differs (init)” with dynamic skipped means the initial states differed and production histories were left unchecked. Choose View report for the evidence. Read the initialization detail to check the recorded days for both runs. The SPE1 and SPE9 checks each showed day 0.0 vs 0.0. If the dynamic check has no shared times or usable vectors, Studio shows a partial comparison when the other levels agree. If a value is NaN or infinite, check the affected quantity in View report. A difference at another valid sample still counts. If no difference is established, the comparison remains partial.

![User Guide illustration 5](images/user-guide-005-b4df9d55a8ee.png)

*Figure S4. This earlier SPE1 capture shows four of six stages complete. The run omitted --rebuild, so the current badge would show “not run”. You can still inspect the recovered data.*

Choose Open recovered data folder. To reuse data, follow [<u>Recovering data from a deck</u>](https://github.com/agugun/arsnt/wiki/User-Guide-Learn-with-sample-data#recovering-data-from-a-deck) and copy the selected files manually outside Studio. Return to the Study entry without the Remaster suffix and inspect Raw Inbox. Studio keeps the two projects separate, even when they share a name.
