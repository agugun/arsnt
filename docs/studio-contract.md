# The Core–Studio contract

ARSNT Studio reads an ARSNT workspace's database and runs `arsnt` commands. What it may rely on is declared in
[`arsnt/contract.py`](../arsnt/contract.py) and printed by `arsnt contract --json` (#325):

| Field | Meaning |
| --- | --- |
| `arsnt` | The package version, e.g. `1.2.0`. For display; don't compare it. |
| `contract` | The contract revision, an integer. It changes only when something below changes in a way a caller would notice. |
| `schema` | The database schema this Core uses (`PRAGMA user_version`). |
| `commands` | The commands Studio runs: arguments, the JSON fields it can count on, exit codes. |
| `review_api` | The review workbench's local API (`review open --json` gives its URL and token). |
| `reads` | The tables and columns Studio reads directly. |
| `workspace` | With a workspace config: its database's `schema`, `schema_by`, `pending` migrations, `state` and `message`. |

## What Studio checks

1. `contract` is a revision Studio supports. Studio doesn't parse `arsnt --version` (a development checkout prints
   `arsnt 1.2.0 (main, 3 commits after v1.2.0, abc1234)`).
2. `workspace.state` is `current`. Otherwise Studio stops before running any command and shows `workspace.message`.
   That message is the recovery:

   | State | Meaning | Recovery (in the message) |
   | --- | --- | --- |
   | `current` | The database's schema is this Core's schema. | — |
   | `upgrade` | An earlier schema or pending migrations. | Core upgrades it the next time it opens it, after a backup; `arsnt study list` does it now. |
   | `newer` | Upgraded by a later ARSNT. | Install that release, or restore the backup made before the upgrade. |
   | `missing` | No database at the configured path. | `arsnt init-db`, or `arsnt setup` for a new workspace. |
   | `unsupported` | Made before ARSNT 0.3. | A fresh database; rebuild the studies. |
   | `unreadable` | Not an SQLite database, or locked or unreadable. | Check the file, its permissions, and other programs. |
3. **An added option or field is used only once it is declared.** Additions don't bump `contract`, so a Core from
   before an addition answers with the same revision. Before passing an option, Studio checks that the command's
   `args` in `commands` name it, and otherwise keeps to what it did before. For example, `--qc-report` and
   `--submitted` on `review approve`/`reject`, and `--view-sha256` on `accept-init`/`reject-init` (#339). A field
   added to the rows of a declared JSON key (`decks`' `decidable` and `next`, #349) isn't in `commands`: Studio
   detects it in the row, and treats a row without it as before the addition.

`arsnt contract` only reads: it never creates, upgrades or locks the database for writing. It exits 0 with no
workspace or a current one, and 2 otherwise.

**`schema_by` is reported, never compared.** It is the release that last *migrated* the schema, not the release that
runs it. A release with no migration (1.1.1) leaves it alone, so a 1.1.0 workspace upgraded to 1.1.1 keeps
`schema_by = 1.1.0`, while a new 1.1.1 workspace records `1.1.1`. Both are schema 24, the same database.

## What waits for review

`arsnt review list --json` (#347) prints `{"versions": [...], "decks": [...]}`. Studio uses it once `commands`
declares `review list` (step 3). Otherwise it keeps reading the tables.

- **`versions`:** model versions waiting for review: `kind`, `version_id`, `model_name`, `version`, `qc_ready_at`
  and `qc_report` (the report's path, or null).
- **`decks`:** validated decks whose initial state waits for a person, newest first: `id`, `name`, `created_at`,
  `since`, `was`, `decidable` and `next`.
  - With no decision yet, `since` and `was` are null.
  - For an acceptance that is no longer the deck's (#341), `since` says what changed and `was` who accepted it. The
    run gate refuses such a deck while it differs from what was accepted: until it is decided again, or put back.
  - `decidable` (#349) is true when `accept-init` and `reject-init` would record a decision as the list was made:
    no decision stands, and the deck's view exists and is made from the deck as it is now. When it's false, Core
    refuses the decision. `next` says what to do, in a line: make the view (again) first, or look at it and decide.
    Offer the decision only when `decidable` is true; `since` is for the person, not for deciding that.
  - `decidable` holds when the list is made, for the files the checks read. The decision itself is checked again,
    so Core can still refuse it if the deck changed in between. Studio passes the view's `--view-sha256` (optional
    at the terminal, which shows the view it decides on), and a rejection needs a comment.
  - A row without `decidable` and `next` is from a Core before #349 (step 3): offer the decision, and show Core's
    refusal if there is one.

## Read-only model review readiness (#449)

`arsnt review readiness <kind> <version_id> [--qc-report FILE_ID] [--submitted QC_READY_AT] --json`
is an additive command (contract 1, schema unchanged). Use it only when Core declares it.
It reads one exact revision (`fluid`, `geo`, `res`, `well`) from a current database in a read-only
snapshot. It does not build, submit, accept, adopt, migrate or create anything. Exit 0 is a valid
snapshot, including a blocked version; exit 1 is a refusal (no JSON; diagnose stderr).

Illustrative response for a submitted fluid revision (IDs and hash are illustrative):

```json
{
  "kind": "fluid",
  "version_id": 3,
  "model_name": "Field_Oil",
  "version": 2,
  "status": "qc_ready",
  "qc_ready_at": "2026-12-21 08:00:00.000001",
  "qc_report": {"id": 42, "path": "/workspace/files/qc/report.html", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
  "open_change_comments": [],
  "recorded_decision": null,
  "legacy_review": {
    "guard_passed": true,
    "reason": null,
    "message": "Current review guards passed; a decision must still be made through the reviewer."
  },
  "engineering_acceptance": {
    "state": "not_evaluated",
    "reason": "versioned_policy_unavailable",
    "message": "Versioned rule, evidence and dependency eligibility is not yet evaluated."
  }
}
```

- `status` is the existing persisted version state. `qc_report` is the registered file metadata
  (null when unavailable); its hash is the **registered** hash, not an assertion of current bytes.
- Passing optional report/submission identities asks whether those previously shown still match.
  If omitted, the guards check the currently stored submission; this does not prove a person reviewed it.
- `legacy_review.guard_passed` only describes existing technical approval guards at this snapshot. First
  refusal is reported as `not_qc_ready`, `report_required`, `stale_report`, `stale_submission`,
  `report_missing`, `report_changed`, `report_unreadable` or `open_change_comments`. Show the
  message and refresh the evidence instead of retrying a stale decision. The writer revalidates
  inside its transaction; files may also change after the read. Open change comment IDs are
  listed separately even if an earlier guard refused.
- `recorded_decision` is null or the original decision record (`id`, `decision`, `reviewer`,
  `comment`, `qc_report_file_id`, `decided_at`, `provenance` = `legacy_auto` or
  `recorded_reviewer`). A recorded reviewer name is not independent authentication. Historic
  approval does not establish unchanged case dependencies.
- **Do not use this command to enable new-policy acceptance.** `engineering_acceptance.state` is
  always `not_evaluated` until Core implements versioned rules, evidence, warning acknowledgment
  and dependency eligibility (#439, #446). No new writer is exposed; the existing authorized
  review paths and established gates are unchanged.

## Read-only native fluid QA/QC data (#467)

`arsnt --config <workspace.toml> fluid qc-data <version_id> --json` is an additive
command, with contract 1 and the database schema unchanged. Feature-detect the
`commands["fluid qc-data"]` entry **and** its `dataset_schema` (`name` =
`arsnt.fluid_qc_dataset`, `version` = 1) before using it. Older Core versions
may declare the same contract without this command; retain the existing report
view in that case. If the dataset schema is unsupported, do not guess its format.
Use the existing configured Core launcher in a background task; validate the JSON
schema identity and exact `revision.id` before displaying the result.

- Exit 0: one strict JSON dataset, even for failed predicates or missing laboratory
  evidence. It includes eight stored table populations with typed cells, 60 mapped
  predicate identities, exact row anchors, counts, a scoped source fingerprint and
  five descriptive lab series. See the [dataset v1 specification](design/fluid-qc-dataset.md).
- Exit 1: no partial JSON; show the reason on stderr with a refresh/recovery action.
  Do not create or upgrade the workspace using this read operation. An unknown
  revision, unreadable workspace or invalid required stored source is a refusal.
- For native visualizations, preserve the declared units, region keys, branch keys,
  exact source-row identifiers and the separation of captured lab data from stored
  PVT tables. Missing or refused lab evidence does not invalidate available table
  plots. Display the explicit `laboratory_matching.artifact_selection` state and
  reason; do not replace absent points with zero or synthesize matches.
- `engineering_eligibility` remains `not_evaluated`. Predicate outcomes, the stored
  fingerprint, and even a verified registry digest are not engineering acceptance,
  policy severity, freshness or a QC run identity. Keep the established review
  workflow unchanged until the separate acceptance integration is implemented.

Core owns the read, rule evaluations and artifact selection. No HTML parsing,
notebook execution, EOS recomputation, write, new database schema, or new server
is needed. The selected revision's linked report is used only as registry metadata;
the HTML bytes need not exist. Studio must not autonomously select payloads from
files or recalculate engineering rules. This command is independent of the existing
report display and can be used for built and imported fluid model revisions.

## Read-only fluid acceptance preflight (#604)

Feature-detect the additive `fluid review-preflight` declaration (contract 1,
schema unchanged). It consumes one versioned JSON request through standard
input; invoke in the background with the exact selected workspace config,
not through shell interpolation or temporary request files.

```sh
arsnt --config <workspace.toml> fluid review-preflight --request-stdin --json
```

Request schema `arsnt.fluid_preflight_request` v1, exact example (illustrative
digests; replace with the displayed validated summary/finding identities):

```json
{
  "schema": {"name": "arsnt.fluid_preflight_request", "version": 1},
  "version_id": 1,
  "review_id": "review-id",
  "inventory_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "intents": [
    {
      "scope": "fluid.stored_curves.preview",
      "finding_sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
      "justification": "Engineering rationale for the exact warning",
      "confirmed": true
    }
  ]
}
```

Each intent is a draft from the selected material warning. Empty/partial
batches allowed, but every supplied intent must match. Unknown, missing or
duplicate keys, wrong schema/types, invalid UTF-8, invalid/duplicate warning
identities, false confirmation and blank rationale are refused. Transport
limits (declared in the contract) are 262144 UTF-8 bytes including JSON
and 512 intents; never truncate or silently omit intent records to meet
limits. No credentials, actor identity, acceptance flags or arbitrary
receipt paths/IDs are accepted.

Exit 0: `arsnt.fluid_preflight` v1. Validate exact request identities and
schema, then use the returned `revision_sha256`, `inventory_sha256`,
`receipt` (Core `file_id` and `file_sha256`), `source_check`
(`matched_at_capture`), and `intent_batch_sha256` (the Core canonical
batch binding including justification). `bound_intents` lists scope,
finding, rule/version, run/snapshot and evidence references, not the
justification text. `legacy` gives the existing status, exact report ID/
digest, submission timestamp, guard outcome/reason and open change
comment IDs. `blockers` lists Core code, scope, rule and finding where
applicable; `draft_intent_supplied` does not clear the original blocker.
The response always has `engineering_acceptance: "not_evaluated"` and
`acceptance_enabled: false`. No engineering verdict or decision token.
The receipt must already be registered; this operation never registers
evidence or updates anything. The current verified source was checked
only as of capture, not indefinitely. No approval or warning policy
calculation or acknowledgment in Studio.

Exit 1: no stdout JSON; stderr refusal including stale source, missing
or corrupted receipt, malformed or mismatched intents. Refresh the
review on stale evidence, never retry with a different identity/automatic
registration, never fall back to direct database writes. Standard CLI
argument syntax errors use argparse's normal exit. A successful diagnostic
must not enable actual acceptance: future authenticated human decision
transactions must independently revalidate the approved policy and all
guards. Keep the existing approval path unchanged; this slice is a
read-only preflight capability.

## Consolidated fluid draft review and selected-scope evidence (#580)

These additive contract-1 commands do not replace `fluid qc-data` or established
acceptance controls. Feature-detect both commands and their version-1
`dataset_schema` entries. Old Core: keep the existing review/plot path.

```sh
arsnt --config <workspace.toml> fluid review-data <version_id> --review-id ID --json
arsnt --config <workspace.toml> fluid review-evidence <version_id> --review-id ID --scope SCOPE --inventory-sha256 SHA256 --json
```

Use a caller-generated nonblank review ID, retained across the summary and its
evidence requests. Summary schema `arsnt.fluid_review_summary` v1 returns
`inventory` (all six ordered scopes, recorded state, rule assessments and refs)
and `inventory_sha256` (SHA-256 of canonical inventory JSON: sorted keys,
compact separators, ASCII escaping, no NaN). There are no raw evidence document
bodies in the summary. Do not interpret recorded rules as successful QC.

Evidence schema `arsnt.fluid_review_evidence` v1 returns `version_id`,
`review_id`, `revision_sha256`, `inventory_sha256`, `engineering_acceptance`,
and one `evidence` object containing `scope`, `source`, `sha256`,
`canonical_json`. Hash the ASCII bytes of the decoded `canonical_json` string
directly, then parse that string and resolve the finding's JSON Pointer
against it. Match the selected scope, source and digest to the summary;
validate request identity and discard late responses for a different review.

Both commands execute a fresh single capture in the background; the latter
refuses if the entire inventory digest differs from the requested snapshot.
Exit 0 returns the draft data even with mandatory failures, warnings or
unavailable lab diagnostics. Exit 1 is stderr-only refusal: refresh the
summary on a changed inventory; do not mix old findings with new evidence.
Do not use this digest as source authentication or a freshness guarantee after
capture. The summary and selected scope reduce transfer, not necessarily
capture cost or individual scope size. No DB/file writes or cache, no
engineering acceptance (`not_evaluated`), and no new approval authority.

## Draft fluid review receipt registration and historical lookup (#602)

Additive contract-1 commands, schema unchanged. Feature-detect both exact
command declarations and `dataset_schema: {name: "arsnt.fluid_review_receipt",
version: 1}` before use. Do not fall back to writing SQLite or treating an
unregistered bundle as a receipt.

```sh
arsnt --config <workspace.toml> fluid review-register <version_id> --review-id ID --inventory-sha256 SHA256 --json
arsnt --config <workspace.toml> fluid review-receipt <version_id> --review-id ID --inventory-sha256 SHA256 --json
```

- **Registration writes:** explicitly register the exact displayed inventory
  as immutable draft evidence in Core's existing file registry. Core captures
  current source under its writer transaction and refuses differing inventory,
  conflicting records, corruption or invalid workspace. Exact fresh retries
  reuse the same receipt. Never auto-register on merely opening or inspecting
  a read-only view; future decision preparation can invoke this operation
  without adding another mandatory engineer click.
- **Historical lookup reads:** verify the registered receipt and bundle for
  the exact expected inventory without refreshing source data or adopting an
  orphan. It is valid to retrieve history after source data changes. This is
  not a currentness check and must not prepare a decision by itself.
- Exit 0: one strict JSON receipt with `schema`, `version_id`, `review_id`,
  `inventory_sha256`, `file_id` (Core registry ID), `file_sha256` (whole
  immutable bundle digest), `source_check` (`matched_at_capture` for register,
  `not_checked` for historical lookup), `engineering_acceptance`
  (`not_evaluated`) and `acceptance_enabled` (false). Verify schema and all
  displayed request identities. The neutral receipt file ID is not a legacy
  QC report file ID. No filesystem paths, caller-provided receipt, actor or
  approval are accepted.
- Exit 1: stderr-only refusal; refresh a stale review, never substitute
  another receipt. A failed registration can leave an unregistered immutable
  file after publication but before DB commit; a fresh identical retry may
  recover it, not arbitrary orphan adoption. Missing/older workspaces are
  refused, never silently created or upgraded. Syntax errors follow ordinary
  CLI argument parsing.
- Neither operation accepts/acknowledges findings, changes model status,
  or proves complete engineering policy. Even `matched_at_capture` is
  only an as-of capture observation. A future authorized decision must
  independently revalidate current source, approved policy, exact warnings,
  actor and legacy gates; receipt success must not enable approval.

## Read-only native rock (SCAL) QA/QC data (#475)

`arsnt --config <workspace.toml> res qc-data <version_id> --json` is an additive command, with contract 1 and
the database schema unchanged. Feature-detect the `commands["res qc-data"]` entry **and** its `dataset_schema`
(`name` = `arsnt.rock_qc_dataset`, `version` = 1) before using it. Older Core versions may declare the same
contract without this command; keep the existing res report view in that case. If the dataset schema is
unsupported, do not guess its format. Run it with the existing configured Core launcher in a background task, and
check the schema identity and the exact `revision.id` before displaying the result.

- Exit 0: one strict JSON dataset with exactly the declared top-level keys, even when it holds failed checks,
  not-evaluated outcomes or region arrays that could not be read. It includes the five stored saturation tables
  and ROCK with typed cells and units, SATNUM/ROCKNUM provenance, the validator's and the QC notebook's checks as
  outcomes, derived end points, counts and a scoped source fingerprint. See the
  [dataset v1 specification](design/rock-qc-dataset.md).
- Exit 1: no partial JSON; show the reason on stderr with a refresh/recovery action. An unknown res revision,
  a missing, older or newer workspace, pending migrations or invalid stored structure is a refusal. This read
  never creates or upgrades the workspace.
- Region arrays: the only files read are the SATNUM/ROCKNUM arrays the revision registers, at their registered
  path, and only when their size and SHA-256 match the registry (no symlink, regular files only). A missing,
  changed or refused array is not a refusal: display `region_sources[*].array.state` and `reason`, and treat
  coverage outcomes `not_evaluated` as unknown, never as one region.
- For native views, keep the declared units, SATNUM keys, typed row references and the label of
  `derived_end_points` as derived values (not stored rows). Do not replace null or invalid cells with zero.
- `simulator_endpoints` (#477) are OPM Flow's unscaled table endpoints (SWL, SWCR, SWU, SGL, SGCR, SGU, SOWCR,
  SOGCR) per SATNUM, with TOLCRIT's simulator default: use them for endpoint tables and range bars, label them
  as unscaled table endpoints (a deck's ENDSCALE or TOLCRIT is not seen), and show each `state`/`reason`. They
  carry no pass/fail; do not derive ordering verdicts in Studio.
- Since #479 each entry also has KRW, KRWR, KRG, KRGR, KRO, KRORW, KRORG, PCW and PCG (Kr dimensionless, Pc in
  the stored unit), with `interpolation` and `depends_on` where OPM interpolates, and `phase_activity`, inferred
  from the stored tables. Show `not_applicable` (inactive phase, missing table) and `not_evaluated` (for example
  `sof2_not_stored`) as such, never as zero.
- `rock_pore_volume` (#481): OPM Flow's formula (`1 + x + x²/2`, `x = cr·(p − p_ref)`, only when `cr > 0`; not
  `exp`) and each ROCK record's stored `p_ref` and `cr` with units and row reference. Plot the multiplier from the
  formula over the range shown; Core samples no curve. Label ROCK records by
  `record_selection.stored_selector` (#487): with `ROCKNUM`, record n is ROCKNUM region n; with `PVTNUM`, do not
  label them as ROCKNUM regions. `revision.rock_selector` gives the same value.
- `rock_record_selection_qc` (#490): the selector's provenance, ROCKNUM coverage against the ROCK records
  (`missing_records`, `numbering`, `problems` mirroring the deck build's #485 checks) with explicit
  `not_evaluated`/`not_determined` states, and `deck_behaviour` (`not_determined`: a deck's pass-through ROCKOPTS
  or ROCKCOMP is not visible to a res version). Evidence only: show `problems` as context, not as QC outcomes;
  they change no outcome, count or eligibility.
- `rock_table_origin` (#489): per SATNUM, `corey` (parameters `given` or `defaulted`, with the default used),
  `measured_tables` (name, source and `pc_not_given` row references: those stored 0s are stand-ins, not
  measurements; don't plot them as measured Pc), `imported_deck`, `not_recorded` or `invalid`, each with a reason.
- The stored-source fingerprint is format `arsnt.rock_qc_source.v2` since #487 (it covers `rock_selector`):
  compare fingerprints only within one format.
- `engineering_eligibility` stays `not_evaluated`. Outcomes, the fingerprint and a verified array digest are not
  engineering acceptance, policy severity, freshness or a QC run identity
  (`immutable_run_binding_not_implemented`). Keep the established review workflow unchanged.

Core owns the read and the rule evaluations. There is no laboratory artifact to select (no lab SCAL is stored),
and the res QC report HTML is not read. No notebook execution, write, new database schema or new server is
needed.

## Read-only restart state slices (#546)

`arsnt results state <run_id> --json` reads a run's restart state from its output folder: one `.UNRST`, and the
`.EGRID` of the same case. It reads only; it hashes nothing, and it opens the database read-only, for the run's
output folder.

- **Without a slice:** `run`, `files` (UNRST and EGRID: `path`, `size_bytes`, `modified`), `grid` (`dims`,
  `active_cells`), `unit_system` (from the restart header) and `steps`, each with `index` (the report step as the
  file numbers it), `date`, `elapsed_days` and `keywords`.
  - A cell keyword is a numeric array with one value per active cell, as written. Nothing is derived.
  - Only headers and the array index are read.
  - **`regions` (#573):** the INIT file of the same case gives the region numbers OPM Flow used: its integer
    arrays with one value per active cell whose names end in `NUM` (FIPNUM, SATNUM, EQLNUM, ...), as written. Each
    is `keyword` and `values`, a list of `value` and `cells`. Core doesn't choose which count as regions. `files`
    gains `INIT`.
    - **Null with `regions_reason`** when the folder has no INIT file of the case, or its INTEHEAD gives other grid
      dimensions or another active-cell count than the EGRID. The rest of the listing still answers.
- **The run's grid against its deck's geo version (#550), in the listing only:** `geo` gives the run's `deck_id`
  and `geo`, or `geo` null with a `reason`.
  - **`geo`:** `geo_version_id`, `model_name` and `version`; `dims` (the geo version's) and `run_dims` (the
    EGRID's), and `same_dims`. Where the dimensions differ, nothing else is compared.
  - **`actnum_source`:** where the geo version's ACTNUM was read: a registered ACTNUM, the grid file, or "none
    registered: every cell active".
  - **`actnum`, where the dimensions match:** `counts` of cells active in both, active in the geo version only,
    active in the run only, and inactive in both. `cells` lists the cells active on one side only by I, J, K, up to
    `listed_up_to` (1,000) of each kind; the counts are always whole. `same` is true when no cell differs.
    `actnum` is null with a `reason` where the geo version's file changed since it was registered.
  - **`geometry`:** "not compared". COORD and ZCORN aren't read, so the same ACTNUM doesn't mean the same grid.
  - **`qc` (#578), where the dimensions match:** the geo version's QC findings with status warn or fail that name
    cells or layers (#497's `affects`), as its QC run wrote them in `qc_summary.json`, in the file's order. Each is
    `area`, `check`, `status`, `detail`, and `cells` (`count`, `ijk` 1-based, `truncated`: up to 1,000 cells as
    written, the count exact) and/or `layers` (1-based K). `file` (`path`, `size_bytes`, `modified`) and
    `findings_total`, every finding in the file.
    - **Passed through:** nothing is re-evaluated and no QC is run; findings that pass, are n/a, or name only
      wells or zones are left out. The file isn't hashed.
    - **Null with `qc_reason`:** the dimensions differ or aren't recorded; the geo version has no QC summary; it
      isn't JSON or has no findings list; or a finding's cells or layers aren't in #497's form or lie outside the
      grid. A different ACTNUM doesn't block it: cells are by I, J, K.
  - **Bounded and read-only:** only the two ACTNUM arrays are read. The geo version's comes from #544's derived
    copy when there is one (named by the registered hash); otherwise its file is hashed and parsed, and no copy is
    written.
- **With `--step N --kw NAME` and one of `--layer K`, `--row J` or `--column I`** (1-based):
  - `step`, `keyword` and `unit` (the Eclipse convention for the header's unit system, `convention`; or null with a
    `reason`);
  - `slice` (`axis`, `index`, `rows` and `columns` as `K`, `J` or `I`, `shape`);
  - `values`: rows × columns of global cells. Inactive cells (EGRID ACTNUM 0) are null, never 0, and so is a value
    held as NaN or infinity;
  - `stats` over the slice: `min`, `max`, `count`, `inactive` and `non_finite`.
  - `connections` (#558): the step's well connections that lie in the slice, each `well`, `i`, `j`, `k` (global,
    1-based), `status` (ICON's value as written) and `status_label` (opm-common's reading: above 0 "open", "shut"
    otherwise), in the order the file writes them.
    - **Read from the restart file only:** ZWEL, IWEL and ICON at that step, sized by INTEHEAD, at the positions
      opm-common defines (`VectorItems`). What OPM Flow connected, not the deck's COMPDAT.
    - **`[]`** when the step has no wells. **Null with `connections_reason`** when INTEHEAD names wells but the
      arrays are missing, their sizes don't match INTEHEAD, or a connection lies outside the grid: never trimmed.
    - **Local grids:** their connections aren't read; `connections_note` says so when the file has local grids.
  - **Read (#584):** of that step's array of that keyword, only the slice's cells; and that step's well arrays.
    - **How:** the UNRST's record headers are walked to the array, and only the data records the slice's cells fall
      in are read, only the values asked.
    - **Checked:** the array found must be the one opm.io's index lists for the step (name, type, count), and each
      data record read must hold the byte count its header gives. No full-grid value array is built.
    - **Which files:** big-endian binary UNRST with 4-byte record markers, as OPM Flow writes them; arrays under
      2³¹ values.
    - **The grid (#594):** the EGRID's ACTNUM is read whole, once per answer, for listings too; the dimensions come
      from its GRIDHEAD. An EGRID without a GRIDHEAD, or whose GRIDHEAD gives no dimensions, is refused.
- **With `--region NAME=N` as well (#573):** the slice within one region of the run's INIT file, one keyword and one
  value.
  - **Values:** cells outside the region are null. `stats` adds `outside_region`, the active cells outside it, kept
    apart from `inactive`; `min`, `max`, `count` and `non_finite` are over the region's cells only.
  - **Echo:** `region` gives `keyword`, `value` and `cells_in_slice`, and `files` gains `INIT`.
  - **Unchanged:** `connections`, all of the slice's, since a well isn't in a region.
  - **Read:** one INIT array besides the slice's.
  - **Refused:** several values (`FIPNUM=2,3`); a name not ending in `NUM`; no INIT file, or one for another grid;
    a keyword the INIT file doesn't hold as an integer array per active cell; a value no cell holds; a region
    without a slice.
- **Refused (exit 1, the reason on stderr):** no output folder, UNRST or EGRID; several cases in the folder; a
  restart header whose grid dimensions or active-cell count differ from the EGRID's; a step or keyword not written;
  a slice outside the grid; a region as above; a slice's array that the file doesn't frame as its header says, is
  truncated, or isn't the one opm.io's index lists (#584: no fallback to reading the whole array).

Nothing is judged: no thresholds, no classes. Map coordinates, time series per cell and derived quantities are not
part of it, nor region averages or in-place volumes. `tools/bench_results_state.py` measures it.

## A deck's initial state as slices (#747)

`arsnt deck init-state <deck_id> --json` reads the initialization view's own restart, EGRID and INIT files with
`results state`'s reader: the same `files`, `grid`, `unit_system`, `steps`, `regions` and `geo`, and with `--kw NAME`
and one of `--layer K`, `--row J` or `--column I` (and `--region NAME=N`) the same slice. What differs:

- **`deck`** (`id`, `name`, `status`) takes the place of `run`.
- **Report step 0 only.** `steps` holds that one; there is no `--step`. The view's other step is the 0.0001 day Flow
  needs to write the initial state. A view whose restart file begins later is refused.
- **`view_sha256`**, in the listing and in every slice: the view read, the value `deck qc-data` gives in `init_view`.
  Two answers with different values describe different views. A view made again during the read is refused.
- **`view_current` and `view_not_current_reason`**, in the listing: #622's check below. A view that is no longer the
  deck's is still given. A slice doesn't repeat the check, which hashes the case files.
- **No `connections`:** the view opens no well. `completions` in `deck qc-data` has the deck's connections.
- **Nothing is derived:** SOIL isn't given, since Flow doesn't write it.
- **Refused (exit 1, the reason on stderr):** no initialization view, or one that can't be read; a keyword without a
  slice, or the reverse; and what `results state` refuses.

## Fluids in place and regions by zone and by layer (#757)

`arsnt deck init-zones <deck_id> --json` sums the initialization view's cells per stored zone and per K layer. It reads
the view's files as they are, so a view needn't be remade and its acceptance stands. Nothing is judged.

- **`deck`, `view_sha256`, `view_current` and `view_not_current_reason`** as `deck init-state` gives them (#747);
  `grid`, `unit_system`, and the deck's `geo_version_id`.
- **`components`:** #608's seven, each with `sums` (its formula), `unit`, `status`, `reason`, `missing` and `field`, the
  sum over every active cell. A component that isn't evaluated is null in every row. `basis` is #608's, with the
  `fvf_arrays` used.
- **`region_arrays`:** PVTNUM, SATNUM, EQLNUM and FIPNUM, each with `written` and a `note`. One Flow didn't write counts
  as region 1 everywhere.
- **`zones` and `layers`:** `status`, `reason`, `rows` and `sum` (of `cells`, `pore_volume` and `fluids` over the rows).
  - **Each row:** `first` and `last` (its K layers, 1-based), `cells` (active), `pore_volume` (RPORV), `fluids` (per
    component), and `regions`: per array, each region number present with its `cells` and `pore_volume`. A zone's row
    has its name in `zone`.
  - **`layers`** has a row for each layer with an active cell. A layer is not a zone.
  - **`zones`** are the geo version's stored ones, top first; one without an active cell has a row of zeros. They are
    `not_available`, with a `reason`, where none are stored (an imported grid) or where their layers don't add up to
    the grid's.
- **Flow has no value per zone or layer**, so none is given beside Core's. `independent_fip` compares the field and the
  FIPNUM regions with Flow's.
- **Refused (exit 1, the reason on stderr):** what `deck init-state` refuses, and a view without RPORV (made before
  #608).

## Whether a simulation reached its end (#801)

`arsnt results qc-data` gives `execution_vs_qc.simulation_ended`, from the run's Flow log and apart from its stored
status: true when the log says the simulation ended, false when it doesn't, null without a log. While it is false and
the run is neither queued nor running, `scope_gaps` has `simulation_did_not_reach_its_end`: the run's results stop
partway, also when its status is `stored`. It is no QC verdict. `log_diagnostics.pct` and `sim_s` (the percent of the
simulated time and Flow's own seconds) were always null before.

## Mobile water above the OWC (#766)

`arsnt deck init-mobile-water <deck_id> --json` counts, per EQLNUM region, the active cells whose centre is above the
stored OWC and whose SWAT is above the critical water saturation. It reads the initialization view's files as they are.

- **`deck`, `view_sha256`, `view_current` and `view_not_current_reason`** as `deck init-state` gives them (#747);
  `grid`, `unit_system`, `units.depth`, and `pore_volume`, the array summed (`RPORV`, else `PORV`).
- **`swcr_source`:** `tables`, the res version's saturation tables as OPM derives SWCR from them (#477), by SATNUM; or
  `init`, Flow's own SWCR per cell, where `endpoint_scaling` is true. Null where neither can be used.
- **`saturation_tolerance`** (1e-6): SWAT counts as above SWCR beyond it, since the restart is single precision.
- **Each region:** `eqlnum`, `status`, `reason`, `owc_depth`, `cells`, and where `status` is `available`:
  - `above` (every cell above the OWC) and `mobile` (those with mobile water), each with `cells` and `pore_volume`;
  - `unknown_cells`: above the OWC, with a SWAT or SWCR that isn't finite, so in `above` only;
  - `shallowest_depth` and `height_above_owc` of the shallowest such cell, `max_excess` (the largest SWAT − SWCR), null
    without one; `swcr`, the `min` and `max` over the cells above the OWC;
  - `bin_thickness` and `bins`: #609's depth bins that have a cell above the OWC, each with `top`, `bottom`, `above`
    and `mobile`; without DZ there are none, and `bins_reason` says so.
- **`not_evaluated`, with a `reason`:** no stored OWC, no SWAT, a SATNUM without a water table, end-point scaling on
  without SWCR in the INIT file, or no way to tell whether it is on.
- **`judged`** is false: no pass, fail or warning. `note` says a capillary transition zone can explain mobile water.

## Whether the initialization view still describes the deck (#622)

`arsnt deck qc-data <deck_id> --json` says whether its initialization view still describes the deck as it is now. It
uses the check that accepting the view and running the deck already use: the deck file, the files its runs read, the
study's Flow options and the view's case files, each against what the view records it was made from.

- **`init_view.current`:** true or false; null when there's no view.
- **`init_view.not_current_reason`:** why not, as the check words it ("its deck file changed", "files its runs read
  changed (…)", …); null when current.
- **`acceptance_gate.view_current`:** the same value, beside `review_state`.
- **`scope_gaps`:** gains `init_view_not_current` when false.
- **When it happens:** for example, when Flow refuses a changed deck at its dry run. Making the view again stops
  before its folder is cleared, so the earlier view stays.
- **What it means for the other blocks:** the view's `independent_fip`, `depth_profiles` and `region_references` are
  still given, but describe the earlier deck. Acceptance and the run already refuse such a view; Studio shouldn't
  present it as the deck's.

## Fluid in place from the initialized cells (#608)

`arsnt deck qc-data <deck_id> --json` (`arsnt.init_qc_dataset` v1, #522) gives `independent_fip`: the deck's
initialization view summed cell by cell, set beside OPM Flow's own fluids in place. Nothing is judged.

- **Where it comes from:** the initialization view (`arsnt deck init`) asks Flow, at report step 0, for its per-cell
  formation volume factors (RPTRST `BO`, `BG`, `BW`) and its pore volume at pressure (`RPORV`, the one its own fluids
  in place use). For `BO`, OPM 2026.10 writes `1OVERBO` (1/Bo, what its fluids in place multiply by), later versions
  `BO` as well; Core uses `1OVERB<x>` where written, else `B<x>`, and `fvf_arrays` names which. Its summary also gains Flow's split vectors (`FOIPL`, `FOIPG`, `FGIPG`, `FGIPL` and their region
  forms). The view records the sums in `init_view.json`; `deck qc-data` passes them through.
- **The sums,** per active cell, over the field and each FIPNUM region (one region when there is no FIPNUM):
  - `oil_liquid` PV·So/Bo; `oil_vaporized` PV·Sg·Rv/Bg; `oil_total` their sum (liquid only where RV isn't written);
  - `gas_free` PV·Sg/Bg; `gas_dissolved` PV·So·Rs/Bo; `gas_total` their sum (free only where RS isn't written);
  - `water` PV·Sw/Bw;
  - So = 1 − SWAT − SGAS, a phase not written counting 0, as Flow reads a restart.
- **Each row:** `component`, `sums`, `flow_vector` (`FOIPL`, or `ROIPL:2` for a region), `unit` (Flow's), `core`,
  `flow`, `abs_delta` (core − flow), `rel_delta` (over |flow|; null where Flow's value is 0, with `flow_zero` true),
  `status` (`evaluated`, or `not_evaluated` with a `reason`: an array not written, named in `missing`, or a value that
  isn't finite).
- **`basis`** says what was used. `pvt_evaluation` is "not evaluated": Flow's FVFs are taken as written, so Flow's
  PVT evaluation isn't checked. `judged` is false: no tolerance, no pass or fail.
- **`status` `not_available`, with a `reason`:** no initialization view, a view made before #608 ("make it again"), or
  a restart file without RPORV.
- **`scope_gaps`:** `independent_fip_reconciliation_not_evaluated` while it isn't available; otherwise
  `fip_pvt_evaluation_not_independent`, and `independent_fip_partial` when a field component wasn't evaluated.
- **Acceptance:** the view's deck asks Flow for more, so a view made again has another hash and an earlier acceptance
  of it is stale (maintainer's decision on #608).

## Pressure and saturations against depth (#609)

`arsnt deck qc-data <deck_id> --json` gives `depth_profiles`: the initialization view's report step 0, per EQLNUM
region (one region when there is no EQLNUM), summarized by depth. Nothing is judged.

- **The bins:** each region's active cells, by cell-centre depth (INIT's DEPTH), in bins one `bin_thickness` thick:
  the region's median active-cell thickness (INIT's DZ), so the bins follow the model's layering. The first bin
  starts at the region's shallowest cell centre; a bin with no cell is left out. Without DZ, the region is
  `not_available` with a `reason`.
- **Each bin:** `top`, `bottom`, `cells`, `pore_volume`, and for each of `PRESSURE`, `SWAT`, `SGAS` and `SOIL` (those
  written; `quantities` lists them) its `min`, `max`, `pv_mean` (pore-volume-weighted) and `non_finite` (values left
  out). SOIL is 1 − SWAT − SGAS, as in #608.
- **`pore_volume`** names the weights: `RPORV` (Flow's, at pressure, #608) where written, else INIT's `PORV`.
- **Each region:** `eqlnum`, `cells`, `bin_thickness`, `bins`, and `contacts`: the res model's datum depth and
  pressure, OWC and GOC as stored, or null with `contacts_reason`.
- **`scope_gaps`** gives `pressure_saturation_depth_profiles_not_extracted` while there are no profiles. A view made
  before #609 says to make it again. The hydrostatic profile is below (#751).

### Rs and Rv against depth (#743)

The same bins also give `RS` and `RV`, where Flow wrote them. `ratio_quantities` lists them, apart from `quantities`,
because they are neither a pressure nor a saturation.

- **Each bin:** `min`, `max`, `pv_mean` and `non_finite` as above, over the cells that have the phase: oil for `RS`,
  free gas for `RV`. `phase_absent` counts the cells left out for having none, `phase_unknown` those whose saturation
  isn't finite. A bin with no such cell has null values.
- **`units`** gives `RS` and `RV` in the run's unit system (INIT's INTEHEAD): sm3/sm3, or Mscf/stb and stb/Mscf.
- **`saturation_tolerance`** (1e-6): a saturation this close to 0 counts as 0, since the restart is single precision.
- **`ratios_not_available`** gives the reason for each one left out. A view made before #743 says to make it again.

### Phase densities, saturation pressures and the hydrostatic profile (#751)

The view asks Flow for its densities and its bubble and dew point (`DEN`, `PBPD`). Core evaluates no PVT.

- **`density_quantities`:** `OIL_DEN`, `GAS_DEN` and `WAT_DEN`, in `units.density`. **`saturation_pressures`:** `PBUB`
  (where RS is written) and `PDEW` (where RV is), in `units.pressure`. In each bin, as `RS` and `RV` are: over the
  cells that have the phase, with `phase_absent` and `phase_unknown`. `densities_not_available` and
  `saturation_pressures_not_available` give the reason for each one left out.
- **Each region's `hydrostatic`:** `status`, `reason` and `columns`. The profile starts at the stored datum depth and
  pressure and integrates Flow's density: gas above the GOC, oil between the contacts, water below the OWC, with the
  stored capillary pressures at the contacts. A contact not stored bounds no column.
- **Each column:** `phase`, `top` and `bottom`, `density_cells` (the region's cells with that phase), `density_top` and
  `density_bottom` (their depths), and `extrapolated`: whether the nearest density was used beyond them.
- **In each bin of an `available` region:** `HYDROSTATIC` and `PRESSURE_DIFFERENCE` (Flow's PRESSURE minus the
  profile), each with `min`, `max`, `pv_mean` and `non_finite`. Otherwise the bins don't have them.
- **`not_available`, with a `reason`:** no stored contacts or datum, a GOC below the OWC, or a column between the datum
  and the cells whose phase no cell of the region has.
- **`hydrostatic_basis`** says what was used. PRESSURE is the oil phase's, so in the water and gas columns the
  difference includes the cell's capillary pressure, which isn't corrected for. The profile checks the datum, the
  contacts and the pressure trend, not the densities. `judged` is false.
- **`scope_gaps`:** `hydrostatic_profile_not_computed` when no region has one, `hydrostatic_profile_partial` when some
  do. A view made before #751 says to make it again.
- **Acceptance:** the view's deck asks Flow for more, so a view made again makes an earlier acceptance stale.

## How the initial saturations are distributed (#743)

`arsnt deck qc-data <deck_id> --json` gives `saturation_distributions`: SWAT, SGAS and SOIL at report step 0, per
EQLNUM region (one region when there is no EQLNUM). Nothing is judged.

- **`edges`:** 20 equal bins from 0 to 1. A bin holds its lower edge; the last one also holds 1.
- **Each region:** `eqlnum`, `cells`, `pore_volume`, and under `saturations`, per quantity, `cells` and `pore_volume`
  as lists with one value per bin.
- **Counted apart:** `below_0`, `above_1` and `non_finite`, each with its cells and pore volume. With the bins they add
  up to the region. These values are never moved into a bin.
- **`saturation_tolerance`** (1e-6): a value this close to 0 or 1 counts as 0 or 1. An inner edge has no tolerance.
- **`pore_volume`** names the weights, `RPORV` or `PORV`, as for the depth profiles.
- **`not_available`** gives the reason for a phase Flow didn't write. Without a block, `scope_gaps` has
  `saturation_distributions_not_extracted`; a view made before #743 says to make it again.

## Each region number names a table the deck has (#618)

`arsnt deck qc-data <deck_id> --json` gives `region_references`: each SATNUM, PVTNUM, EQLNUM and ROCKNUM value the
initialization view's active cells hold, beside the tables the deck's stored fluid and res versions hold for that
number.

- **The tables, per array** (from the deck's versions):
  - SATNUM: `swof`, `sgof`, `swfn`, `sgfn`, `sof3`;
  - PVTNUM: `pvto`, `pvdo`, `pvtg`, `pvdg`, `pvtw`, `density`;
  - EQLNUM: `contacts`, `rsvd`, `pbvd`;
  - rock records go with the array the res version selects them by (`rock_selector`, PVTNUM by default, or ROCKNUM,
    #485). ROCKNUM is listed only when rock is selected by it.

  The kinds checked for an array are those its models hold for any number.
- **Each array:** `array`, `written` (false: not in the INIT, so every active cell counts as region 1, as Flow reads
  a deck without it, with a `note`), `status`, `values` and `unused`.
- **Each value:** `value`, `cells`, `pore_volume` (`pore_volume` at the top names RPORV or PORV), `tables` (kind →
  whether this number has one), `missing`, and `status`: `fail` when a kind is missing, else `pass`.
- **`unused`:** each stored table number no active cell uses, as `{table, value}`, with no status (maintainer's
  decision).
- **`not_evaluated`, with a `reason`:** an array whose models hold no table selected by it, as for a deck imported
  without stored tables. No fallback to TABDIMS or EQLDIMS counts.
- **`deck_checks`:** one check per array evaluated, in area `regions` (`satnum_tables` …), pass or fail, so
  `deck_consistency_check_failures` counts a failure.
- **`scope_gaps`:** `region_references_not_evaluated` while not available (a view made before #618 says to make it
  again); `region_references_partial` when an array wasn't evaluated.

## Do the stored tables span the initial state (#638)

`arsnt deck qc-data <deck_id> --json` gives `table_coverage`: each PVTNUM and SATNUM value's active cells at report
step 0, beside the range of each table the deck's stored fluid and res versions hold for it. Nothing is judged
(`judged` false): Flow extrapolating isn't an error by itself.

- **What is set beside what:**
  - PVTNUM: initial `PRESSURE` beside the pressures of `pvto` (saturated and undersaturated rows), `pvdo`, `pvtg`
    and `pvdg`; `RS` beside `pvto`'s Rs; `RV` beside `pvtg`'s Rv.
  - SATNUM: `SWAT` beside `swof`'s or `swfn`'s Sw; `SGAS` beside `sgof`'s or `sgfn`'s Sg; SOIL (1 − SWAT − SGAS, as
    in #608) beside `sof3`'s So.
- **Each array:** `array`, `written` (false: every active cell counts as region 1, with a `note`, as in #618),
  `status` (`evaluated`, or `not_evaluated` with a `reason`) and `tables`.
- **Each table:** `table`, `column`, `quantity`, `status` (`not_evaluated` when the restart file doesn't write the
  quantity) and `values`.
- **Each value:** `value`, `status`, `table_min`, `table_max`, `cells`, `pore_volume`, `cell_min`, `cell_max`,
  `below_cells`, `below_pore_volume`, `above_cells`, `above_pore_volume`, `non_finite` (left out of the rest). A value
  with no such table is `not_evaluated` (`region_references` says so as a failure). `pore_volume` at the top names
  RPORV or PORV.
- **End-point scaling:** `endpoint_scaling` gives `on` (the INIT's LOGIHEAD ENDSCALE flag; null when it can't be
  read) and the end-point `arrays` the INIT holds. While it is on, or can't be told, SATNUM is `not_evaluated`:
  Flow rescales the tables per cell, so the stored range isn't the one it uses (maintainer's decision).
- **`not_applicable`:** `pvtw`, with its region values: one reference pressure, no range to span.
- **`scope_gaps`:** `table_coverage_not_evaluated` while not available (a view made before #638 says to make it
  again); `table_coverage_partial` when an array, table or value wasn't evaluated.

## The deck's well connections against the initialized grid (#642)

`arsnt deck qc-data <deck_id> --json` gives `completions`: each well's connections, read from the deck file by
opm.io's `Schedule` (the parser Flow shares) in a subprocess, beside the initialized cells. Nothing is judged
(`judged` false). Contact proximity is context, not a failure.

- **Which connections:** each well's connections at the first report step where OPM's Schedule gives it any.
  - `defined_step` and `defined_date` say when the well was defined, and `connections_step` and
    `connections_date` when its connections were taken (null, with a `note`, if it never has any).
  - The deck's raw COMPDAT records at that step (`compdat_step`; the well's first COMPDAT if the Schedule gives it
    none) are read too. OPM merges a cell connected twice into one connection, and drops a connection in an
    inactive cell, so these are seen only there. I and J default to the well's WELSPECS head, and K ranges are
    expanded.
  - A record naming wells by a pattern or a well list isn't expanded: it's listed under `not_evaluated_records`.
  - Out of scope: connection changes after that step, multi-segment wells and well controls.
- **Each connection:** `i`, `j`, `k` (1-based); `state`; `in_schedule` (false: only in COMPDAT, which OPM dropped);
  `cf` and `connection_depth` as OPM gives them, in the deck's units (`units`, by OPM's own factors); `active` (INIT
  `PORV` > 0); `cell_depth` (INIT `DEPTH`); `eqlnum`; the region's stored `owc_depth` and `goc_depth`;
  `below_owc_by` and `above_goc_by` (positive when below the OWC or above the GOC); the cell's initial `swat` and
  `sgas`; and `flags`.
- **`flags`:** each connection lists what applies to it, and `flags` at the top counts them:
  - `inactive_cell`: Flow drops it;
  - `not_in_schedule`: in COMPDAT but not in OPM's Schedule;
  - `connected_twice`: two COMPDAT records connect the cell, and the well's `repeated_cells` gives each record's
    typed factor (0 meaning computed). The Schedule's connection, what Flow uses, is the later record's;
  - `zero_factor`, `factor_not_given`: the factor OPM uses is 0 or less, or not finite. A typed 0 and a defaulted
    factor read alike, and OPM computes both, so the factor checked is OPM's;
  - `below_owc`, `above_goc`, with the saturations as context;
  - `outside_grid`.
- **Not available:** without opm.io, when it can't read the deck, or after a timeout, with the `reason`.
- **`scope_gaps`:** `completion_checks_not_evaluated` while not available (a view made before #642 says to make it
  again).

## A study's readiness in engineering terms (#660)

`arsnt study readiness <study> --json` gives each component (Geological, Fluid, Rock, Well) and the Reservoir case
as `not_started`, `in_progress`, `ready_for_review`, `accepted` or `needs_attention`, with a `label`, a plain
`reason`, a `next_action` naming the existing command (null when none), and Core's `detail`. It reads only. It is
built from the states Core already keeps, writes nothing, changes no acceptance rule and adds no approval step.
`engineering_acceptance` stays `not_evaluated`: *accepted* means the decision recorded today, not acceptance under
#439's versioned policy.

- **Components:** each gives its `latest` version (what's being worked on) and its `latest_approved` one, side by
  side. Neither is chosen as a baseline: explicit adoption is a separate decision.
  - Not started: no version yet, or no model named in the study.
  - In progress: the latest version is a draft, or fluid's automatic QC is `pending` (submitting records it so
    until its capture runs; the next action says how to retry an interrupted one).
  - Ready for review: `qc_ready` with its report, and `review readiness`'s guard passes.
  - Accepted: the latest version is approved.
  - Needs attention: rejected; `qc_ready` but the guard refuses it (open change comments, by the maintainer's
    decision, or a changed report); or fluid's automatic QC `failed`, or its lifecycle can't be read.
  - `detail`: `model_status`, and for `qc_ready` versions `review_guard` (the guard's reason),
    `open_change_comments` and, for fluid, `automatic_qc`.
- **Reservoir:** the study's latest deck (by the maintainer's decision), with `deck` {id, name, status}.
  - Not started: no deck. In progress: the deck is a draft, or its initialization view isn't made.
  - Ready for review: the view is current and no decision is recorded.
  - Accepted: the initialization is accepted, and still the deck's.
  - Needs attention: the deck failed validation; the view isn't current (`init_view.current`, #622); the
    initialization was rejected, or accepted on what is no longer the deck's; or the deck can't be checked.
  - `detail`: `deck_status`, `initialization` (accepted, rejected or waiting) and `view_current`. A deck's component
    versions are always approved: the schema refuses a deck on any other.
- `statuses` counts each status over the five; `spoken_summary` says it in a line.

## Automatic QC of geological, rock and well submissions (#669)

When a geo, res or well version is submitted, Core records an automatic QC observation for that exact submission
(version, QC report, submitted at), as it does for fluid (#624, under fluid's own commands):
- **pending:** recorded with the submission, in the same transaction;
- **captured:** the QC the build produced is there and readable, bound by digest:
  - the QC report: the registered one, on disk, with its registered bytes;
  - `qc_summary.json`, when the build's QC notebook ran (the version's QC folder holds its `payload.json`). A build
    with no payload, such as a deck rebuild or an import, has a static report and no summary: `"summary":
    "not_produced"`, which is captured, not failed;
- **failed:** with the reason, worded without local paths.

Core adds no check, threshold or finding here. A pending or failed capture doesn't stop the version being approved
(#669 D2): readiness shows it, as In progress or Needs attention, with the retry in its next action.

- `arsnt <geo|res|well> auto-qc-status <version_id> --json`, read only:
  - **schema:** `arsnt.model_auto_qc_status` v1;
  - **fields:** `schema`, `kind`, `version_id`, `state`, `report_file_id`, `submitted_at`, `evidence`, `reason`,
    `retry_allowed`, `engineering_acceptance` (always `not_evaluated`);
  - **`state`:** `not_submitted` (a draft); `not_recorded` (submitted before #669, with no observation);
    `pending`; `failed`; `captured`; or `stale` (captured, but the report or summary now differs from what was
    captured);
  - **`evidence`:** `report_file_id`, `report_sha256`, `summary` (`present` or `not_produced`), `summary_sha256`,
    and `findings` (the number of findings in the summary, or null).
- `arsnt <geo|res|well> retry-auto-qc <version_id> --report-id ID --submitted-at TIMESTAMP --json`:
  - captures the exact current submission again, not a decision;
  - **schema:** `arsnt.model_auto_qc_retry` v1;
  - **fields:** `schema`, `kind`, `version_id`, `state` (`captured`), `report_file_id`, `submitted_at`,
    `evidence`, `engineering_acceptance`;
  - **exit 1:** with the reason on stderr, for a submission that isn't the current one (nothing is recorded), or
    QC that still isn't there (recorded as failed).

## Warnings and their justification (#815)

`review readiness` gives `qc_findings`: what QC recorded for the submission that isn't a pass, or null when it can't be
read as it was submitted (the guard says why, reason `qc_summary_changed`). Each has:
- `finding`: its id, a digest of the version, the submission and what it says. A resubmission's is another.
- `source` (`validator` or `notebook`), `status` (`warn` or `fail`), `text` and `where` (or null);
- `rule` and `class`: the rule it breaks and the maintainer's class of it (`mandatory`, `material`, `advisory`), or null
  when nobody classed it;
- `needs_justification`: true for a material one;
- `blocks_approval`: true for a mandatory one (#818).

`review approve` and `approve-together` take `--justify <finding> <text>` for each finding that needs one.
- Without all of them, nothing is recorded: exit 1, naming them. So is a blank text, or a finding of another submission.
- A program that names what it showed (`--qc-report`, `--submitted`) is refused before the confirmation; a person who
  doesn't is asked for each at the terminal.
- `recorded_decision.justifications` lists what was recorded: the findings' fields and `justification`.
- While a finding has `blocks_approval`, every approval is refused, `[study] auto_approve` included (guard reason
  `mandatory_check_failed`, #818). Nothing overrides it; rejecting stays possible. A check that didn't run isn't listed
  and doesn't block.

## Approving several versions together (#814)

`arsnt review approve-together --model <kind> <id> [<report> <submitted>] --model ... [--comment TEXT]`: a person
approves two or more waiting versions with one confirmation (they type `approve`).
- **All or none:** each version passes `review approve`'s checks, in one transaction. When one is refused, none is
  recorded: exit 1, with the version and the reason on stderr.
- **Records:** one approval per version, the same as approving it alone, and the same adoption afterwards.
- **`<report>` and `<submitted>`:** the QC report's file ID and the submission time the engineer was shown, given
  together. A version whose report or submission changed since is refused. Without them, the current ones are printed
  before the confirmation.

## A study's adopted case (#680)

The study uses the model versions, deck and run recorded as its tasks' results: its **adopted case**. M0A's rule:
an accepted case is kept until the engineer explicitly updates it, and every older deck and run stays reproducible.
- **First adoption (D1):** when a study has adopted nothing of a kind yet, a person's decision adopts it:
  - approving the version of the study's model (the one its spec names) completes that model's task;
  - accepting the initial state of the study's deck completes the deck task.

  The decision's result lists it under `adoptions` (`study`, `task`, `adopted`, and `reason` when it couldn't, such
  as a task still waiting). The approval or acceptance stands either way. `[study] auto_approve` decisions are
  unchanged: `study build --complete` completes the task.
- **Replacing an adopted version (D3)** is never automatic. A newer approved version reads Accepted in readiness
  with "not yet adopted" and the command to adopt it.

  `arsnt study adopt <study> <fluid|geo|res|well> <version_id> --json`:
  - **schema:** `arsnt.study_adoption` v1;
  - **fields:** `schema`, `study`, `kind`, `adopted` (`version_id`, `model`, `version`), `waiting_again` (the tasks
    built on the old one, to do again: the deck and run, and for geo also res and well, which are on its grid). Those
    that wait for nothing else are ready at once (#821): the deck, or res and well after geo;
  - **exit 1:** with the reason on stderr and nothing changed, for a version that isn't approved, one already
    adopted, or a task that can't take it (still waiting for another).
- **The baseline:** a task that was reopened, or waits again after an adoption, keeps its result. That is the case
  the study still uses until the new one is adopted.
- **Readiness** (`study readiness --json`) adds `adopted` to:
  - each component: `version_id`, `model`, `version`, `current` (false while it's the baseline of a reopened
    task), `task_status`;
  - the Reservoir case: `deck_id`, `run_id`, `current`.

  When the status is about another version or deck than the adopted one, its reason ends with what the study still
  uses. When the study has since adopted a model the accepted deck isn't built on, the Reservoir case's reason names
  it and `next_action` is to build the deck again (#821). The five statuses are unchanged.

## Looking a view up without building it

`results open --dry-run` starts nothing and builds nothing (#332). For a deck's initial state (`--deck ID --init`)
or a geo version's static view (`--geo ID`):

- **Made and current:** `ok` true, `built` true, and its `case`.
- **Not made yet, or out of date:** `ok` false, `built` false, exit 2. A static view is out of date when it doesn't
  include the res model now on its geo version.

Opening the view without `--dry-run` builds it, as before.

## Remaster and projects

A Remaster (#355) takes an existing deck through stages into `files/remaster/<name>/`, outside every Study. Studio
uses these commands once `commands` declares them (step 3):

- `arsnt projects --json` prints `{"projects": [{type, id, name, root, status}]}`. `type` is `study` or
  `remaster`. A Study and a Remaster may share a name, so Studio keeps them apart by `type` and `id`.
- `arsnt remaster list --json` prints `{"remasters": [{type, id, name, root, status, updated, source}]}`.
- `arsnt remaster status <name> --json`, and `run`'s answer, print the Remaster's `remaster.json` with `ok`:
  - `id` (`rm-…`) stays the same when the Remaster is run again; `created` and `updated` are UTC times.
  - `status` is `done` or `failed` (a stage failed).
  - `stages` lists `inspect`, `extract`, `package`, `rebuild`, `compare` and `report`, in that order. Each has
    `{name, status, depends_on, reason, evidence}`. `status` is `done`, `failed`, `skipped` or `unavailable`, and
    `reason` says why for every status but `done`. A stage whose dependency did not finish is `skipped`, naming it.
    `evidence` paths are relative to `root`.
  - `outputs` is `{raw, package, datasets, report}`. `package` is null when none was written. `report` is a
    Markdown file.
  - `datasets` (#387) lists what can be copied one at a time, and what can't: `{kind, path, copyable, depends_on,
    files, reason}`. `kind` is `grid`, `wells`, `controls` or `history` (copyable when the deck holds them; `grid`
    needs Flow), or `pvt`, `scal` or `completions` (never copyable: they have no inbox form that wouldn't invent
    measurements, so they are only in the whole package). `path` is the dataset's folder, `files` its files (a
    `PROVENANCE.json` among them), `depends_on` the datasets it needs beside it (`controls` and `history` need
    `wells`), and `reason` why one isn't copyable.
  - `comparison` (#393) is the engineering result, apart from the stages: `compare` being `done` means only that it
    ran. It is `{verdict, checks, reason?}`:
    - `verdict` is `match` (every check done and the same), `differs` (a check differs), `incomplete` (none differs,
      but one was skipped or unavailable), `not_run` (no `--rebuild`, or nothing could be compared: `reason` says
      why), or `not_recorded` (a Remaster run before 1.2.0's verdict: `status` says so rather than infer one).
    - `checks` lists `deck`, `static`, `init` and `dynamic`, each `{check, status, passed, reason?, detail}`. `status`
      is `done`, `skipped` or `unavailable`; `passed` is null unless `done`; `reason` says why for the others.
    - `init` compares the initial states at time zero only: `detail.records` gives each run's restart step and day
      (`original`, `rebuilt`, both step 0, day 0) and where they came from (`the runs`, or `time-zero runs of both
      decks` when a run's restart file began later, with `because`). A later common step is never compared instead.
    - `dynamic` gives `vectors_compared`, `times_compared` and `unreadable_vectors`. A level that compared nothing
      (no shared report time or vector, every shared vector unreadable, no static or initial-state array in common)
      is `unavailable` with why, never `done` (#397).
    - Samples NaN or infinite on either side are never compared, nor counted the same (#400). A finite difference
      over tolerance fails its check whatever else is invalid. Otherwise a check with invalid samples is
      `unavailable`, its reason naming them; `detail.invalid` gives `{name: how many}`. The records hold no NaN or
      Infinity: they are standard JSON.
  - `viewers` names what Studio can open: `folder` (`root`) and `report`.
- `arsnt remaster remove <name> --json` prints `{ok, removed, id}`.

`remaster` commands never open the workspace's database or a Study's files. Exit 2 with JSON on stdout is a run with
a failed stage (a valid result); exit 2 with nothing on stdout is a refusal, the reason on stderr.

## Supported pairs

| Studio | Core | Contract | Schema |
| --- | --- | --- | --- |
| 0.1.0.dev0 (before agugun/arsnt-studio#2) | 1.1.0 only | — (version strings) | 24 |
| 1.2.0 (planned, not yet tested) | 1.2.0 | 1 | 25 |

Recorded results for each pair (SPE1, SPE9, fresh and upgraded workspaces) are linked from #325 and #323.

## Changing the contract

- **Adding** a command, option, JSON field, table or column: no bump. Callers ignore what they don't know.
- **Renaming or removing** anything listed, or changing an exit code's meaning: bump `CONTRACT`, add the row above,
  and open the matching Studio issue. `tests/test_contract.py` fails when a column in `reads` or a command in
  `commands` goes missing.
- A new migration changes `schema`, not `contract`. Studio follows Core's schema through `workspace.state`.
