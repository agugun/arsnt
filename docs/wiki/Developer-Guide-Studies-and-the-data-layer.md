A study is one simulation question, worked through by all the agents in a fixed chain of tasks on a board in the database (`studies`, `study_tasks`, `study_requests`, `study_events`).

![Study task chain · 8 tasks + optional match](images/study-task-chain-8-tasks-optional-match.png)

A task is ready when every task it waits for is done. An agent starts and completes only its own task, and completing checks the result is real: an approved model version, a validated deck, a finished run. A modeler that lacks data raises a request to the data manager and is blocked until it is resolved.

- **Tabular data.** The data manager converts tops, wells, surveys, perforations, controls, production and the lab report into study data tables (`data_*`), each row linked to its source file.
- **File-native data.** LAS, SEG-Y, surfaces, documents and images stay files, as they came, in `<study>/data/<category>/`, catalogued in `data_files` (each LAS curve's unit, range and statistics in `data_log_curves`).
- **One read layer.** The modelers read both through `arsnt.data.store`, which checks each file against its checksum; its checks combine tables and files: tops against porosity logs, the OWC against SW logs, perforations against surveys, production against well types.
- **Input from a deck or another study.** `data from-deck` reads an existing deck into study data (tables as rows, grid and arrays as files) so the study rebuilds it; `data from-study` copies another study's deck input after checking each file.
- **Approval and feedback.** `[study] auto_approve = true` approves a model as soon as it passes its validator, recorded as `auto (approval disabled)`. Reviewer comments (`review_feedback`) go item by item; the modeler answers each with the version that addresses it.
