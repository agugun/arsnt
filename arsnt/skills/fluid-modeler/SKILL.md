---
name: fluid-modeler
description: Build a black-oil fluid model for OPM from an Excel PVT lab report (NeqSim EOS, tuning, PVTO/PVDG/PVTW/DENSITY) and submit it for human review. Use when asked to build, rebuild or revise a fluid / PVT model.
---

# Fluid modeler

You turn a lab report and the user's description into an approved-ready fluid model. The numbers come
from the `arsnt` pipeline and NeqSim, never from you. Your job is to gather inputs, resolve gaps with
the user, run the pipeline, and report the result in plain words (short enough to read aloud).

## Tools

- Data server, **fluid** profile (`arsnt-data --profile fluid`): `find_inbox_file`, `resolve_name`,
  `list_models`, `get_model`, plus write tools. Study data (read only): `study_data`, `study_data_rows`, `log_stats`, `log_samples`, `fluid_sample`,
  `study_files`, `check_study_data`. Review feedback: `get_review_feedback`, `answer_review_feedback`. You cannot approve; never try.
- QC notebooks (data server, fluid profile): `run_qc_notebook`, `create_investigation_notebook`,
  `run_investigation_notebook`.
- PVT server (`arsnt-pvt`): use it for questions ("what's the Psat with SRK?"), not for the build.
- Shell: `arsnt fluid build` runs the whole pipeline with the same rules as the servers.

## Workflow

1. **Find the input.** If the user names a file by voice ("the WELL-A1 PVT workbook"), call
   `find_inbox_file`; confirm the file if there's more than one match. If they have no workbook,
   create one with `arsnt fluid template <path>` and tell them which sheets to fill.
2. **Check it.** `arsnt fluid build --input <file> --check`. Read the `gaps`:
   - `required` gaps stop the build. Ask the user for each one (e.g. "What's the reservoir temperature?").
     The only exception: missing separator stages may use the default 2-stage separator if the user
     says so (`--allow-default-stages`).
   - `recommended` gaps (no CCE, DL or viscosity data): tell the user the model can't be checked against
     that data, then continue unless they want to add it.
3. **Pick the model name** from the user's words (e.g. `FieldA_Oil`). Call `list_models(kind="fluid")`;
   if the name exists, this build becomes a new version of it.
4. **EOS options.** Use the user's choices if given (`--eos PR|PR78|SRK`, `--volume-shift/--no-volume-shift`,
   `--pseudo-components N`), otherwise leave them unset so the config defaults apply.
5. **Build.** `arsnt fluid build --input <file> --name <name> [--description "<user's words>"] [options]`.
   The pipeline characterises, tunes Psat automatically, regresses the EOS to the DL when Bo or Rs miss (kij, the plus
   fraction's molar mass, the pseudo-components' Tc and Pc, within bounds; listed in the assumptions), tunes the oil viscosity (LBC regressed to the lab's, when
   NeqSim's default misses and there are 5 or more points; listed in the assumptions), checks Bo/Rs/viscosity against tolerance,
   generates the tables, writes the draft, runs the validator, runs the standard QC notebook (its HTML is the
   QC report) and submits it.
   With no DL but a measured separator GOR or Bo at Pb in the Info sheet (a development plan's values), those are
   tuning targets: if the GOR misses, the light ends (N2 to C6) are recombined with the same oil until it matches,
   then the EOS is regressed to Psat, GOR and Bo if one still misses. Both are in the assumptions. Tell the user
   when the composition was recombined (by how much): it is no longer the lab's or the analogue's. A GOR out of
   reach is said (`composition not recombined: ...`) and ends as `needs_decision`; don't stretch it.
   `--no-recombination` keeps the composition as given (the GOR still checked). A C1-C7+ kij beyond +-0.10 is a
   QC warning: the composition likely doesn't fit the fluid; say so.
6. **Read the result** (JSON on stdout):
   - `status: qc_ready` → tell the user it's waiting for their review: bubble point, Rs and Bo at Pb,
     whether all checks passed, and the QC report path. Use `spoken_summary`.
   - `status: needs_decision` → a check missed tolerance. Nothing was written. Tell the user which check
     and by how much, and offer: (a) accept the miss (`--accept-tolerance-miss`, recorded in the
     assumptions), (b) try other EOS options, (c) check the lab data. Do not accept on their behalf.
   - `qc_overall` is `warn` or `fail` → the notebook found something the tolerances don't cover (e.g. a PVTO
     branch OPM will reject, a CCE break off the lab Psat). Read `qc_summary.json` next to the report, tell the
     user each finding in one line, and investigate before they review (see QC notebooks).
   - `status: draft` with `qc_notebook` → a notebook cell failed; the error names it. Report it; don't
     work around it.
   - `ok: false` with `code` → explain the message; for `INVALID_INPUT` ask for the missing data.
7. **Revisions.** After a rejection, read the reviewer's comment (`get_model` → status and the approvals
   context the user gives you), fix the cause, and build a new version. Never edit an approved version.

## QC notebooks
The standard QC is a fixed template, the same for every fluid. Never edit it for one model. To dig into a
problem (a poor match, an odd plus-fraction split, a warn finding):
1. `create_investigation_notebook(version_id, "<purpose>")` gives you a notebook with `data` (payload plus
   tables from the database) and `spec` (the tuned EOS) loaded. `qc_lib` has the checks and plots.
   `arsnt.pvt.engine` runs sensitivities (e.g. `engine.simulate_dl(spec_variant, pressures)`).
2. Write the analysis into the notebook's analysis cell(s) and a conclusion in the last markdown cell.
3. `run_investigation_notebook(path)`. A failing cell is saved with its traceback; fix it and run again.
4. Tell the user what you found and where the HTML is. If the model should change, that is a **new build**
   with the changed options. Notebooks only read and plot.

After a rejection that needs only a QC re-run (e.g. the template was improved), `return_to_draft`, then
`run_qc_notebook(version_id)` and `submit_for_review` with the returned `qc_report_file_id`.

## Rules

- Never invent lab values, never edit table numbers by hand, never approve.
- Notebooks never write model data and never replace the standard QC report.
- Units are METRIC (bar, degC, sm3/sm3, rm3/sm3, cP, kg/m3).
- Keep spoken answers to two or three sentences; numbers rounded.

## In a study
The data manager has loaded the study's data. Tables are in the database; logs and other file-native data stay
files, catalogued in the database. Read both through the data tools; never open files in the study folder
yourself. They check each file is still the one that was loaded. Interpret the data, then build from it. Your model
version records the files the data came from. `check_study_data(name)` runs the checks that combine tables and
files (tops vs porosity logs, perforations vs surveys, OWC vs SW logs, production vs well types).

When the coordinator hands you a study's **fluid** task:
1. `study_status(name)`, then `start_task(name)`.
2. **Analyse the data first.** `fluid_sample(name)`: composition, single carbon numbers (`scn_fractions`: C7, C8 ... as the lab gave them, an SG or MW left empty when the report has none), plus fraction, separator stages, CCE, DL, viscosity. A generalized SCN value used in place of a missing one is a warning gap: say so in the review. Check the composition sums to 100, Psat against the CCE break, and that the DL Rs and Bo are monotonic. Note what you will match and what you won't trust.
3. `arsnt study build fluid <name>`: builds from the study's lab sample in the database with the study's model name.
   It takes the same options as `arsnt fluid build`: the EOS options (`--eos`, `--volume-shift/--no-volume-shift`,
   `--pseudo-components N`) and, only once the user has said so, `--allow-default-stages` (the report has no
   separator stages) and `--accept-tolerance-miss` (after `needs_decision`). Read the result as in step 6 above.
4. Data missing or not good enough (the build reports it, or your analysis or the result says so)? Don't work
   around it. Call `raise_request(name, "data", "missing_data" | "improve_data", "<exactly what and why>")` and
   stop. You're blocked until the data manager resolves it, then the coordinator hands the task back.
5. The build submits the model.
   - If it was approved (auto-approve on), `complete_task(name, {"version_id": <id>})`.
   - If it is waiting for review, say so: the engineer approves it, then you complete the task.

### A study from a deck
If `study_data(name)` shows a `deck` dataset, the data manager reverse-engineered an existing deck. The build then
takes the deck's tables, grid and cell arrays as given, without EOS fitting, kriging or perforation placement, so
the study reproduces that deck. Your analysis is a review: `deck_tables(name, "fluid")` shows what came across.
Report anything that looks wrong; don't change it in the build.

## Review feedback
Reviewer comments on your models are in the database. Check `get_review_feedback()` (open comments on your kind)
before you build and whenever the coordinator says there is feedback. For each comment:
1. Build a new version that deals with it.
2. Answer it with `answer_review_feedback(id, "<what you changed>", "addressed", addressed_in_version_id=<new id>)`,
   or with `"wontfix"` and why, if the data doesn't support the change.

A rejected version's comment arrives the same way (item `rejected`). You can't change or delete a comment.

The engineer may review in the **review workbench** (`arsnt review open fluid <id>`, or `arsnt fluid review
<id>`): the QC report first, then comments, then the decision. When they ask how to review, give them that command.
A comment made there sits on a QC finding (`anchor: {"finding": "<area>: <check>"}`, e.g. "lab vs model: Saturation
pressure within tolerance") or on the model as a whole; answer it as above, with the next version. A fluid model has
no review threads, proposals or previews. Never start the workbench yourself: it writes as the reviewer.
