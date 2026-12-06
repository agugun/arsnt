| Message | Meaning | What to do |
| --- | --- | --- |
| `fluid model version is not approved` (or geo, res, well) | A deck asked for a model that hasn't been approved | Review and approve it, or name an approved version |
| `fluid and geo unit systems differ` | Models in METRIC and FIELD were mixed | Rebuild one model in the other unit system |
| `well model was built against a different geo model version` | IJK completions belong to another grid | Use that geo version, or ask for MD completions |
| `... is qc_ready (frozen for review)` | The agent tried to edit a version under review | Expected; the agent moves it back to draft to revise |
| `approve/reject only through the approvals table` | Something tried to approve without the reviewer tool | Approve from your own client |
| `reviewed QC report does not match` | The report changed after you opened it | Re-open the latest report, then decide |
| `VALIDATION_FAILED` | Data broke a validator rule (listed in details) | The agent fixes it; if it can't, it asks you |
| Tuning misses tolerance | EOS can't match the lab data within limits | Check the lab data, accept a wider tolerance, or change EOS options |
| OPM parser check fails | The deck has a keyword or consistency error | The deck is stored as failed with the OPM log; fix the model or spec it names and build again |
| OPM's parser refuses \<deck>: \<keyword> at \<file> line \<n>: ... | Reading an existing deck (data from-deck, import deck): OPM's parser refuses something in it. Two things Eclipse accepts are tolerated and listed as data warnings instead: records beyond a keyword's declared count, and text where a keyword was expected | Open the file at the line it names and fix the keyword there; data check lists what was tolerated, with its file and line |
| ... was created before 0.3 | The database predates the res model | Move it aside and run arsnt init-db (or set up a new workspace), then rebuild the studies |
| res model is defined on a different geo model version | The deck's res version was built on another grid | Build a res version on the deck's geo version, or use the geo version the res was built on |
| \[paths\] flow\_bin points at the Debug build | Runs would use the slow Debug Flow | Set flow\_bin to the release flow; keep the Debug build under \[debug\] opm\_debug\_flow |
| An agent can't call its tools | Its MCP server isn't approved, or its install is out of date | Run arsnt doctor (or ask how are the agents) and apply the fix it names |
| the \<model> data isn't ready | The study lacks data that modeler needs | Add the file to the inbox and run arsnt data load again; data check lists what is missing |
| deck \<n> not found (database ...) | The command used another workspace's database | arsnt doctor shows which config it used; pass --config or set ARSNT\_CONFIG for a workspace other than the default |
| ResInsight not found | Not on PATH, in /opt/ResInsight or in \~/.local/opt/ResInsight | Run tools/install\_resinsight.sh, or set \[viewer\] resinsight\_bin to the launcher |
| The agents don't know a new command or skill | The workspace predates the upgrade | arsnt workspace update \~/opm-agents (in a clone: arsnt mode sync), then restart Claude Code |
| server opm-...: disabled in .claude/settings.local.json | The servers were declined ("don't use") at Claude Code's first start; /mcp no longer lists them | Close Claude Code, rename disabledMcpjsonServers to enabledMcpjsonServers in that file, start it again |
| hello shows a stage as failed | The part of the install that stage needs isn't working | Fluid: check NeqSim and Java; deck and run: check OPM Flow. arsnt doctor shows which is missing |
