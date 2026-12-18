First record the exact error, installed version (arsnt --version), selected workspace/configuration (arsnt doctor), study name, model version or deck/run ID and relevant log. Check arsnt study status \<study\> and arsnt review list for task dependencies and pending decisions. Distinguish missing input, failed validation, pending review and a simulation failure. Do not skip the gate, fabricate input or directly modify SQLite to clear a refusal. For Studio, check command -v arsnt and arsnt-studio --version in the launch shell. In the workspace, run arsnt contract --json and expect contract 1, schema 25 and workspace.state = current. For AI handover, confirm the client is available in that shell. For ResInsight, check the selected case and target file before diagnosing a launch failure.

In 1.2.0, arsnt hello and arsnt review approve-hello are unknown commands. Update any older launcher that passes --skip-hello. Run arsnt doctor and start a SPE1 sample study with arsnt study init MyFirstStudy --sample spe1. After upgrading, run arsnt workspace update and restart the AI client. Existing HELLO models and decks remain. See [<u>CHANGELOG 1.2.0</u>](https://github.com/agugun/arsnt/blob/v1.2.0/CHANGELOG.md).

Recovery guidance for deck import, initialization and run diagnostics refers to Core v1.2.0 (98fd33c). This source review did not rerun the cases. Provider login, marketplace and installation behavior can change independently.

## Recovering a 1.2.0 workspace

If Studio cannot read a project, run command -v arsnt and arsnt --version in the shell that starts Studio. An older system executable can take precedence over the intended virtual environment. Put the intended Core bin directory first on PATH, restart Studio and run arsnt contract --json in the workspace. If contract is an unknown command, check the build. The published v1.1.1 CLI lacks this command.

For the reviewed builds, check contract 1, schema 25, the absolute database path and workspace.state = current. For a pending migration, back up the workspace and follow Core’s recovery instructions. For a missing database, verify the path and restore the intended database. Creating an empty database cannot recover a Study.

If the 1.2.0 installer warns that Studio failed, Core can still finish workspace setup. [<u>Studio 1.2.0</u>](https://github.com/agugun/arsnt-studio/releases/tag/v1.2.0) has a signed apt repository. Rule out a missing or unreachable package source. Check that /etc/apt/sources.list.d/arsnt-studio.sources points to that repository and that the ARSNT keyring is configured. Once the source is reachable, run sudo apt update and then sudo apt install arsnt-studio. Check arsnt-studio --version and arsnt doctor. If they disagree, compare the launcher on PATH with /opt/arsnt-studio/bin/arsnt-studio.

A review stops at submission. Check the report type and whether the registered file moved or changed. Run run_qc_notebook again and submit the report it returns. If the submitted report changed before the decision, the modeler must return the version to draft, rerun QC and resubmit. Refresh the review and check the version before deciding.

If a Remaster is missing, refresh the project list and run arsnt remaster status NAME --json in the same workspace. For an unexpected result, open View report and compare the source deck and INCLUDE files with the intended inputs. If Studio shows unverified, preserve the old report and rerun under a new name with --rebuild. If initialization is unavailable, check Flow and the reason given for the time-zero runs. If initialization differs, a skipped dynamic check leaves production behavior unresolved. For a partial comparison, read the reason for the unavailable level. If the runs have no shared report times or readable summary vectors, check the output schedules and requested quantities in both decks. If the reason mentions NaN or infinity, identify the affected array or vector and check both simulation outputs. Correct the source of the invalid values and repeat the comparison. If the report also shows a difference at a valid sample, investigate that difference separately.

Only one input appears after loading. An intact .deck-extract package takes precedence. For mixed inputs use a separate inbox without the package, copy complete dataset folders with PROVENANCE.json and include wells with controls or history. Run arsnt data check NAME before loading.

## When Studio controls are unavailable

Study actions are disabled. Look for · Remaster in the Study selector. Select the Study entry for model decisions or ResInsight. If the board is stale, press F5. Check the workspace path and database lock before retrying. Never rely on a previous project’s selection.

Approve is disabled. Read the decision bar, check the version and inspect open change comments. If a submission or report changed, reload it before deciding. A rejection requires a reason. If the result is uncertain after a connection error, refresh Reviews and inspect the recorded state before repeating the action.

A plot or evidence selection disappeared. Reopen the intended model version, select the view and pin the point again. In Ask AI about Evidence, rebuild the preview and verify the project ID before sending.
