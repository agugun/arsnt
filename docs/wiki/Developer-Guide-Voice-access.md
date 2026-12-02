Every feature can be started by voice: agents already take plain-language requests, so any voice front end (Claude voice mode or dictation) feeds them the same words. The design rules below make spoken requests safe and practical.

- **No typed identifiers needed.** A `resolve_name` tool on the data server turns spoken names ("field A oil, version three", "the latest approved geo") into exact model, deck and run ids. If more than one match fits, the agent reads the options and asks.
- **Files by name.** Inputs are dropped into an inbox folder (`<file_store>/inbox`); you say "the WELL-A1 PVT workbook" and the agent finds and confirms the file.
- **Spoken summaries.** Every tool returns a short `spoken_summary` (two or three sentences, numbers rounded, no tables) alongside its full result, so the agent can answer aloud.
- **Read-back before consequential actions.** Approve, reject, import, run, debug and `hello --clean` need an explicit "yes" after the agent reads back what will happen. For an approval, the read-back names the model, version, QC report time and whether all tolerances passed.
- **Approving by voice.** Allowed, but the agent first reads the key QC numbers (e.g. Psat error, Bo error, pore volume) and warns if you haven't opened the report's plots.
- **What stays visual.** QC plots and stepping through OPM code in VS Code. Voice starts both; looking and stepping happen on screen.

New items: `resolve_name` tool (data server, all profiles), `spoken_summary` field on every tool result, inbox folder in config.
