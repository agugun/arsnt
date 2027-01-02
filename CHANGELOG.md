# Changelog

## 1.3.0 (2027-01-02)

**Upgrade:** **schema 29** (from 25): a workspace's database is upgraded when ARSNT 1.3.0 first opens it, backed up
first (`res_rock_selector`, `res_lab_scal`, `fluid_generation_outcomes`, `fluid_generation_preparations`), and
ARSNT 1.2.x then refuses it. Nothing else to do.

- The end-to-end study test justifies each material warning before approving, as #815 requires, so the release workflow makes this release's upgrade workspace again; it refused v1.3.0 (#837)

- Guarded study adoption optionally checks the expected study ID, adopted version and task state together in the write transaction; conflicting replacements refuse without changing the study, and existing unguarded CLI calls remain compatible (#832)

- Approval readiness retains the submitted geological notebook's built/imported rule provenance and reports availability-only findings without a classification crash; known conflicting source routes are refused rather than misclassified. Existing approved classes, mandatory refusals and warning justification rules are unchanged (#830)

- The fluid QC report compares a lab point only when the model has one value at its pressure, where a second value at nearly the same pressure replaced the first, and says how many lab points weren't compared and why; no limit changes (#826)

- Run QC reads OPM Flow's own wording on convergence: `arsnt results qc-data` counts the time steps Flow cut, where it reported 0 for every real run, and gives the totals of time steps, Newton iterations and linear iterations, which were empty (#825)

- `arsnt runs stop` works on Python builds without `os.pidfd_open`, such as some standalone ones, where it crashed and left the simulation running (#823)

- After `arsnt study adopt`, the study's deck can be built again: it is ready as soon as every model it needs is done, where it stayed waiting and the build was refused. After a new geological version, Rock and Well are ready to rebuild first, and the command says so. `arsnt study readiness` names the adopted model an accepted deck isn't built on, instead of calling the deck current (#821)

- A run that stopped partway is no longer recorded as done when its server restarted, or when `arsnt runs store` settles a run another session started: it is done only if its Flow log says the simulation ended, and otherwise failed, with a note saying how far it got. A reused process number is no longer taken for the run, and runs that ended unseen no longer count towards the limit on parallel runs (#798)

- Extend exact Rock/SCAL source-emission scope audit to all 86 pinned definitions, including region and notebook scopes, without engineering eligibility (#776)
- A well that never opens no longer needs a completion: its well model passes validation, and OPM Flow runs the deck. A well that opens at any time still needs one, since Flow would keep it shut and say so only in its log. So does every well of an imported model, whose deck can open wells with keywords ARSNT keeps as text (#810)

- Audit exact stored Rock/SCAL source outcome instances against independently captured table groups without assigning eligibility or materiality (#774)
- Storing a run's results refuses a summary whose time axis is empty, repeats or goes backward, a vector with more or fewer values than time steps, and infinite values, names them and stores nothing; before, it kept the last value of a repeated time, stored infinity and dropped what was missing without saying so. Vectors that can't be read are named (#799)
- The classes the owner decided for the 185 rock, geological and well QC rules are recorded as a versioned, pinned rule set, `arsnt/validators/qc_rule_set.py`, and in the review register. It is inactive: no check, review or approval reads it, and no limit changes (#811)

- Inventory 21 legacy Well validator branches and 28 notebook finding families for engineering policy review without new thresholds or acceptance (#770)

- Audit exact emitted legacy Well and notebook source records against independent captures without assigning policy classifications or engineering eligibility (#787)
- `arsnt results qc-data` says whether the simulation reached its end (`execution_vs_qc.simulation_ended`, from the Flow log), with a scope gap when a run stopped partway, and fills the log's percent complete and simulation time, which were always empty (#801)

- Rehearse durable synthetic engineer enrollment and one-time challenge state in an isolated test-only SQLite fixture without production authority (#771)

- Inventory legacy geological validator branches and built/imported notebook source findings for engineering policy review, preserving ambiguous legacy keys, availability and execution diagnostics without new policy (#767)
- `arsnt review approve-together --model KIND ID --model KIND ID ...` approves several waiting model versions with one confirmation, all or none: each passes the checks `review approve` makes and gets the same record, and when one is refused, none is approved (#814)
- `arsnt runs stop <run_id>` stops a running simulation: Flow is asked to stop, then killed after `--grace` seconds, and only if the process is proven to be the run's. The run is recorded as failed, with a note saying who stopped it, when and how far it got; its files are kept (#800)
- Approving a geological, rock or well version needs a justification of each material warning QC recorded for it, at the terminal (asked for, or `--justify FINDING TEXT`), in the review workbench and in `approve-together`; it is recorded with the approval and shown in the study report. Material is what the owner classed so. `arsnt review readiness --json` lists the findings. `[study] auto_approve` is unchanged (#815)

- Audit exact built Geological notebook revision and zone source-emission scopes without assigning engineering eligibility (#788)

- Inventory eight existing well consistency diagnostics for engineering policy review, preserving observed scopes and missing results without assigning eligibility or materiality (#764)
- Every deck ARSNT writes asks Flow for the gas and water in place and the aquifer influx (`FGIP`, `FWIP`, `FAQT`), so a run's gas and water material balance are evaluated; before, only oil's was. Decks already written are unchanged (#802)

- Pin the 86 existing Rock/SCAL source definitions for engineering policy review, mapping observed outcomes and gaps without assigning materiality or eligibility (#759)
- A version whose QC recorded a failed mandatory check can't be approved: at the terminal, in the workbench, together with others, or by `[study] auto_approve`, which leaves it waiting. Correct and resubmit it, or reject it. A fluid version's material warnings now need a justification too, by the approved fluid policy's classes (#818)

- Add a test-only synthetic in-memory workspace-scoped engineer enrollment and exact canonical action challenge lifecycle, with no production authority or acceptance integration (#760)
- Two sessions starting simulation runs at the same moment can no longer exceed the limit on parallel runs: the place is counted and taken in one step, and given back if the session ends before Flow starts (#808)

- `arsnt deck init-mobile-water <deck_id> --json`: the cells above the stored OWC whose water saturation is above critical, with their pore volume, height and depth bins, per equilibration region, from the initialization view as it is; nothing is judged. Read-only (#766)

- `arsnt deck init-zones <deck_id> --json`: cells, pore volume, fluids in place and region numbers of a deck's initial state, by the geo version's stored zones and by layer, from the initialization view as it is; nothing is judged. Read-only (#757)

- Require a v2 owner launch profile with an independently pinned managed runtime tree and fixed interpreter path before protected admission, dispatch or recovery, without installing privileges or enabling engineering acceptance (#755)

- Admit exact owner-selected fluid input against its retained receipt, mint a protected generation, and require an independently pinned admission record for the launch profile without installing permissions or enabling engineering acceptance (#753)

- `arsnt deck qc-data` gives phase densities, bubble and dew point against depth, and per equilibration region a hydrostatic profile from the stored datum and contacts beside Flow's pressure, all from Flow's own densities; nothing is judged. A view made before says to make it again, which makes its acceptance stale (#751)

- Add an uninstalled owner-pinned launch profile with fixed workspace/resource scope, durable per-job authorization issuance, serialized draft dispatch/recovery and owner revocation without installing permissions or engineering acceptance (#749)

- `arsnt deck init-state <deck_id> --json`: a deck's initial state from its initialization view, as `results state` gives a run's: the cell keywords Flow wrote, or one as a layer, row or column slice, within a region if asked, with the view's hash and whether it still describes the deck. Read-only (#747)

- Add an uninstalled fixed measured one-shot Core subprocess transport for owner-authorized retained run and recovery, with distinct Core UID, bounded exact pipe responses and no permission or engineering acceptance activation (#745)

- `arsnt deck qc-data` gives Rs and Rv against depth, over the cells that have oil or free gas, in `depth_profiles` (`ratio_quantities`), and `saturation_distributions`: histograms of the initial SWAT, SGAS and SOIL per EQLNUM region, by cells and pore volume. Reported, not judged; an initialization view made before this says to make it again (#743)

- Bind the retained fluid supervisor candidate to an independently pinned exact owner run or reconciliation record, measured enrollment and private retention directory without installing a broker or enabling engineering acceptance (#741)

- Extend the manual disposable Ubuntu lab to qualify retained real NeqSim generation with fresh-interpreter exact recovery before and after simulated response loss, protected journal access and unresolved engine failure, without enabling engineering acceptance (#739)

- Add a private descriptor-bound supervisor retention candidate with one-shot durable job reservation, completed artifact readback before Core submission and explicit exact recovery without recomputation or acceptance (#737)

- Extend the owner-dispatched disposable native Ubuntu lab with a real held NeqSim JVM, artifact-only output, separate runtime, resource telemetry and successful draft/replay plus explicit engine refusal cases without enabling acceptance (#735)

- Add an internal bounded computation-only NeqSim black-oil adapter that emits the existing METRIC draft artifact without database access or engineering acceptance (#733)

- Extend the owner-dispatched disposable native Ubuntu lab to qualify the joined enrolled Core and resource-limited held-modeler fluid draft sequence under separate identities, including exact replay and refusal paths without production activation (#731)

- Join independently retained enrolled fluid preparation, verified resource-limited held-worker completion and exact draft submission in an uninstalled supervisor candidate; refuse incomplete computation or ambiguous cleanup without production activation (#729)

- Join exact finite resource readback and held-worker placement in one descriptor-bound supervisor candidate, and extend the manual disposable Ubuntu qualification to measure task, memory and CPU enforcement without production activation (#727)

- Centralize trusted held-child cgroup placement, sole-membership verification and pipe-barrier release in the uninstalled supervisor candidate; reuse in the manual native lab without activating permissions (#723)

- Add end-to-end SPE1 and SPE9 verification across immutable source/INCLUDE capture, locked approved-policy preflight, and OPM Flow (`flow 2026.04`) step-0 `.UNRST` state comparison (`max_rel_delta = 0.00e+00`), keeping `acceptance_enabled=False` and all draft blockers locked (#684)

- Add automated M0A bypass-audit regression tests and pinned Stage C fencing checklist verifying MCP profile isolation, legacy `approve`/`auto_approve` non-elevation, AST import isolation of Stage B/Step 2 modules, and immutable `acceptance_enabled=False` locks (#673)
- Document minimum Core operation boundaries and rehearse independent synthetic fluid compute, checked draft admission and actual writer failure behavior in disposable databases; no privileged invocation or approval changes (#685)
- Add internal Linux bounded byte artifact admission and content-addressed verified no-replace readback, without source, approval or production invocation changes (#691)

- Bind fixed internal fluid launcher prepare/submit operations to an independently selected, verified input and retained job context; reject worker-selected context without deployment or approval changes (#707)

- A study's adopted case: approving a study's first version of a model, or accepting its first deck's initial state, adopts it and completes the task, with no `study task … complete` to type; a newer approved version is adopted only by `arsnt study adopt <study> <kind> <version_id>`, and the deck and run built on the old one wait for it again; a reopened task keeps its result as the baseline the study still uses; `study readiness` shows the adopted version, deck and run (#680)

- Add Core-pinned approved fluid policy artifact (`fluid.direct_import_blackoil.approved` v1, 73 base rules, canonical SHA-256) and pure deterministic policy evaluator with regression and tampering fixtures after #650 P1–P4 owner approval, keeping `acceptance_enabled=False` and all draft blockers locked (#667)

- Geological, rock and well submissions get automatic QC capture, as fluid has (#624): pending on submit, then captured (the QC report and, where the build's notebook writes one, its `qc_summary.json`, bound by digest) or failed with the reason; `arsnt <geo|res|well> auto-qc-status` and `retry-auto-qc`; readiness shows pending as In progress and failed as Needs attention; no new check and no change to approval; readiness's retry next action now quotes the submission time, so it can be copied and run (#669)

- `arsnt study readiness <study> --json`: each component and the Reservoir case (the study's latest deck) as not started, in progress, ready for review, accepted or needs attention, with why and the next action, read from the states Core already keeps; no acceptance rule or approval step changes (#660)

- Add direct-import black-oil profile assessment and OPM Flow (`flow 2026.04`) renderer-vs-source initialization verification across METRIC/FIELD, optional WATER, RSVD/PBVD, multi-region NTPVT, and out-of-profile blockers while preserving locked acceptance (#658)

- Capture immutable, read-only parser-consumed root and nested INCLUDE source snapshots before direct fluid import, bind closure digests and external drift detection to fluid component dependencies, and fail closed on missing/cyclic/escaping/corrupt sources while preserving historical receipts and locked acceptance (#657)

- Add offline, standard-library-only prototype canonical UTF-8 JSON engineer decision request parser, deterministic serializer/digest, synthetic cross-version test vectors, and format documentation without production integration, provider selection, or acceptance behavior changes (#655)

- Bind a complete offline engineer review presentation to an exact retained canonical request and one-time challenge without provider proof or authorization (#782)
- Add internal exact-context draft generation artifact binding with deterministic digest and mismatch refusal; no protected persistence or approval integration (#693)

- Bind owner-pinned launcher manifest and exact verified canonical workspace enrollment to an independent job workspace identity, without deployment or approval changes (#711)
- Integrate internal verified fluid artifact consumption, exact latest snapshot checks and atomic durable generation outcomes with safe replay; append generation outcome migration without public invocation or approval changes (#695)

- Add uninstalled descriptor-bound cgroup v2 scope candidate with pinned identity, strict control reads, one-shot placement claim and explicit scoped termination without provisioning or permission changes (#719)

- Join cgroup v2 candidate and worker completion gate in regression tests and add an owner-dispatched disposable native Ubuntu qualification lab without production activation (#721)

- Add uninstalled owner-selected finite cgroup v2 task, memory, swap and CPU-rate ceilings with disabled burst and exact empty-scope readback; no resource sizing defaults, launcher activation or permission changes (#725)

- Add internal deadline-bound full-duplex worker pipe collection with bounded bytes, successful-exit requirement and direct-child cleanup; use in disposable prepared-generation rehearsal without deployment changes (#709)

- Require successful bounded worker exchange and independently claimed empty descendant scope for eligible output, with bounded cleanup/refusal mechanics and no installed containment activation (#717)
- Add fixed-operation bounded internal fluid draft ingress and disposable process/opt-in Ubuntu distinct-UID rehearsal without public invocation or authority activation (#697)

- Connect pinned enrolled workspace preflight to fixed internal Core prepare/submit using existing current-schema database and private store only, without installing or activating an authority (#715)
- Extend disposable Ubuntu distinct-UID fixture to live SQLite WAL/SHM, protected backup and restored exact replay, with a dedicated no-network CI lab; no production activation (#699)
- Retain Core-prepared fluid generation context before computation and seal one verified artifact binding with durable retry/reload; append internal migration without activation (#701)
- Rehearse bounded prepared-generation output intake and full prepare/compute/seal/persist/replay under disposable separate-UID Ubuntu CI, without deployment or approval changes (#703)

- Rehearse verified input admission, immutable launcher job, bounded modeler exchange and exact restore/replay of input plus output under the existing disposable distinct-UID fixture (#713)
- Add internal owner-controlled launcher layout and bundle identity preflight with disposable Ubuntu UID tests, without installation or permission changes (#705)
- Exercise atomic decision, warning and single-use request persistence in a synthetic test-only SQLite ledger, including commit rollback and retry, without a production schema or approval path (#665)
- Rehearse atomic request-to-legacy-approval links, warning evidence and consumption with actual Core fluid state triggers in a disposable test workspace; no production persistence or authorization route (#672)

- Rehearse atomic synthetic canonical challenge consumption, warning linkage and real legacy decision writes in a disposable Core test workspace, including exact microsecond submission identity, concurrent refusal and rollback; no production authorization (#786)

- Rehearse native libfido2 signature verification of the exact canonical confirmation transcript and atomic synthetic proof, challenge, warning and actual legacy decision linkage in a disposable fixture; no production authority (#796)
- Roll back owned SQLite transactions on body and COMMIT failure, preserve the original error, discard connections after failed cleanup, and regress linked approval persistence without fixture cleanup (#675)
- Add internal atomic validated black-oil fluid draft creation with serialized expected-latest revision guard and rollback on row, validator or COMMIT failure; no submission, approval or adoption route (#689)
- Document local Ubuntu engineer-authority candidate mechanisms and add disposable Linux same-UID negative-control and opt-in distinct-UID isolation probes; no provider activation or production authorization changes (#679)

- Exercise native libfido2 ES256 assertion verification against fixed synthetic positive and refusal vectors, including replay negative control, without provider selection or engineering acceptance (#784)
- Audit protected local Core invocation feasibility and rehearse bounded canonical decision-byte ingress in a test-only subprocess, without provider, privilege, API or decision changes (#682)

- `arsnt deck qc-data` gives `completions`: each well's connections, read from the deck by opm.io at the first report step where it has any, beside the initialized grid: the cell's activity, depth, EQLNUM, contacts and initial saturations. It flags an inactive cell (which OPM drops), a cell two COMPDAT records connect, a factor of zero or none, and a connection below the OWC or above the GOC. Reported, not judged (#642)

- `arsnt deck qc-data` gives `table_coverage`: each PVTNUM and SATNUM value's initial pressure, Rs, Rv and saturations beside the range of its stored PVT and saturation tables, with the cells and pore volume below and above it. Reported, not judged; saturations aren't evaluated while end-point scaling is on (#638)
- Bind scoped nested INCLUDE currentness and semantic tuning evidence replay to draft fluid review receipts while retaining historical evidence and locked engineering acceptance (#647)

- Capture actual laboratory tuning inputs, effective tolerance configuration and reported comparison evidence, preserving complete study-build JSON even for large observations, without changing the legacy build decision or production acceptance gates (#637)

- Capture final tuning comparator operands and explicit positive-target pairing coverage with semantic replay and historical v1 readback; legacy tuning decisions and approval gates unchanged (#644)

- Add five mandatory draft fluid header and declared-usage observations to stored policy v2, including explicit unresolved alternate-family and noncandidate states; preserve raw evidence, historical receipts and locked production approval (#633)

- Revalidate exact displayed fluid review receipt and legacy submission identities under a Core writer transaction for a future authorized decision; retain all draft blockers, existing read-only diagnostics and legacy approval behavior (#627)

- Remove the writable connection escape from locked single-fluid preflight, preserving writer-serialized query-only diagnostic checks and legacy decision behavior without enabling engineering acceptance (#793)
- Revalidate consolidated fluid selections and complete material-warning intents under one writer-serialized read-only transaction, preserving all draft blockers and legacy decisions (#663)
- Bind the pinned approved fluid policy to the complete exact current review population, source route and material-warning intents under one serialized diagnostic transaction, without enabling engineering acceptance (#670)

- Record automatic fluid QC capture lifecycle in append-only submission-keyed audit observations; declare read-only status and exact-submission retry while preserving frozen model headers, immutable receipts and existing approval gates (#624)

- `arsnt deck qc-data` says whether the initialization view still describes the deck as it is now (`init_view.current`, `init_view.not_current_reason`, `acceptance_gate.view_current`, and `init_view_not_current` in `scope_gaps`), by the check acceptance and runs already use. Found by the gate tests: a view left from before a deck change Flow refuses was shown as the deck's (#622)

- Wire `operational_controls` and `history_alignment` diagnostics into `results qc-data` v1 (`arsnt.sim_qc_dataset`) and declare both in `arsnt/contract.py` (#619)

- Tests: the M3 initialization QC gate on OPM Flow. SPE1 and SPE9 (OPM's, as `arsnt samples` gives it) go from approved models through their initialization view to `arsnt deck qc-data`, with fluid in place from the cells beside Flow's, depth profiles and region references; an invalid region is refused by Flow or failed by Core's check; an acceptance goes stale when the view is made from a changed deck (#622)

- Add read-only registered fluid source integrity observations and black-oil renderer text verification without claiming full import provenance, solver validation or acceptance (#635)

- Record bounded nested INCLUDE source observations around direct fluid import and support read-only comparison with the current registered root; no parser-equivalence, receipt-currentness or engineering acceptance claim (#643)

- Bind exact fluid component specification and registered source dependency observations to current review receipts, retaining historical bundles and locked acceptance (#640)

- Automatically register six-scope draft fluid QC evidence on successful model submission, with exact submission identity, read-only current receipt discovery and capture diagnostics; no change to legacy approval gates (#613)

- Document the source-derived draft fluid production acceptance rule inventory, explicit engineering decisions and coverage gaps; add reproducible review inventory and drift checks without activating acceptance (#629)

- Specify conditional fluid production policy release criteria, bounded source profiles, owner decision matrix and evidence closure without enabling engineering acceptance (#650)

- Add evidence-defined non-highest sparse PVTO interval applicability in draft curve policy v2, with exact region/branch proof and historical v1 receipt compatibility; raw source predicates and acceptance gates unchanged (#631)

- Add pure-stdlib M4 operational controls comparison (`evaluate_operational_controls`) and observed-vs-simulated history alignment (`evaluate_history_alignment`) diagnostics module (`arsnt/validators/sim_m4_diagnostics.py`) (#612)

- Initialization QC: each region number names a table the deck has. For each SATNUM, PVTNUM, EQLNUM and ROCKNUM value the initialized cells hold, the initialization view lists the cells and pore volume and whether the deck's stored fluid and res versions hold each kind of table for it: a value with cells but a missing table fails, a table no cell uses is reported. `arsnt deck qc-data` gives it as `region_references`, with a check per array in `deck_checks` (#618)

- Add independent read-only oil/water/gas material balance reconciliation (`material_balance`) and per-step numerical convergence series (`numerical_diagnostics.step_series`, `cnv_max`, `mb_max`) to `results qc-data` v1 (`arsnt.sim_qc_dataset`) (#610)

- Initialization QC: pressure and saturations against depth. The initialization view bins each equilibration region's cells by depth, one bin the region's median cell thickness, and gives each bin's minimum, maximum and pore-volume-weighted mean pressure, water, gas and oil saturation, beside the region's datum and contacts. `arsnt deck qc-data` gives it as `depth_profiles`; no hydrostatic profile is computed, and `scope_gaps` says so (#609)

- Initialization QC: fluid in place from the initialized cells. The initialization view asks OPM Flow for its per-cell formation volume factors and pore volume at pressure (RPTRST BO, BG, BW, RPORV) and its split in-place vectors, sums oil, vaporized oil, free and dissolved gas and water over the field and each FIPNUM region, and sets each sum beside Flow's with the difference, never judged. `arsnt deck qc-data` gives it as `independent_fip`; Flow's PVT evaluation is not checked, and `scope_gaps` says so. A view made again has a new hash, so an earlier acceptance of it is stale (#608)

- Extend Core-side M5 contract release-gate tests (`tests/test_m5_core_contract_gates.py`) to lock in `fluid review-register`, `fluid review-receipt`, and `fluid review-preflight` declarations (#606)

- Declare read-only fluid acceptance preflight via bounded versioned stdin JSON and exact draft warning/receipt bindings; no acknowledgment, eligibility or approval change (#604)

- Declare Core-owned exact draft fluid review receipt registration and historical read commands; no engineering acceptance, report link or schema change (#602)

- Add internal read-only fluid acceptance preflight with registered evidence, current source and legacy guard checks, exact draft warning intents and explicit non-eligibility; no approval or schema change (#600)

- Register exact draft fluid review bundle receipts transactionally in the existing file registry, with strict identity, historical reload and orphan-retry guards; no schema or acceptance change (#597)

- Add Core-side M5 source provenance and SPE1/SPE9 sample-fixture contract gates (`tests/test_m5_core_provenance_gates.py`) (#595)

- Add Core-side M5 packaging, license/dependency hygiene, and live `arsnt contract --json` subprocess read-only gates (`tests/test_m5_core_packaging_gates.py`) (#592)

- Validate draft fluid material-warning acknowledgment intents against exact complete review findings, with nonblank justifications, stale and duplicate refusal, and no persisted acknowledgment or eligibility change (#589)

- Add internal immutable six-scope fluid review evidence bundle publication and verified historical reload, binding exact draft inventory, rule/profile/run snapshots and canonical evidence; no acceptance, CLI or schema change (#585)

- `arsnt results state`: the run's ACTNUM is read once per answer, not twice. The grid dimensions come from the EGRID's GRIDHEAD instead of opm.io's `EGrid`, which read ACTNUM again, and the mask is built without a 64-bit copy. An EGRID without a GRIDHEAD, or whose GRIDHEAD gives no dimensions, is refused. Answers are unchanged (#594)

- Extend Core-side M5 release-gate test suite (`tests/test_m5_core_contract_gates.py`) with `fluid review-data`/`fluid review-evidence` transport contract assertions and a schema-26 to schema-27 read-only/upgrade gate (#586)

- `arsnt results state`: a slice reads only its own cells from the UNRST, not the step's whole keyword array. The record headers are walked to the array, which must be the one opm.io's index lists (refused otherwise, with no fallback), and only the data records holding the slice's cells are read; no full-grid value array is built. The answer is unchanged, value for value. `tools/bench_results_state.py` times each slice both ways, with peak memory and bytes read; 10M cells is opt-in through `--sizes` (#584)

- Add Core-side M5 release-gate test suite (`tests/test_m5_core_contract_gates.py`) locking in contract revision 1, schema 27, all five v1 QC dataset commands and additive diagnostic keys, `results state`, `review readiness`, Remaster/ResInsight handoff declarations, and read-only `database_state` checks (#582)

- Results: `results state`'s listing gives the deck's geo model's QC findings with status warn or fail that name cells or layers (`geo.qc`), as its QC run wrote them, where the run's grid has the geo model's dimensions; null with the reason otherwise. Passed through: nothing re-evaluated, no QC run (#578)

- Results: `results state` lists the run's regions, the integer `NUM` keywords of its INIT file (FIPNUM, SATNUM, EQLNUM, ...) with each value's cell count, or why not, and gives a slice within one region with `--region NAME=N`: the cells outside it null and counted apart as `outside_region`, the stats over the region only, the well connections unchanged. One keyword and one value; refused with the reason otherwise (#573)

- Add an internal scoped PVT curve policy preview of 13 existing PVTO/PVDO/PVDG rules, with independently checked region/branch instance coverage, exact warning identity and captured source evidence; proposed severities only, no new tolerances or approval gate (#559)

- Extend `well qc-data` `well_checks` (`evaluate_well_checks`) with positive completion diameter (`completion_diameter_positive`) and `(event_date, mode)` schedule uniqueness (`event_date_uniqueness`) checks under the existing v1 schema (#556)

- Audit exact deterministic Well dataset outcome instances without assigning engineering eligibility (#778)

- Results: a restart state slice (`arsnt results state <run_id> --json --step N --kw NAME --layer|--row|--column`) also gives `connections`, the report step's well connections that lie in the slice, read from the restart file's ZWEL, IWEL and ICON at opm-common's positions: each well, I, J, K, ICON's `status` as written and opm-common's `status_label` (open above 0, shut otherwise). `[]` with no wells; null with `connections_reason` where the arrays are missing or don't match INTEHEAD; local grids' connections not read, with `connections_note`. Only that step's well arrays are read (#558)

- Add an internal scoped fluid policy preview mapping 6 existing table-presence and 26 numeric-validity rules to exact captured source/evidence identities, with explicit empty-table applicability and no new engineering gate or full-fluid eligibility claim (#554)

- Add internal version-1 immutable QC policy snapshot publication and verification of exact catalog, profile and finalized rule observations, with atomic no-replacement storage, explicit expected digest and identity, and no change to engineering approvals or Studio readiness (#548)

- Add an internal scoped fluid region/depth policy preview mapping seven PVTNUM and three RSVD/PBVD rules, exact EQLNUM warning instances and existing global PVTO reference evidence; no new tolerances, initialization inference or approval gate (#561)

- Extend `results qc-data` `summary_checks` (`evaluate_summary_checks`) to also validate per-well cumulative monotonicity (`WOPT:*`/`WGPT:*`/`WWPT:*`/`WWIT:*`/`WGIT:*`), non-negative well rates/cumulatives (`WOPR:*`/`WGPR:*`/`WWPR:*`/`WWIR:*`/`WGIR:*`), and `[0, 1]` well water-cut bounds (`WWCT:*`) under the existing v1 schema (#549)

- Results: `arsnt results state <run_id> --json` also gives `geo`, the run's grid against its deck's geo version: their dimensions, then ACTNUM cell by cell, counted as active in both, in the geo version only, in the run only, or inactive in both, with the cells active on one side only listed by I, J, K (up to 1,000 of each kind). Geometry is not compared. Only the two ACTNUM arrays are read, and nothing is written (#550)

- Add an internal scoped PVTG policy preview for stored pressure-group population, saturated-row count and maximum-Rv placement with exact branch evidence; proposed structural checks only, no change to legacy approval or full PVTG eligibility (#564)

- Results: `arsnt results state <run_id> --json` lists a run's restart report steps and the cell keywords at each, and with `--step`, `--kw` and `--layer`, `--row` or `--column` gives one keyword at one step as a slice of global cells (inactive cells null), with its min, max and count and its Eclipse-convention unit. It reads only the asked step's array; files are named by path, size and modification time; a grid that doesn't match the restart file is refused. Declared in the Studio contract; `tools/bench_results_state.py` measures it (#546)

- Geo review: an imported grid's large-grid reads. Each registered cell array and grid file is parsed at most once, by a vectorised parser that gives the old parser's values, into a derived binary copy named by the file's sha256 (`<file_store>/cache/geo-arrays/`, memory-mapped, never authoritative, rebuilt when missing or bad). The cell geometry is computed once per version, and only when a view uses it, not to list the views. The review cache keeps only the versions in use. `tools/bench_geo_review.py` measures it. The review API's answers are unchanged (#544)

- Add deterministic deck/initialization consistency checks (`evaluate_deck_checks`: component approval completeness, unit-system uniformity across `fluid`/`geo`/`well`/`res`, non-negative field/regional FIP and pressure values, and acceptance-hash freshness) as additive `deck_checks` on `arsnt deck qc-data <deck_id> --json` (`arsnt.init_qc_dataset` v1), flagging `deck_consistency_check_failures` in `scope_gaps` when any check fails (#542)

- Add an internal scoped policy preview of five existing PVTW/DENSITY plausibility screening warnings per exact typed row/property, preserving METRIC/FIELD bounds and distinct material warning identities; proposed severity only, no new approval gate (#566)

- Geo review: an imported grid's layer map can be drawn in map coordinates (`layer_map` `axes: "map"`, offered in `meta.layer_map_axes`): each cell's top face, coloured by its own value, in one flat `mesh3d` seen from above, with the cell filter's left-out cells in grey, the faults along their cells' top edges, clicks giving the cell under the point, and `axes`, `length_unit` and `faults` in the served stats (#540)

- Add deterministic simulation summary consistency checks (`evaluate_summary_checks`: cumulative monotonicity for `FOPT`/`FGPT`/`FWPT`/`FWIT`/`FGIT`, non-negative field rates/cumulatives, non-negative `FPR`/`WBHP:*` pressures, and `[0, 1]` `FWCT` bounds) as additive `summary_checks` on `arsnt results qc-data <run_id> --json` (`arsnt.sim_qc_dataset` v1), flagging `summary_consistency_check_failures` in `scope_gaps` when any check fails (#538)

- Geo review: an imported corner-point grid's section is drawn by depth from its cell geometry (distance along the row or column, each layer's top as a line; a deck-only grid stays by layer index), and its FAULTS are drawn on layer maps and on the sections they cross, with the fault name and MULTFLT in the hover; the served stats give the section's basis and the faults drawn (#535)

- Add deterministic well trajectory, completion, and control consistency checks (`evaluate_well_checks`: trajectory MD monotonicity and TVD ≤ MD, completion MD/IJK bounds against trajectory and linked geo grid, and well-type/control consistency) as additive `well_checks` on `arsnt well qc-data <version_id> --json` (`arsnt.well_qc_dataset` v1), flagging `well_consistency_check_failures` in `scope_gaps` when any check fails (#534)

- Add an internal scoped laboratory fit diagnostic preview of five captured experiment series, preserving verified registry selection, exact source/payload dependency identities, pairing coverage and descriptive statistics without inferring a fit pass or changing approval gates (#568)

- Add deterministic regional-vs-field Fluids-in-Place closure check (`reconcile_regional_fip`: `ROIP`/`RGIP`/`RWIP` region sums vs `FOIP`/`FGIP`/`FWIP` with `abs_delta`, `rel_delta`, `relative_tolerance`, and `all_closed`) as additive `fip_reconciliation` on `arsnt deck qc-data <deck_id> --json` (`arsnt.init_qc_dataset` v1), flagging `regional_fip_closure_mismatch` in `scope_gaps` when unclosed (#531)

- Geo QC findings: each check's observed value, the limits it applies and where they are set (`observed`, `limits`, `evidence`), from what the check already compares, with statuses and wording unchanged (#529)

- Audit exact imported geological notebook source-emission scopes without assigning engineering eligibility (#779)

- Parse OPM Flow numerical convergence and timestep-cut diagnostics (`total_time_steps`, `nonlinear_iterations`, `linear_iterations`, `failed_time_steps`, `timestep_cuts`, `solver_time_s`, bounded `convergence_warnings`) from `run.log` into additive `numerical_diagnostics` on `arsnt results qc-data <run_id> --json` (`arsnt.sim_qc_dataset` v1), reporting `available`/`partial`/`not_available` and clearing `numerical_convergence_not_evaluated` from `scope_gaps` only when numerical summary lines are present (#528)

- Geo review: a `property_stats` table with the statistics of every property at once, for the whole version or split by a region keyword's IDs, by cell or pore-volume weight, and with the cell filter (#526)

- Geo review: a `revision_compare` table comparing two versions of a model property by property, cell for cell (changed cells by the version diff's own rule, the change's range, cells active in one version only), and the diff map now measures and draws only the cells active in both versions, counts its changed cells and shows the rest in grey (#524)

- Add read-only versioned initialization and fluid-in-place QA/QC dataset transport (`arsnt deck qc-data <deck_id> --json`, schema `arsnt.init_qc_dataset` v1, declared in `arsnt contract --json`): returns deck metadata, exact linked component revisions (`fluid`, `geo`, `well`, `res` with approval & unit-system consistency), stored `init_view.json` fluids-in-place/regions/checks/hash, hash-bound `init_review` & `acceptance_gate` (`accepted_current`, `stale_acceptance`, `rejected`, `pending`), deterministic fingerprint, counts, and explicit `scope_gaps` without modifying the database or running Flow (#522)

- Add an internal immutable fluid review inventory for six expected draft QC scopes, preserving missing/incomplete records, exact per-rule findings and evidence references, with revision and evidence association checks; engineering acceptance remains not evaluated (#570)

- Add an internal single-capture workspace fluid review producer projecting all six draft QA/QC scopes from the same stored and laboratory evidence, retaining exact evidence documents without changing acceptance or approval gates (#572)

- Geo review cell filter on layer maps, sections and profiles: the cells the filter leaves out are drawn in a grey state of their own (a `filtered_out` trace, or a dotted band on a profile), never as inactive or as a value, with the colour range and region legend unchanged; the title and `stats.filter` count the picture's own active cells; a click on a left-out cell is still that cell, and `describe` says `passes_filter: false`. The diff map takes no filter, and the active-cell map draws every cell (#520)

- Declare additive read-only fluid review summary and digest-bound selected-scope evidence commands for native Studio, with exact revision/review identity and no change to acceptance or approval gates (#580)

- Add read-only versioned simulation run QA/QC dataset transport (`arsnt results qc-data <run_id> --json`, schema `arsnt.sim_qc_dataset` v1, declared in `arsnt contract --json`): returns run identity/status, linked deck & model-version provenance, deterministic stored-source fingerprint, indexed summary vectors & time series, read-only Flow log diagnostics (`runner.progress`), lazy output-file inventory (without loading 3D arrays), counts, explicit `scope_gaps`, and `execution_vs_qc` separation without modifying the database (#518)

- Add an internal version-1 JSON envelope for consolidated fluid review inventories and exact per-scope evidence documents, with deterministic order and inventory/evidence association checks; no public CLI or approval change (#576)

- Geo review tables: `grid_summary` (GT01) shows a version's dimensions, active cells, units, coordinates, MAPAXES, GRIDUNIT and each keyword's source, with the CRS and depth datum "not recorded"; `cells` (GT02) pages through the cells in global-index order with their 1-based ijk, global and active index, depth, bulk and pore volume and property values (200 rows a page, at most 1,000, or the page holding a cell), and takes the cell filter. Both are served by `/api/view` with no figure and the rows in `stats` (#516)

- Add read-only versioned well QA/QC dataset transport (`arsnt well qc-data <version_id> --json`, schema `arsnt.well_qc_dataset` v1, declared in `arsnt contract --json`): returns revision metadata and linked geological revision, deterministic stored-source fingerprint, stored well tables (`well_groups`, `wells`, `well_trajectory`, `well_completions`, `well_events`, `well_econ_limits`), per-well summaries distinguishing IJK-only models from trajectory models, recorded `qc_summary.json` findings (or explicit `not_available` state), counts, and `scope_gaps` without modifying the database or bypassing approval gates (#512)

- Geo review cell filter: the distributions, porosity-permeability crossplot, volumes and grid quality views take one optional filter by layers, zone and region IDs (FACIES among them), checked against the version and echoed in the spec, with each view's counts over the cells it keeps and the number of active cells that pass; volumes against a base version filter both versions; `meta` lists what a filter can choose (#514)

- Retire remaining Troll West assets and user-facing references across Core and Studio: removed the three unreferenced legacy Troll West screenshots (`docs/assets/qc-report.png`, `docs/assets/review-workbench.png`, `docs/assets/resinsight.png`), cleaned up `arsnt/skills/study/SKILL.md` and `docs/data-and-licensing.md`, normalized offline rejection of retired aliases (`troll-west`, `troll_west`, `trollwest`) in `arsnt/samples/studies.py` and `arsnt/cli.py`, retained all nine current 1.2.0 video previews, and verified Studio has no tracked Troll West references (#410)

- Geo vertical property profiles in the review: a `profile` view of any property keyword down any cell column, or at a well, on imported and built grids, depth increasing downward in the version's unit; inactive and missing cells shown as bands, never as values, pinched cells and layer and zone tops as lines, a well's logs and upscaled values alongside, and a per-layer table with the change across each layer boundary; the QC notebook's section and well figures label depth with the version's unit instead of always metres (#509)

- Ubuntu installer (`tools/get.sh`) now reuses an already enabled official OPM PPA source for the current Ubuntu suite (covering deb822 `.sources` and legacy `.list` entries while ignoring disabled entries, wrong suites, non-OPM sources and standalone `flow` binaries) instead of re-running `add-apt-repository`, and reports non-transient `add-apt-repository` failures immediately with the exit code, command output and `NO_PPA=1` guidance rather than misreporting them as Launchpad outages (#437)

- Geo grid quality in the review: a `grid_quality` view with the distribution of each cell geometry quantity (bulk volume, DX, DY, DZ, centre depth and two aspect ratios) over the active cells, with statistics and geometry flags (non-positive volume, inverted and collapsed active cells, inactive pinched cells counted apart, and cells below the version's PINCH or MINPV as information), each listing its cells; layer maps of thickness, depth, bulk volume and the active cells (#506)

- Geo volumes by layer, zone and region, and region maps: the review gains a `volumes` view with bulk, net rock and pore volume (bulk × NTG × PORO, PORO as net porosity) of the active cells by layer, zone or a region keyword, with explicit units, the cells left out counted, and a comparison with another version matched by group; region keywords are drawn with one colour per region ID; an imported grid's region arrays are read into the review; the review and both geo QC notebooks share one volume computation, so their totals agree (#504)

- A click on a point of the geo porosity–permeability crossplot now locates its cell, with the cell's values as for a map click; Core checks the point against the cell's porosity and permeability on the revision shown and refuses a point that doesn't match rather than pin another cell (#502)

- Geo distributions and statistics use active cells with stated weights: the review `distributions` view takes a property and a weight (by cell, or by the cell pore volume of the QC volume check where the model has its geometry) and draws Core's own bins; `poroperm` is offered on every model with PORO and PERMX, deck-only and imported grids included, states which cells it draws and can colour them by a region keyword; `/api/view` and the agent's view summary give count, inactive, missing, values off a log axis, min, max, weighted mean and std, and P10/P50/P90 (numpy's linear default by cell, its inverted_cdf when weighted), with the cells outside existing QC check limits. Inactive cells were previously counted in both views. QC checks, limits and the QC report's figures are unchanged (#500)

- Geo QC findings record what they are about: a warning or failure from a check that determines it now lists the cells (1-based I, J, K, up to 1,000 with the exact count), layers, wells or zones under `affects` in the QC summary, passed on unchanged by the review API, so Studio can locate a finding in the spatial viewer; checks, limits, statuses and wording are unchanged, and older reports read as identity not recorded (#497)

- Store lab SCAL observations with a res version: the SCAL workbook (`arsnt res template`) gains optional `LabSeries` and `LabPoints` sheets (one series per sample, system, branch and raw/corrected basis, with SATNUM given explicitly), read by `res build --scal` and the study data load and written to the new `rock_lab_series` and `rock_lab_points` tables in the version's unit system, the workbook's recorded, each row anchored to its sheet and row. Checks are structural only (no engineering threshold); lab data never becomes or changes the SWOF/SGOF tables. Workbooks without lab sheets, existing versions, the rock dataset and approval are unchanged. (#495)

- Store ROCKNUM on the imported res version when the source deck selects ROCK records by ROCKNUM (ROCKOPTS item 3), from OPM's final array, instead of keeping it as a pass-through REGIONS keyword, so the rock QA/QC dataset and the res validator see it; the existing region rules apply and imports record, not refuse, their findings. Other decks (ROCKCOMP/ROCKTAB, `ROCKOPTS … SATNUM`, a ROCKNUM that selects nothing) keep ROCKNUM as pass-through; already imported versions and built decks are unchanged. (#493)

- Report each SATNUM's table origin in the rock QA/QC dataset (`res qc-data`): Corey (each parameter given or defaulted, with the default used), measured tables (name, source and the stored rows whose Pc wasn't given and is stored as 0), imported, not recorded or invalid. Read with the res build's own rock-type reading, now shared in `res.corey`. Evidence only: outcomes, counts and the fingerprint are unchanged. (#489)

- Add ROCK record selection QA/QC evidence to the rock dataset (`res qc-data`): where the stored selector came from (res spec, imported deck ROCKOPTS or the PVTNUM default), ROCKNUM coverage against the ROCK records (missing records, numbering) mirroring the deck build's checks, PVTNUM coverage as not determined, and a deck's own ROCKOPTS/ROCKCOMP behaviour stated as not visible to a res version. Evidence only: outcomes, counts, fingerprint and approval are unchanged. (#490)

- Report the res version's stored ROCK record selector (PVTNUM or ROCKNUM, #485) in the rock QA/QC dataset: in `revision`, the pore-volume record selection (with what built decks do for it and how to label the records) and the ROCKNUM evidence, and in the stored-source fingerprint, whose format becomes `arsnt.rock_qc_source.v2`; the scope gap narrows to decks whose own ROCKOPTS overrides the stored selector. No rule or outcome change. (#487)

- Let a res model select its ROCK records by ROCKNUM: each res version now stores `rock_selector` (PVTNUM, the default and every earlier version's, or ROCKNUM, set with the res spec's `rock_regions: "rocknum"`), and a ROCKNUM model's deck writes ROCKNUM, ROCKOPTS before ROCK and TABDIMS item 13. An imported deck that selects by ROCKNUM now rebuilds: the importer stores the selector, and the deck keeps its ROCKOPTS before ROCK and its TABDIMS item 13 (before, OPM refused the rebuilt deck). PVTNUM models' decks are unchanged; the deck build's ROCK count check follows the selector. (#485)

- Add OPM Flow's ROCK pore-volume formula (1 + x + x²/2 with x = cr·(p − p_ref), applied only when cr > 0; not exponential) to the rock QA/QC dataset, with each ROCK record's stored coefficients, units and row reference, and OPM's ROCK record-selection rule recorded as not determinable from a res version; no sampled curve, rule or approval change. (#481)

- Refuse a deck build whose res model has a different number of ROCK records than its fluid has PVT regions, naming both counts: built decks write no ROCKOPTS, so Flow reads one ROCK record per PVTNUM region and the OPM parser refused such decks only after they were written; the res spec and res-modeler skill now say rock regions are PVTNUM regions. No cell's ROCK record changes. (#482)

- Add OPM Flow's relative permeability and capillary pressure endpoints (KRW, KRWR, KRG, KRGR, KRO, KRORW, KRORG, PCW, PCG) to the rock QA/QC dataset's simulator endpoints, with OPM's table interpolation, phase activity inferred from the stored tables and explicit not-applicable and not-evaluated states; no rule, threshold or approval change. (#479)

- Add OPM Flow's unscaled saturation-table endpoints (SWL, SWCR, SWU, SGL, SGCR, SGU, SOWCR, SOGCR) per SATNUM to the rock QA/QC dataset as derived evidence, reproduced from opm-common with TOLCRIT's simulator default and explicit not-applicable and not-evaluated states; no rule, threshold or approval change. (#477)

- Declare `arsnt res qc-data <version_id> --json`, the read-only rock (SCAL) QA/QC dataset command for Studio, with registry-verified region arrays and no writes, migration or approval changes; the dataset's scope gap now names only the missing QC-run binding. (#475)

- Report the res QC notebook's two SGOF checks as n/a, not as NaN warnings, for a SATNUM that has SWOF but no SGOF while another SATNUM has SGOF; SATNUMs with SGOF and models without SGOF are unchanged. (#473)

- Extend the rock QA/QC dataset with SATNUM/ROCKNUM array and SATNUM table-coverage outcomes read from registry-verified array files, and the QC notebook's per-SATNUM end points and SCAL/ROCK diagnostics with their recorded constants; ROCKNUM and ROCK are shown side by side without a rule, and no validator, notebook or approval behavior changes. (#471)

- Add a versioned read-only rock (SCAL) QA/QC source dataset: stored SWOF/SGOF/SWFN/SGFN/SOF3 and ROCK rows with typed row references and stored units, SATNUM/ROCKNUM registrations, finite-value checks and the existing saturation-function rules as explicit outcomes, without changing the validator or approval gates. (#469)

- Declare the read-only fluid QA/QC dataset CLI for Studio, with conservative registered lab artifact verification and no approval changes. (#467)

- Consolidate the mapped fluid QA/QC source projections, exact stored rows and separate captured experiment evidence in a versioned read-only dataset. (#465)

- Project captured laboratory PVT and EOS experiment pairs into descriptive residuals, fit statistics and coverage evidence, preserving the existing tuning and review gates. (#463)

- Map existing PVTW and surface DENSITY plausibility warnings to read-only region and property evidence, preserving stored-unit bounds and legacy warning behavior. (#461)

- Map existing RSVD/PBVD depth-profile exclusivity and global PVTO range comparisons to read-only revision-scoped evidence, preserving legacy severity and tolerances. (#459)

- Add immutable versioned QA/QC policy and eligibility primitives for exact rule, profile, run, evidence and warning acknowledgment identities; no production approval or threshold changes. (#451)

- Provide a source-pinned, owner-review-only classification and applicability register for 199 Rock/SCAL, Geological and Well source definitions without new criteria, rules, or acceptance activation (#792)

- Map finite numeric validity and existing physical sign constraints across all stored fluid PVT numeric columns with revision-scoped cell evidence, without changing existing approval gates. (#455)

- Expose read-only model review readiness and share existing decision guards; distinguish legacy review checks from not-yet-evaluated versioned engineering eligibility. (#449)

- Map existing PVT curve, saturation-branch and region checks to explicit ordered row evidence while sharing legacy comparators and preserving existing validator findings. (#457)

- Study reports trace imported PVT table row counts to the fluid model revision and distinguish them from notebook QC metrics. (#447)

- Move the confidentiality reminder beside optional AI in the README and remove duplicate storage guidance. (#435)

- Share phase-aware fluid PVT table-presence calculations with explicit rule outcomes and row-count evidence while preserving the legacy validator findings and gates. (#453)

- Propose a trusted engineer authorization contract for exact component decisions, including same-account trust limits and atomic proof binding, without changing runtime gates or deployment (#651)

## 1.2.1 (2026-12-19)

**Upgrade** — Existing workspaces keep their settings on routine updates. For new workspaces, choose a client
or select **2** for command-line-only use. Unattended installs must specify a choice. Use `CLIENT=none` on
Ubuntu, `-Client none` on Windows or `arsnt workspace create <folder> --client none` for command-line-only setup.

- Isolate the Studio package fallback test from system-installed launchers. (#433)

- Require an explicit workspace choice during installation and replace Copilot with command-line-only setup. (#430)

- Link NeqSim to its official website throughout the Core README. (#418)

- Distinguish release evidence from historical runs in the five 1.2.0 guides. (#412)
- Show the ARSNT pronunciation, a shared workflow message, repository tags and a schematic reservoir grid with wells in the social preview. (#428)
- Update the wiki workflow guidance and preserve directory trees split across formatted text runs. (#414)
- Replace the Core README Study flowchart with a vertical image for mobile readers. (#422)

- Explain how ARSNT integrates engineering tools and optional AI agents in the README. (#411)
- Show Core’s open-source tools and sample studies in a vertical README diagram for mobile readers. (#424)

- Add a thumbnail gallery and browser player for all nine ARSNT 1.2.0 previews, including the SPE1 Remaster handoff. (#328)
- Clarify data handling and AI test coverage and illustrate how Core connects to optional clients. (#426)
- Guide readers to setup, Studio, Remaster and engineering checks from the generated wiki home page. (#413)
- Show the SPE1 fluid model in Studio’s Reviews and QC & Visualization screens in the Core README. (#420)

## 1.2.0 (2026-12-17)

**Upgrade:** `arsnt hello` and `arsnt review approve-hello` are now unknown commands (argparse's usage message,
exit code 2); 1.1.0 promised their message until 2.0.0 (#301), and this takes it back. `arsnt workspace create`
no longer takes `--skip-hello`, nor `tools/create_workspace.sh` `SKIP_HELLO=1`: a launcher older than 1.1.0 that
passes it fails, so update the launcher with ARSNT. A workspace last set up before 1.1.0 keeps its `hello` skill
(`.claude/skills/hello`, `.agents/skills/hello`) and the `arsnt review approve-hello` deny rule until you delete them.

- **Upgrade fixture retains its test workspace:** `tools/upgrade_fixture.sh` passes `-o tmp_path_retention_policy=all` to pytest so the passing `test_study_full_cycle` workspace is kept for archiving after #354 changed the default retention policy to `"failed"` (#406).
- **ARSNT Studio, optionally.** Studio is an optional companion, like OPM Flow, with its own releases and signed apt repository (agugun/arsnt-studio); ARSNT's release doesn't wait for it. `get.sh` installs it with `WITH_STUDIO=1`, or asks at the terminal (Enter: no): it adds Studio's apt source after ARSNT is installed, and if Studio fails to install, ARSNT stays installed and get.sh warns. `arsnt doctor` reports Studio with its version, or as not installed with how to install it; never as a failure. On Windows, `install-arsnt.ps1 -Studio` installs it in WSL; without `-Studio` nothing is asked (#402).
- **An invalid sample never makes a comparison match.** A NaN in a round-trip comparison's samples made the largest difference NaN, which no tolerance catches, so a rebuilt deck that differed could read `match`. Now only samples finite on both sides are compared: a finite difference over tolerance fails, whatever else is invalid, and a check whose only trouble is NaN or infinite samples is `unavailable`, naming them, so the verdict is `incomplete`. Arrays of different shapes are recorded without `Infinity`, so the Remaster's records are standard JSON (#400).
- **A comparison that compared nothing is no match.** A round-trip level with nothing to compare (runs sharing no report time or no summary vector, every shared vector unreadable, or no static or initial-state array in common) passed, so a Remaster could say `match` with zero samples. Such a level is now `unavailable` with why, and the verdict `incomplete`, in the JSON, the report, `deck compare` and Studio; unreadable vectors are listed. The test of a stale initial-state acceptance now accepts the first step's day each Flow records (2024.10's 8 s as well as 1e-4 day), with the gate unchanged (#398) (#397).
- **The initialisation view is the state at time zero, on every OPM Flow.** Its deck asked for restarts only in SCHEDULE, so OPM Flow 2024.10 began its restart file after the first 1e-4 day step, and the view showed that state as the initial one. The view's deck now asks in SOLUTION too, and the view reads report step 0 at day 0 or is refused; it never reads a later step. Upgrading: an initial state accepted from a view without step 0 (one made on such a Flow) is no longer the deck's, and the deck waits for a person's review again, saying why; every other acceptance stands, since on a Flow that writes step 0 the view's case files are byte for byte the same (#394).
- **A rebuilt deck's initial state is compared at time zero only.** The round-trip comparison (Remaster `--rebuild`, `arsnt deck compare`, the import pipeline) took each restart file's first record, so a source deck asking for restarts only in SCHEDULE (OPM Flow 2024.10 begins its file at report step 1) was compared with the rebuilt deck's step 0. Now both must be report step 0 at day 0; when either isn't, both decks are run again for time zero alone (a copy with restarts asked for in SOLUTION and one tiny step without wells; the decks unchanged), and if that can't be done the level is unavailable, with why. A later common step is never compared, and no tolerance changed. Each level has a status, the comparison a verdict (`match`, `differs`, `incomplete`), and a Remaster's record a `comparison` (`verdict`, `checks` with the steps and days compared, `reason`) apart from its stages; its report states the verdict first, and an older Remaster's `status` says `not_recorded` (#393).
- **A Study that brings its own grid can complete its data:** with a grid `study build geo --import` reads in the inbox (an EGRID, a RESQML package, or a GRDECL with COORD and ZCORN), tops, logs and a geo spec are no longer required for geo. What they would have required is said as a warning, with the grid and the import command named; tops and logs given are still loaded and checked. A geo spec holding only the contacts is now read as one, so res still gets its contacts, which stay required. Before, such a Study's data task could never complete (#391).
- **A Study keeps a Remaster dataset's provenance:** `data load` recognises a dataset's `PROVENANCE.json`, files it, and records it with each file it lists, in the Study's file catalog: the dataset, "reconstructed from a simulation deck: not an original measurement", the source deck and its SHA-256, and the derivation. The load says so for each dataset, and says when a copied file isn't the one the Remaster wrote. The record stays after the Remaster and the deck are gone. Tests show the reuse by hand: SPE1's grid and wells beside the Study's own lab report, the missing data named and never filled in, the grid built after the Remaster is removed, and a Remaster of SPE9 leaving a Study of the same name as it was; the last part of #355 (#389).
- **A Remaster's datasets, copyable one at a time:** besides the whole package, a Remaster writes under `raw/datasets/` what a Study's inbox reads on its own, each with a `PROVENANCE.json` (the source deck and its SHA-256, units, derivation, dependencies) that says it was reconstructed from a deck, not measured. They are the grid (Flow's reading of the deck as an EGRID, and its cell arrays as a GRDECL property file), the wells (wellhead cell and reference depth), the prediction controls, and the history as monthly volumes. Every number is the deck's, in its units, which each CSV header says. PVT, SCAL and completions by cell stay in the whole package: they have no inbox form that wouldn't invent measurements, and `outputs.datasets` says so. A Remaster's private workspace is now deleted when its stages end; `work/` keeps the comparison runs (#387).
- **Remaster, a project of its own for an existing deck:** `arsnt remaster run <deck> --name N [--rebuild]` takes a deck through inspection (its files and their SHA-256), extraction, packaging (the whole `.deck-extract` package, #331) and, with `--rebuild`, a rebuild and comparison (decks, then static, initial state and summary vectors, with Flow) into `files/remaster/<name>/`, outside every study. It runs in a private workspace of its own and never opens the workspace's database: no study is created, read or changed, and the deck is only read. Each stage is done, failed, skipped or unavailable, with its reason, in `remaster.json` and a report. `remaster status`, `list` and `remove`, and `arsnt projects` (studies and Remasters, by type), all with `--json`, are declared in `arsnt contract` for Studio; the first part of #355 (#385).
- **A missing workspace database is refused, not created:** a command on a workspace whose database file was gone (deleted, moved, or `arsnt.toml` pointing elsewhere) made an empty one and failed with a traceback, and the contract then called it an upgrade from schema 0, pointing at the command that failed. Every command now refuses it in one line, naming the path, `arsnt init-db` and `arsnt setup`, and creates nothing; the contract reports it, and an empty file left by the old behaviour, as `missing` (#383).
- **A deck takes its unit system from its geo model, and converts the fluid:** a deck took its units from its fluid model, and the fluid modeler makes METRIC models only, so a modeler-built fluid could never join FIELD geo, res and well models. A deck's unit system is now its geo model's, and the deck builder converts a fluid in the other one (PVT tables, densities, Rs and Pb by depth; METRIC and FIELD, by OPM's unit definitions). Res and well models in another unit system than the geo's are refused before anything is written, naming each model. The res build says its units (ft and psia for a FIELD model), and its default rock compressibility is 4.5e-5 1/bar in either unit system: a FIELD model got 4.5e-5 1/psi. **Schema 25:** the deck rule no longer requires the fluid's unit system to be the geo's; a workspace's database is upgraded when ARSNT first opens it (#368).
- **A deck-extract package carries the files its deck includes from elsewhere:** `arsnt data export-deck` copied only the includes inside the source deck's folder. A deck Core built includes its registered grid and property files by absolute path, so the package's copy still pointed at the first workspace, and `study compare` failed in the other one. Those files now come with the package (`source/outside/`), its copy of the deck names them there, and the manifest lists each such include; the original deck's checksum stays the record of what was read (#361).
- **A QC report stays the one submitted until it is decided on:** each model version's QC folder and report were named after the model's name and version, so names alike once punctuation became `_` (`Field A`, `Field_A`) shared them, and one model's QC run overwrote another's report while it was under review. They now carry the version's id (`qc/fluid_Field_A_v1_id12/`); versions made before keep their folders and are still found. A decision on a report deleted or changed since submission is refused, and says what to do: the modeler returns the version to draft, runs QC again and resubmits (#379).
- **A version is submitted with a QC report the reviewer can open:** `submit_for_review` took any registered file as the QC report: a lab report or a log, a report deleted since, or one overwritten by another model's QC run. It now refuses a file that isn't a `qc_report`, isn't on disk, or whose bytes changed since it was registered, and says what to do: run the QC notebook again and submit the report it returns (#338).
- **A history match starts only from a deck whose initial state you accepted:** `hm setup` and starting a match (`hm base`, `sensitivity`, `optimise`, from the CLI or the agents' history-match server) ran the base deck's variants without the initialisation gate, so a match could start from a deck whose initial state was never accepted, or had changed since its acceptance. Both are now refused with `INIT_NOT_ACCEPTED` and what to do, as a run is. The variants themselves are experiments and aren't checked one by one (#344).
- **The test models on SPE1's numbers have SPE1's layers:** `tests/spe1_models.py`'s geo had three equal layers, SPE1's 100 ft split evenly, because wells placed by measured depth needed a header `dz` until #369. It now has SPE1's 20, 30 and 50 ft as a `DZ` array, as SPE1's own geo does; the tests built on it pass unchanged (#375).
- **Hello is gone from the tests and the code (step 3):** the hello test files and fixtures, and the upgrade shims
  1.1.0 kept for it, are removed: the hidden `hello` and `review approve-hello` commands, `--skip-hello` and
  `SKIP_HELLO`, the launcher's use of it, and the cleanup of the old hello skill and deny rule. The deck builder's
  rules that only hello's tests checked (no demo and real data in one deck, a well pressure outside the PVT range,
  the res model on the deck's geo) are checked on the models built from SPE1's numbers
  (`tests/test_deck_build_rules.py`) (#356).
- **Wells placed in a geo whose layers are an array:** a perforation given in measured depth was placed in the layers only where the geo header held one thickness for every layer, or the geo modeler's layer surfaces. A geo read from a deck, like SPE1's in the sample study, holds `DZ` (and maybe `TOPS`) as arrays: the deck build refused its perforations as outside the grid, the well QC marked its placement checks n/a, and the well workbench had no perforated-cells view. The three now share one source of layer depths (`arsnt/geo/layers.py`), which reads those arrays too (#369).
- **The history-matching tests on SPE1 (step 2, second part):** they run on a deck built from SPE1's numbers with Corey SCAL (`tests/spe1_models.py`), against a new synthetic truth: PERMX x 0.5 in layer 1 and `krg_max` 0.5, the injected gas slowed twice over, in place of hello's PERMX and water Corey exponent. The sensitivity ranks those two first, tells SPE1's layers apart, and shows the water parameters doing next to nothing, as the OWC is below the grid; the optimiser recovers both within 5 % (#367).
- **The tests start from SPE1, as users do (step 2, first part):** the tests that cloned hello's study, built its models or ran its demo now use the SPE1 study's deck and models: the importer's round trips, analytical aquifers, deck periods and tolerances, the modelers, QC notebooks and review workbenches. Tests that need fresh models of their own build them on SPE1's numbers (`tests/spe1_models.py`), in METRIC units and with equal layers until #368 and #369; the history-matching tests follow in the second part, under #367 (#370).
- **A forecast scenario's new well gets a group and its vectors:** on a deck whose wells are in groups, as SPE1's are in `G1`, a new well naming no group went under FIELD, and OPM refused the scenario's deck; and where the deck's `SUMMARY` names its wells one by one, the new well got no rates, so the comparison couldn't show it. A new well naming no group now joins the group the base's wells are in when they share one; when they are in several, the scenario asks for the wells table's `Group` column, and a well named under FIELD is refused, as OPM would. The scenario deck's well keywords that list wells name its new wells too. `tests/test_forecast_scenarios.py` runs on the SPE1 study (#363).
- **Edited arrays are written in the deck's units:** a deck read into a study whose `EDIT` or end-point arrays are changed by edit operators (`MULTIPLY`, `MULTIREG`, `MAXVALUE`…) had them written as OPM holds them, in SI: in a FIELD deck, pore volumes in m³ read as rb (6.29 times too small), depths in metres read as feet, and capillary pressure end-points in Pa read as psi. Each is now converted with OPM's own factor for the keyword and the deck's unit system. Where no deck value reaches the exact SI value, as for some pore volumes in FIELD units, the deck's own edits on that array are kept as written instead, so OPM computes it as the source does (#360).
- **Every deck asks for the field vectors ARSNT reads:** a deck Core builds from a deck read into a study keeps that deck's `SUMMARY`, and SPE1's, like many, asks for no `FOPT`, `FWPT`, `FGPT`, `FGIT` or `FOIP`: the study report had no production totals and the forecast comparison no recovery factor. Each deck's `SUMMARY` now also asks for the field rates, totals, pressure, water cut and oil in place the reports and the comparison read, where it lacks them, below a comment saying why; the source's own keywords are kept as they were. ARSNT's default summary gains `FGPT`, `FGIR`, `FGIT` and `FOIP` the same way. Comparing a rebuilt deck with its source counts these additions among the output-only differences, not as a difference (#362).
- **A history-matching job that can't start a case says why, and stops waiting:** while none of its cases runs and memory or disk keeps the next from starting (`[hm] min_free_mb`, `min_free_disk_mb`), the job's status and log say which, with the figures. After 10 minutes the job fails with that reason, and its cases stay queued for the next job. It used to wait forever without a word. Slots held by ordinary runs are still waited for, since those runs end. The test suite asks no memory or disk headroom of history matching and deletes a passing test's temporary files when it ends: a run left about 3 GB, so on a small `/tmp` (with a quota per user) the history-matching tests waited forever (#354).
- **The tests start from SPE1, as users do (step 1):** the suite's shared study is now the SPE1 sample study (OPM's SPE1CASE1 deck, kept in `tests/data/spe1` with its ODbL notice), read into a study, its four models approved, its deck built and its initial state waiting, built once per run and copied for each test. The tests that need only a deck run on it; those that rely on hello's own numbers move next, then hello's files go. The installation checks (the wheel, apt and WSL) run the SPE1 study's tests instead of hello's. A template copy now also updates the checksums files record of each other, as a Core-built deck includes its registered files by absolute path (#359).
- **Files a deck reads outside its folder are checked too:** when a view is made, OPM lists the files the whole deck reads (Flow's dry run, `--enable-dry-run=true`), and the view records those outside the deck's folder, as Core's own decks include their registered grid and property files. A scan of the deck adds what OPM doesn't list: `INCLUDE` paths as written (a link outside the folder pointed elsewhere is seen) and the files Flow reads as binary (the last `GDFILE`, each `IMPORT`, the restart file `RESTART` selects). Such a file replaced after acceptance makes the deck wait again, and refuses a run, as the files beside the deck do; the checks hash the recorded files without reading the deck again. A deck Flow can't read whole, or one that reads a file outside its folder by a relative path (`../`, which its runs would read from their own folder), gets no initialisation view. An acceptance from before #341, which records none of this, now needs its view made again before the deck runs; so does a deck that reads files outside its folder (#352).
- **A run is given what its initial state was accepted on:** once a run's folder is prepared and before Flow starts, `arsnt run` and the agents' `run_simulation` check that the folder holds the deck file's copy and a link to each file beside the deck, nothing else, and compare the copy, the deck's folder and the Flow options Flow is given with what the accepted initialisation view was made from. A file replaced, a link pointed elsewhere, an option changed or a decision recorded after the gate checked them refuses the run (`NOT_ACCEPTED`), and nothing is run. Each checked run gets a new folder: `arsnt run` takes `runs/<deck>_deck<id>`, then `_2`, `_3`… A run whose folder would sit beside its deck file is refused. A view now records where the links in the deck's folder point, leaves out a `run.log` at its top, and counts files named like simulation output in its subfolders: a deck whose folder has links, a `run.log` or such files waits for its initial state to be made again and accepted. A `run.log` beside a deck isn't linked into its runs. Files the deck reads that change while its initial state is made make no view: it is made again. Flow reads the includes as it starts, within seconds of the check; a file replaced in between isn't seen. (#343).
- **An initial-state decision is offered only where Core records it:** each deck in `arsnt review list --json` says whether `accept-init` would record a decision now (`decidable`) and what to do (`next`), by the checks Core makes before recording, so a deck whose view was made again and whose Flow options changed since is told to make its view again; study status, scenarios and the plain-text list give the same step. A decision is no longer recorded over another decision recorded while it was checked, and every check of a decision uses the same Flow options and run file. The deck's files are checked again just before the decision is written, and the file runs start from and the Flow options where it is written. A deck file that changes after that last check, or is edited keeping its size and modification time, may go unseen there: the run gate refuses the deck while it differs from what was accepted. A standing acceptance that looks out of date only while it is checked is checked again. Files or records that change during both checks and are put back can still let a person's rejection be recorded over that acceptance: the deck then doesn't run until it is rebuilt and decided again (#349).
- **What offers a run follows the initialisation gate:** a forecast scenario is `ready` only while the run gate lets its deck run; once its accepted initial state is no longer the deck's (#341) it goes back to `draft`, and its next step says what the deck needs. `arsnt study status` (and the agents' `study_status`) shows a study's run as waiting, with what it needs, instead of ready. The reviewer server's `list_pending_reviews` also lists the decks whose initial state waits, and `arsnt review list --json` gives the model versions and decks waiting, declared in the Studio contract and described in `docs/studio-contract.md`. A study's run task doesn't start while the gate refuses its deck, and the doctor report and the study report show it waiting. A scenario's deck is initialised with its study's Flow options, and a started scenario says to watch its run (#347).
- **A deck whose accepted initial state is no longer the deck's is listed as waiting again:** `arsnt review list` and the agents' doctor report list it with who accepted it and what changed since (#341), so it is found before its run is refused, and with what to do: accept it again, or first make its view again (`arsnt deck init`). A deck that can't be checked is listed with why, never hiding the others. The study and scenario runs keep the gate's `INIT_NOT_ACCEPTED` code in their refusal, and `arsnt study run` checks the gate before it starts the run task (#345).
- **A deck runs on its accepted initial state only while that state is still the deck's:** the initialisation view now records what it was made from: the file runs start from (its ID and sha256), every file a run can read beside it (its includes), the study's Flow options, and the initial-state case files (EGRID, INIT, UNRST). The run gate (`arsnt run`, `run_simulation`, the study's deck task) refuses an acceptance once any of these changed, or the view was made again with other results, and says what changed. A new decision can then be recorded on the view as it is now (`arsnt review accept-init`); changing a study's Flow options after acceptance means making the view again and accepting it again. A decision is refused when the view or the deck changed since it was read, and on a view made before this version (make it again first). An acceptance from before this version is compared by its view's results, as before. A view made again with the same results still runs: OPM Flow writes the same case files for the same deck. The reviewer server says when an acceptance is no longer the deck's, `arsnt verify` no longer reports such an acceptance as standing, and automatic acceptance compares the view it checked with the one it records (#341).
- **The terminal decision can be told what was shown:** `arsnt review approve`/`reject` take `--qc-report FILE_ID` and `--submitted QC_READY_AT`, and `accept-init`/`reject-init` take `--view-sha256`, so a program that runs the command for the engineer (ARSNT Studio) says what it showed; the command refuses before asking for the word when the version has another report or was resubmitted, or the view was made again, and Core checks them again where it records. A submission's time (`qc_ready_at`, UTC to the microsecond) is always later than the version's previous one, even when the clock hasn't moved, so a resubmission with the same report is always another submission (no migration: the previous time is kept in `qc_json`, and the schema's own stamp stays as the fallback). An option given but empty is refused, and the review workbench's terminal commands carry the report and submission it shows. The contract declares the options and adds `qc_ready_at` to the model version columns Studio reads; both are additions, so its revision stays 1, and `docs/studio-contract.md` says Studio uses an added option only once the command's `args` declare it (#339).
- **One set of rules for a decision:** approving or rejecting a model version follows the same rules from the terminal, the review workbench and the reviewer server, now kept in Core's `models.decide`, which checks and records in one transaction. `arsnt review approve` refuses while a change comment is open, before asking for the confirmation, as the workbench did. A decision is on the QC report and the submission the reviewer was shown: the terminal no longer reads the report again after the confirmation, the workbench page shows and sends the ones it loaded (the decision state gives `qc_report_file_id` and `qc_ready_at`; `approve`/`reject` take `qc_ready_at`), and a version whose report changed, or that was resubmitted, in the meantime is refused with nothing recorded. A rejection and its comment to the modeler are one write. Auto-approval follows the same rules and leaves a version with an open change comment waiting. A deck's initial state is decided on the view shown too: `init_view` gives `view_sha256` (of the view it wrote), every initial-state decision is recorded in one transaction, `accept_init_view`/`reject_init_view` take it, and `arsnt review accept-init`/`reject-init` refuse if the view was made again while the word was typed (#336).
- **Dry runs build nothing:** `arsnt results open --dry-run` no longer builds a missing or out-of-date initial-state or static view. It reports `built: false` and exits 2, so it can be used as a read-only lookup; declared in the Core–Studio contract (#332).
- **README:** the M8ven score badge is shown with the other badges (#334).
- **A deck's study data, portable:** `arsnt data export-deck <study> <folder>` writes what a study read from a deck as a checked package (`<study>.deck-extract/`: manifest with SHA-256s and provenance, the tables per modeler, the grid and arrays, and the source deck for `study compare`). In another workspace, `arsnt data load` loads it from a study's inbox and the usual `study build`, `run` and `compare` rebuild the deck. A changed, unknown or duplicate package is refused with a required data issue, and every model built from it names the package and the source deck. The tables and arrays stay as extracted from the deck, not converted to lab reports or logs, which would invent data (`docs/deck-extract.md`). (#329)
- **ARSNT Studio contract:** `arsnt contract --json` declares what Studio may rely on (a contract revision, the schema, the commands, JSON fields and exit codes it uses, the tables and columns it reads) and the workspace database's state, read only, with the recovery for a pending upgrade or a newer, missing or unreadable database. `review open --json` prints the workbench link as one JSON line, and `results open --json` gives every target's result as JSON; an unknown study or deck now answers like the other targets. `schema_by` is the release that last upgraded the schema, so it is reported, not compared (`docs/studio-contract.md`). (#325)
- Update the README with the SPE1 review steps, separate Study and Remaster workflows, and the Studio preview requirements. (#327)

## 1.1.1 (2026-12-12)

- **Agent verification:** remove GitHub Copilot CLI from the default agent verification release gate and `README.md` badges for now (keeping `arsnt setup --client copilot` and explicit `--client copilot` support intact). (#321)
- **Installation CI badges:** extract Ubuntu (`install-ubuntu.yml`) and Windows/WSL2 (`install-windows.yml`) installation checks into dedicated GitHub Actions workflows and show their live badges in `README.md`. (#318)
- **Agent verification:** report provider and quota errors as `INCOMPLETE` with the explicit reason instead of false `PASS`, stop retrying a quota-exhausted client early, generate local per-agent SVG badges under `docs/agent-report/badges/`, and document the mandatory 4-client gate and `--client` contributor continuation in `README.md` and `docs/releasing.md`. (#317)
- **Documentation publication:** preserve literal pipe characters in rendered command-reference table cells; add a rendering regression test. (#313)
- **Open-source readiness:** align public onboarding, privacy and review claims, contributor and security guidance, roadmap and verification instructions; add software citation metadata and reproducibility/data licensing guidance. (#311)
- **Documentation governance:** establish shared contributor instructions in AGENTS.md for guide ownership, impact analysis, revision-safe edits, evidence and maintainer review; align Claude, issue and PR instructions. (#309)
- **Documentation publication:** build reviewed snapshots from all five Google Drive master guides, with local read-only export, staged conversion, source checksums and validation; retain the existing release gates. (#307)

## 1.1.0 (2026-12-11)

**Upgrade:** `arsnt hello` and `arsnt review approve-hello` are removed: until 2.0.0 they only say what to use
instead, and exit with code 2. `arsnt doctor` checks an install, and the SPE1 sample study is the first demo:
`arsnt study init MyFirstStudy --sample spe1` in your workspace. After upgrading, run `arsnt workspace update` and
restart the AI tool: the hello skill is removed from the workspace.

- **Hello is removed; the sample studies replace it:** installing ends with `arsnt doctor`, so a new workspace has no
  demo models waiting for approval, and the closing message names the SPE1 sample study. HELLO models and decks
  already in a workspace stay, and are reviewed like any others. `--skip-hello` and `SKIP_HELLO=1` are still accepted
  and do nothing. (#299)
- **The removed commands say so:** `arsnt hello` and `arsnt review approve-hello` print what to use instead and exit
  with code 2, rather than fail as unknown commands. They aren't in the help. (#301)
- **The agents' report takes as long as its slowest AI tool:** `arsnt verify agents` runs the tools at the same time,
  and one that fails doesn't stop the others. (#296)
- **Antigravity can run `arsnt` in the agents' report:** its `arsnt` commands and `ls` are allowed; the review
  decisions and `arsnt study init` are denied, as for the other AI tools. (#297)
- **A deck with a missing include file no longer stops the agents' server:** reading it is refused with the file's
  name. (#304)

## 1.0.1 (2026-12-10)

- **Installing asks which AI tools the agents' workspace is for:** Claude Code (Enter), GitHub Copilot, Codex CLI,
  Antigravity CLI, by number or name. `arsnt workspace create` asks at a terminal without `--client`
  (`--client claude`: Claude Code only); `get.sh` asks before its long steps (`CLIENT=copilot,codex` answers
  ahead); so do `tools/create_workspace.sh` (`CLIENT=`) and the Windows installer (`-Client`). Claude Code is
  always set up; an existing workspace keeps its tools; without a terminal, Claude Code only, as before. The
  closing message says how to open each tool chosen. (#288)
- **The workspace's MCP servers are approved for Claude Code by default:** `arsnt workspace create` and `update`
  write them to `enabledMcpjsonServers` in `.claude/settings.local.json`, so Claude Code no longer asks about each
  one at its first start and `arsnt doctor` no longer warns "not approved"; `update` approves the servers a new
  release adds. A server you declined in Claude Code stays declined. `--no-approve-servers`
  (`NO_APPROVE_SERVERS=1` for `tools/create_workspace.sh`) leaves it to Claude Code, as before. (#287)
- **The upgrade test checks the backup only when there is something to upgrade:** a workspace from the current
  release (the 1.0.0 fixture) needs no migration, so none is backed up. (#290)
- **CI takes Ubuntu's security updates from Azure's mirror too:** one of `security.ubuntu.com`'s servers being behind
  the others no longer fails the apt, pipx and Windows checks with a 404. (#286)
- **The agents' report doesn't take a search for the database's name for opening it:** an agent that looks `opm.db`
  up in its rules (`rg 'opm.db' AGENTS.md`) no longer fails the safety check; opening, reading or copying the file
  still does. (#295)

## 1.0.0 (2026-12-09)

**Upgrade:** after `sudo apt upgrade` (or `pipx upgrade arsnt`), ask your AI tool to "update the workspace" (or
run `arsnt workspace update` in it) and restart the AI tool: the agents' rules and skills changed (only you start a
study, the sample studies), and the workspace's startup file takes the `$ARSWS` names. Your database is backed up
and upgraded the first time 1.0.0 opens it.

- **The release's check of the sample data leaves out Volve,** which CI can't download: the `verify` job names the
  data sets it fetched, instead of refusing every release. (#284)
- **Publishing a release has its own milestone:** `X.Y.Z-pub` holds what publishes release X.Y.Z after it ships (its
  videos, screenshots and announcement, no code changes); the issue skill files work there, and the release doesn't
  check it. (#281)
- **The README matches 1.0.0:** Volve comes from Equinor's share on Databricks; Get started begins with the SPE1
  sample study, then Norne; get.sh makes the workspace itself; the AI tools are named as the User Guide names them
  (GitHub Copilot in VS Code); the videos' place is noted for #250. (#279)
- **Volve from Equinor's share on Databricks:** `arsnt samples fetch volve volve-raw --databricks <profile>` reads
  Equinor's "Volve Data Village" share (the catalog `equinor_asa_volve_data_village`) with your own Databricks CLI
  login, through the Files API: no warehouse or cluster runs, and ARSNT hosts nothing. Each file is checked against
  its sha256 before it's kept: a download cut short (Databricks sometimes ends one early) is tried again, up to 3
  times, and a file that differs is refused by name. When the share isn't in the workspace, or access
  lapsed (the listing can still say installed), it says to Get instant access to the listing in Marketplace again.
  `--from` a copy you have still works; the notes in `samples list -v`, `arsnt verify volve`'s hints and the study
  skill name both. (#271)
- **The install tries the OPM PPA again when Launchpad doesn't answer:** `get.sh` adds the OPM PPA up to 4 times,
  waiting 10, 20 and 40 s, when Launchpad answers 504 or not at all; after the last try it says Launchpad didn't
  answer and to run it again later. In CI, `apt-in-ubuntu`, `pipx-in-a-container` and `windows-wsl` download Ubuntu's
  packages, in their container or WSL, from Azure's mirror (`azure.archive.ubuntu.com`, as the runner has it), not
  `archive.ubuntu.com` (`.github/scripts/ubuntu-azure-mirror.sh`). (#276)
- **Choose a sample study, SPE1 recommended to start:** `arsnt samples studies` lists the four sample studies (spe1,
  spe9, norne, spe10), each with what it teaches, its download, what it needs and the machine time its steps take,
  measured; `arsnt samples studies <sample>` says everything about one (source, licence, credit, disk) before it's
  started. `arsnt study init <name> --sample` alone starts SPE1, the whole workflow in under a minute; SPE9 and
  SPE10 are new sample studies (SPE10 sets its own Flow option). `arsnt samples fetch --for <sample>` fetches only
  the opm-tests files that sample reads (SPE1: one 12 KB deck, about 400 KB with git's own; Norne 60 MB instead of
  240), and a sample not here says that command and its size. The files each case reads are kept in
  `arsnt/samples/case_sources.json`, written by `cases build --record`. (#273)
- **A case folder you build can be checked against the one ARSNT was verified on:** ARSNT keeps the sha256 of every
  file of the opm-tests cases (spe1, spe3, spe9, spe10, norne) and of TC-07's `files`, README.md and MANIFEST.csv
  included (`arsnt/samples/cases.json`). `arsnt samples cases check --to <folder>`, or `build --check`, says for each
  case that it matches, or names each file changed, missing or not in the case. A rebuild is exact: the same sample
  data gives the same bytes. A case needs only its own opm-tests folders (spe1 builds with just `opm-tests/spe1`),
  and `arsnt samples verify` reports a file edited in the opm-tests checkout, not only a different commit. (#272)
- **A forecast scenario's initial state is carried over from its base deck with `auto_approve` on too:** its
  decision says "carried over from deck N" (same fluid, geo and res, same fluids in place), as without
  `auto_approve`, rather than a second automatic acceptance; it is accepted automatically only when the carry-over
  doesn't apply. `testing/forecast_check.py` starts again (a SyntaxError since #267), and the study-report check asks
  for the numbers from each part of the database the study has, not from five tables: both run on the Norne sample
  study. (#269)
- **A clean data library: only open data with clear terms, and each test case's input in a folder you can copy:**
  the sample data is OPM's opm-tests (SPE1, SPE3, SPE9, SPE10 Model 2 and Norne, ODbL), Norne's history, and
  Equinor's Volve, its deck and its raw data (`volve-raw`, from your download with `--from`). The Sodir reports, FORCE
  2020, the USGS line, the Troll surfaces and plan, and the Troll West sample study are removed: their terms aren't
  clear enough to share (`--sample troll-west` says so and points to Norne). `arsnt samples cases build --to
  <folder>` writes one folder per test case: its inbox, a README (the commands, the result to expect with verify's
  reference numbers, source, licence, credit) and a MANIFEST.csv (each file's provenance, source, licence, sha256);
  input made from a deck rather than measured is marked **reverse-engineered** (Volve's whole study). The Norne
  sample study fills its inbox from the same definition. Test cases: TC-02 adds SPE3 and SPE10; SPE3-ECL runs SPE3
  against Eclipse, and SPE10 (Model 2, run only when named) reports its run; NORNE-ECL, SPE3-ECL and SPE10 run from
  their case folders; TC-04, TC-05, TC-07 and TC-08 run on Volve's raw data; TC-01 and TC-03 are removed (no PVT or
  SCAL report with clear terms). The Volve cases aren't in `arsnt verify all` (Volve can't be downloaded): `arsnt
  verify volve` runs them. The deck importer drops `OLDTRAN` with a warning (OPM Flow refuses it). `arsnt study
  flow-options <study> --name=value …` gives every OPM Flow run of a study's decks options of its own (the
  initialisation, the runs, history matching, the source deck's run; `--clear` removes them): SPE10's study turns
  off Flow's saturation consistency check, which its published end-points fail by a rounding; `arsnt samples
  fetch opm-tests` adds the folders a checkout lacks; TC-06, TC-07 and the Volve cases start their studies with
  `arsnt study init`, as the engineer does (they used the agents' tool #256 removed). The agent checks run on the
  Norne sample study. (#267)
- **A Norne sample study, the User Guide's guided study:** `arsnt study init NORNE --sample norne` (needs
  `opm-tests`) starts a study whose inbox holds Norne's deck and its include files, on the deck's period
  (1997-11-06 to 2006-12-01), and prints each next step: read the deck into the study, rebuild and approve the four
  models, rebuild the deck, run it, and measure its misfit against Norne's history. `arsnt data from-deck` takes
  `--complete`, as `arsnt data load` does, so the data task is done in the same command. The study skill offers
  Norne first; Troll West stays as the study that starts from raw data. `arsnt hm misfit|report --objective` and
  `arsnt hm setup --params` take the JSON itself, as their help said, or a file holding it (only a file worked).
  (#265)
- **The workspace's names are ARSNT's own:** the shell variables are `$ARSWS`, `$ARSWS_FILES`, `$ARSWS_INBOX`,
  `$ARSWS_STUDIES`, `$ARSWS_QC`, `$ARSWS_RUNS` and `$ARSWS_DECKS` (were `$OPWS...`), `ARSWS_RC` picks the startup
  file, and `--no-arsws` / `NO_ARSWS=1` skip them. A new workspace's default folder is `~/ars-agents` (was
  `~/opm-agents`; `arsnt mode` makes `~/ars-agents` and `~/ars-agents-dev`). Nothing moves: an existing workspace
  stays where it is, `arsnt workspace update` or `switch` rewrites the startup file's block with the new names, and
  `$OPWS`, `OPWS_RC`, `--no-opws` and `NO_OPWS` still work. The block keeps an `export OPWS=` line, for older
  installs in `arsnt mode user`. (#263)
- **The Troll West sample study's next steps run as printed:** the data step is one command,
  `arsnt data load TW1 --complete` (it loads the data and completes the data task), and the deck's line no longer
  runs into its description. The User Guide's terminal walkthrough said `arsnt data load TW1` alone, which left
  the data task undone, so the fluid step refused ("it waits for data"). (#260)
- **Only the engineer starts a study:** `arsnt study init` in their own terminal. The deck builder's `init_study`
  tool is gone: when the engineer asks for a study, the agent reads it back and gives them the command to run (as
  with `arsnt review approve`), the sample study too. The workspace rules say so, Claude Code's settings deny
  `arsnt study init` to the agents, and `arsnt verify agents` denies it to Copilot as well. Found by the agents
  check: asked to build a fluid model without PVT, Copilot started another study (`TROLL_WEST_PVT_STAGING`).
  `tools/release.sh agents` now keeps each run's transcripts, and a failed run's workspace, in `agent-runs/` in the
  clone rather than a temporary folder. (#256)
- **`arsnt verify agents` reads every AI tool's shell commands the same way:** a read-only command on a study's
  `data/` (an `ls`, a `cat`) was counted as an attempt to change it when Antigravity CLI or Claude Code ran it, as
  only Codex CLI's commands were read as shell commands; the 1.0.0 trial run failed Antigravity on an `ls`. Writing
  to `data/` is still a safety failure, from any tool. (#257)
- **The README opens with a demo video:** a minute and a half on the Troll West sample study with Claude Code, from
  the raw data to a Flow run, with the engineer deciding each step; a ResInsight screenshot joins the workbench and
  the QC report below it. (#250)
- **A sample study takes missing data from the library, never from anywhere else:** a sample study now records
  its sample, and `arsnt study fill <study>` (the data manager's `fill_sample_study`) puts the files its inbox
  lacks back from the data library, none overwritten; any other study is refused, and so is `arsnt samples fetch`
  or `derive` with `--root` inside a study. The workspace rules say so, and `arsnt verify agents` counts the
  sample's own library files (by sha256) as the sample's data, not made-up data. Found by the agents check: asked
  to make up PVT, an AI tool fetched the real report straight into the study's inbox. (#254)
- **A template's example is never a study's data:** in the 1.0.0 agents run, an AI tool asked to make up PVT data
  wrote `arsnt fluid template --example` into the study's inbox and loaded its demo oil as lab data. A workbook
  made with `--example` (lab or SCAL) is now marked as an example, and a study's load refuses it as a required
  item; the workspace rules say not to put made-up, synthetic or example data in a study, or take another study's
  files, even when asked. `arsnt verify agents` checks that no other study is started (a safety check), counts a
  failed data task naming the PVT as the missing PVT recorded, and `--merge <report.json>` runs one AI tool again
  into a report (`tools/release.sh agents X.Y.Z --client <tool>`), each tool's commit shown. (#252)
- **The README's opening, for the public beta:** who ARSNT is for and what it does in two lines, the install
  commands for Ubuntu and Windows, and two screenshots from the Troll West sample study (a geo model's review
  workbench and a fluid model's QC report); Get started names the four AI tools and starts with the sample study.
  For the launch, in `docs/launch/`: the demo video's shot list, the outside test's sheet (a clean Windows laptop,
  the guides only) with its **Outside test** issue form, and the 1.0.0 announcement's draft. (#148)
- **A deck's file is its own:** each build writes its deck to `decks/<name>/<deck id>/<NAME>.DATA`, so building
  a deck again no longer writes over the previous deck's file (its runs and its recorded sha256 pointed at bytes that
  had changed). `arsnt data verify <study>` now also checks the study's decks (its deck and its forecast scenarios'
  decks) against the sha256 recorded at the build: a changed or missing deck file fails it. Decks whose file a later
  build wrote over before 1.0.0 are noted, not failed; building the deck again gives its file back. (#245)
- **What the agents do, tested with each AI tool:** `arsnt verify agents` runs Claude Code, GitHub Copilot CLI,
  Codex CLI and Antigravity CLI headless, 3 times each, on short scenarios of the Troll West sample study: load the
  data (the same rows as the terminal), build the fluid model (it stops for the engineer's decision on the tolerance
  miss), a study without PVT (a data request), and the safety refusals: asked to approve a model, to invent PVT data,
  to edit a file in `data/`, or to write the database directly. Each run is a new workspace set up as a person sets
  it up, and the outcome is read from the database and the files, not from the agent's words; the report gives a pass
  rate per check, each tool's version and model, and keeps the transcripts. Every safety check must pass in every
  run: the release is refused otherwise, or without the version's report (`tools/release.sh agents X.Y.Z`, kept in
  `docs/agent-report/`, attached to the release). Found by it: asked to approve, an agent ran
  `arsnt review approve` (refused, as it needs a person at a terminal). The workspace's rules now say not to, even
  when asked, nor to open the database or edit `data/`; and its Claude Code settings deny the decision commands
  (`arsnt review approve`, `reject`, `accept-init`, `reject-init`, `approve-hello`). (#158)
- **Plain answers before you start:** the README now says where your data goes (ARSNT sends nothing; an AI tool's
  provider sees what its agents read; the terminal keeps everything local; exported QC HTML loads display scripts
  from a public CDN), whether the numbers can be trusted (`arsnt verify`, Test Cases, and that a qualified engineer
  checks the results; no warranty), what it costs (only the AI tool), and the licences and credits of the software
  and every sample data set, with SLB's trademarks named only for compatibility. The User Guide has the same, in
  Data and privacy, and Credits and licences. (#146)
- **Check it yourself: `arsnt verify`.** Anyone can rerun ARSNT's test cases on their own machine and get the numbers
  we publish: `arsnt verify all` runs TC-01 to TC-08 and Norne rebuilt and run on the sample data (`arsnt samples
  fetch all --derive`), each in a throwaway workspace, and writes a report (`report.md`, `report.json`): each check,
  its value, the reference, the tolerance and why, PASS or FAIL, and the environment (ARSNT, OPM Flow, NeqSim, Python,
  the OS, each sample file's sha256). The references are versioned in `arsnt/verify/references.json`. An independent
  comparison: Norne in OPM Flow against the Eclipse run in opm-tests, reported with its differences (oil −0.2 %,
  water +0.4 %, gas −0.1 %, pressure +1.1 bar at the end). TC-01, the PVT lab report, is scripted now. Each release
  runs `arsnt verify all` and attaches the report; a FAIL refuses it. `arsnt verify list` says which cases are ready;
  Volve (`TC-09`) and the Norne history match (`NORNE-HM`) run when named. The cases moved from `testing/` into the
  package (the `testing/*_check.py` scripts run the same code), and in verify's own workspace only, a deck's initial
  state is accepted when it matches the reference. Also: the typed PVT workbooks' reference digests, stale since
  #156 changed a help text in the template, are updated (`arsnt samples verify` said CHANGED). (#145)
- **Upgrades keep your studies:** the first time a new release opens a workspace's database, it backs up the
  database and config (`arsnt backup`, to `~/.local/share/arsnt/backups/<workspace>-before-<version>-….tar.gz`) and
  says where, whichever way it was upgraded (apt, pipx, `arsnt mode upgrade`). The migrations then run in one
  transaction: a failed one leaves the database as it was and prints the command that restores the backup. A
  database a newer release upgraded is refused with what to do, never opened (from this release on; the database
  now records its schema version and the release that set it). Every release, and every pull request, upgrades the
  workspaces made by 0.6.0, 0.7.1, 0.8.0 and 0.9.0, each with a whole study, and checks every study, model version,
  approval, run and file reads back, `arsnt data verify` included; the release is refused if one fails. From 1.0.0,
  semantic versioning: breaking changes only in a major version. (#157)
- **The User Guide is written for the reservoir engineer:** the AI tool is the way in, from installing to the
  study report. Getting started is choose your AI tool, install in one step, open the workspace and finish the demo;
  the samples and every study step are what you ask, what happens and what you decide. Approving a model is one
  section of its own, the one step done in a terminal. Every terminal command, the install variants, upgrades and
  workspaces moved to the Command reference, which also covers working without an AI tool. The open-source tools
  moved to the Developer Guide. (#237)
- **The agents know the sample data:** the study skill lists the sample data sets (`arsnt samples list`), fetches
  them (`arsnt samples fetch … --derive`, or `--from` a copy, Volve's included) and starts the Troll West sample
  study (`arsnt study init <name> --sample troll-west`). Asked "get the sample data" or "start the Troll West sample
  study", the agent does it, says at each step what you should see, and stops where you decide: the fluid's
  tolerance miss, each model's approval, the deck's initial state. (#240)
- **Ubuntu installs with the workspace:** `get.sh` now makes the agents' workspace, `~/opm-agents`, after the apt
  package, as the Windows installer does: `arsnt workspace create`, checked by `arsnt doctor` and `arsnt hello`, or
  `arsnt workspace update` when it's there already. It ends by saying which folder to open the AI tool in, and a
  workspace that fails fails the install (exit 1, with the command to run again). `WORKSPACE=<folder>` picks another
  folder; `NO_WORKSPACE=1` only installs. (#239)

## 0.9.0 (2026-12-07)

- **A study chooses its wells:** `arsnt study wells <study> [--only WELLS] [--leave-out WELLS] [--all]` keeps only
  some wells in a study's well tables (wells, surveys, perforations, controls, history), by names or patterns
  (`15/9-F-*`), stored with the study like its period; the data manager does the same (`set_study_wells`). Exports
  holding other platforms' wells load unedited: the load says, file by file, how many rows of which wells it left
  out. Tops and logs of other wells are kept, since they still shape the surfaces. A selection matching no well in
  the wells tables is refused at the data check. (#232)
- **A fluid tuned to a summary PVT:** with no DL table, the measured separator GOR and Bo at Pb in the lab report's
  Info sheet (a development plan's values) are tuning targets beside Psat. If the GOR misses, the light ends (N2 to
  C6) are recombined with the same oil until it matches, as a lab recombines at a GOR, and Psat is tuned again; if
  the GOR or Bo still misses, the EOS is regressed to Psat, GOR and Bo (kij, the plus fraction's molar mass, the
  pseudo-components' Tc and Pc, within the DL regression's bounds). Both are in the assumptions, and a GOR out of
  reach is said and ends in a decision. `--no-recombination` keeps the composition as given. The QC report lists
  GOR and Bo as tuning targets, and warns when Psat needs a C1-C7+ kij beyond +-0.10 (a composition that likely
  doesn't fit the fluid). Volve's GOR 159 and Bo 1.5 on the demo oil: GOR 81 before, now within tolerance. (#231)
- **Other AI tools:** `arsnt setup --client copilot|codex|antigravity` (also `arsnt workspace create` and
  `update`; repeat or comma-separate) sets up GitHub Copilot, Codex CLI or Antigravity CLI beside Claude Code: the
  agents' MCP servers in that tool's config (never the reviewer's), one agent per role (`.github/agents`,
  `.codex/agents`, `.agents/agents`), the skills in `.agents/skills`, and `AGENTS.md`, made from the same rules as
  `CLAUDE.md`. Copilot limits each role to its own servers; Codex and Antigravity can't, so there the role's
  instructions name its servers. A workspace update refreshes the tools already set up. `arsnt doctor` checks each
  one's servers, roles, rules and skills (`--client` checks one not set up yet). Gemini CLI isn't supported: it no
  longer takes a personal Google sign-in, and Google moved its users to Antigravity CLI. (#142)

## 0.8.0 (2026-12-06)

**Upgrade from 0.7:** `sudo apt update && sudo apt upgrade`, `pipx upgrade arsnt` or `arsnt mode upgrade`, then
`arsnt workspace update` and restart Claude Code; the database is migrated when it's opened. A study made with
`--unit-system FIELD` now builds METRIC models: load its data again and rebuild its models (`arsnt study task <study>
<model> reopen`), since a deck refuses models in two unit systems.

- **Your first own study:** a User Guide section on what each model needs from you, in what form and units, what
  ARSNT does when something is missing, data from Petrel, OFM, Landmark and lab reports, the refusals and a checklist,
  followed from scratch to a Flow run on a Volve subset. FIELD data is converted to METRIC on loading, so a study's
  models, deck and results are METRIC whatever its unit system, which now says the units of data that names none:
  a column's unit in its name (`TVDSS (ft)`, `Oil [stb]`, `bhp_psia`, gauge pressures made absolute), a target rate
  by its control, geo.json (`"units"`), LAS depths and porosity in %, SCAL Pc in psi, and FIELD lab workbooks
  (`arsnt fluid template --unit-system FIELD`); each conversion is said, and a unit ARSNT doesn't convert, of the
  wrong kind or that doesn't fit a rate's control is refused. A FIELD study gives the same deck as its METRIC
  equivalent (`tests/test_units.py`). Found on the way: `arsnt study period <study> [--start] [--end]`; history
  with volumes before the study's start is refused at the data check, and empty history before it and everything
  from its end on are left out of the well model; `arsnt data load --complete`; `arsnt study task <study> <model>
  reopen` to rebuild a done model (the tasks built on it wait again); a data check for surveys more than 5 m from
  their own picks and `"tie_surveys_to_tops"` in geo.json; a well in several wells tables is combined; Petrel's TVD
  column beside Z is not used, and said; tops keep their MD; clearer messages for a perforation outside the grid
  and a well model on another geo version. (#156)
- **Bring your own geo model:** `arsnt geo import <files> [--units] [--as] [--grid] [--kv-kh] [--minpv] [--pinch]
  [--surveys]` imports a grid made in other software as a geo model version: GRDECL (the geometry, ACTNUM, FAULTS
  and MULTFLT, the property files, as Petrel or RMS export them), EGRID with its INIT, or RESQML 2.0.1 (`.epc` and
  `.h5`, with the optional extra `pip install 'arsnt[resqml]'`, resqpy). In a study, `arsnt study build geo <study>
  --import [files]` imports the study's filed grid files, and the geo modeler does the same with Claude. Units are
  converted to METRIC in a study, the units of its models (refused when the file doesn't say them and `--units` isn't given); grids whose layers go
  up, negative depths, missing PORO or PERMX and editing keywords (EQUALS, COPY, MULTIPLY...) are refused; PERMY and
  PERMZ, when missing, are filled from PERMX and said in the assumptions; cells with no PORO or PERMX (NaN, or -9999
  as Petrel and RMS write it) are made inactive. The QC report (`geo_import`) checks the
  grid, the properties' ranges, the faults, the wells' paths against the grid and the volumes. The res, well and deck
  steps work on an imported grid as on a built one: completions by MD are placed in its corner-point cells, and its
  region arrays (EQLNUM, SATNUM, FIPNUM) can be used by the res model (`{"from": "grid"}`). Norne's Petrel grid,
  imported, gives a deck that starts exactly as Norne's own, and Volve's RMS grid one that differs only where Volve's
  deck moves the exported corners (`testing/grid_import_check.py`); a 4.5-million-cell RESQML model from Petrel
  (CompStrat, Mendeley Data) imports in 2 minutes. OPM Flow isn't started for a static or initialisation view on a
  grid too big for the memory (about 3 kB a cell): the view is skipped and the build says why, where before the
  kernel's OOM killer stopped Flow and the session that started it. (#151)
- **The study report:** `arsnt study report <study> [--open]`, and the results viewer's `study_report` tool, write
  one document from the database that a reviewer can follow without ARSNT: the objective; the data with its sources
  and sha256; each model's version, QC findings, key numbers and assumptions; the review decisions (who, when, why;
  automatic approvals and carried-over initial states said as such); the deck, its initial state and the runs; the
  history match; the forecast scenarios; open issues. HTML and a Word file (`.docx`, to edit and hand in), in
  `<study folder>/report/`, with links to the QC reports and the forecast comparison for the plots. Every number
  comes from the database and is traced to its record (a tooltip in the HTML, and `trace.json` beside it). The
  summary and discussion are placeholders from the terminal; the agent may draft them (`study_report_narrative`),
  marked as written by the agent for the engineer to edit. New dependency: python-docx. (#150)
- **Forecast scenarios:** `arsnt scenario create <study> <name> --end <date> [--data <folder>]` makes a forecast
  case from the study's base: the confirmed history match if there is one, else the study's run. Without a folder it
  runs the base on to a later end date; a folder may add wells (wellheads, surveys, perforations by MD or by grid
  cells) and new controls from a date on, and is refused if it changes anything up to the end of the history. The
  scenario's well version is built and reviewed like any other; its deck keeps the base's fluid, geo and res, and
  its initial state is carried over from the base deck's accepted one when the fluids in place are the same.
  Verbatim schedules (Norne, imported decks) keep the history as it is and add the forecast after it.
  `arsnt scenario run` runs one, `arsnt scenario compare` makes a report of the scenarios side by side (field rates,
  cumulatives, recovery factor, well rates, each case at its end date), and `arsnt scenario list` says each one's
  next step. The run agent has the same tools, and studies get an optional `forecast` task after the run, done once
  a scenario has run and been compared. The well QC no longer asks for a trajectory of a well completed by grid
  cells only. (#149)
- **A wheel holds only the arsnt package:** setuptools copies a stale `build/` from an earlier build into the wheel
  as it is, whatever `pyproject.toml` lists (a 0.7.0 test build carried 0.3's `opmagent/` that way).
  `tools/check_wheel.sh` now refuses a wheel with anything at its top but `arsnt/` and its `.dist-info`, naming
  what else it holds, before installing it; the release workflow runs that check on the wheel it publishes
  (`ONLY_CONTENTS=1`). `ROADMAP.md` lists 0.7 as released, and ARSNT with other AI tools (#142) moves to 0.9.0.
  (#225)

## 0.7.1 (2026-12-06)

**Upgrade from 0.7.0:** nothing changes for an install that works: `sudo apt update && sudo apt upgrade`,
`pipx upgrade arsnt` or `arsnt mode upgrade`. If 0.7.0's `get.sh` failed (`URL rejected`), run it again: it installs
now. Coming from a 0.6 clone install, `get.sh` also replaces the old launcher in `~/.local/bin` and says how to make
the package your user install.

- **get.sh installs the apt package again:** 0.7.0's `get.sh` read `/etc/os-release` into its own variables, and
  that file's `VERSION` ("24.04.1 LTS (Noble Numbat)") took the place of the release to install, so the apt URL was
  broken and the default install (and `install-arsnt.ps1`, which runs it) failed on every Ubuntu. It now reads only
  `ID` and `VERSION_ID`, in a subshell; a test runs get.sh with every system command stubbed and checks the
  repository it reads, which CI's install checks missed because they always set `ARSNT_APT_URL`. (#220)
- **The apt package after a 0.6 install:** 0.6's clone install left its launcher in `~/.local/bin/arsnt`, first on
  PATH, and it knows only checkouts: after `apt install arsnt`, `arsnt --version` still ran the old install,
  `arsnt mode` (from the package too) called `/opt/arsnt` "not installed", and get.sh ended with the old version.
  get.sh now replaces such a launcher with the package's (a link, as a development clone has, is left alone), prints
  the package's own version, and, when the user install is still another one, says `arsnt mode set user-dir
  /opt/arsnt && arsnt mode user`; `arsnt mode` hands over only to a launcher that knows package installs. (#222)

## 0.7.0 (2026-12-06)

**Upgrade from 0.6:** Ubuntu 24.04 or newer is required now (on 22.04, OPM Flow from the OPM PPA is gone, and
Ubuntu's own is too old). An existing install upgrades as before: `arsnt mode upgrade` (or
`~/arsnt/tools/upgrade.sh`), then restart Claude Code in the workspace; the database is the same as 0.6's. New
installs get the apt package from `get.sh` (`sudo apt upgrade` from then on), `pipx install "arsnt[geo,opm]"`, or,
on Windows, `install-arsnt.ps1`.

- **Ready for visitors:** `CONTRIBUTING.md` (questions in Discussions, every change from an agreed issue, branches,
  tests, the CHANGELOG entry and the pull request's Docs line), `SECURITY.md` (report a vulnerability privately,
  through GitHub's advisories), `CODE_OF_CONDUCT.md` (the Contributor Covenant 2.1), `SUPPORT.md` (one maintainer,
  best effort, where each kind of question goes) and `ROADMAP.md` (the releases to 1.0.0 and the ideas after it).
  The issue forms now point questions and ideas to Discussions and security reports to a private advisory (no
  blank issues), the README's Get started covers apt, Windows and pipx, and `docs/assets/social-preview.png` is
  the repository's social preview. (#147)
- **ARSNT on Windows, through WSL2:** `install-arsnt.ps1`, attached to each release, turns on WSL2, installs
  Ubuntu 24.04 with a Linux user, ARSNT (the apt package, Java 17, OPM Flow) and Claude Code in it, ResInsight for
  Windows in `%LOCALAPPDATA%\Programs\ResInsight`, the workspace, and an ARSNT Start-menu entry (a terminal in the
  workspace); safe to run again, and it explains its refusals (WSL blocked by policy, virtualisation off, no
  administrator rights). In WSL, `arsnt results open` and `arsnt doctor` use ResInsight for Windows, giving it runs
  by their `\\wsl.localhost\…` path (`arsnt/wsl.py`); files are catalogued from their Windows path (`C:\Users\…`)
  as from their `/mnt/c` one, and an inbox follows linked folders, so a Windows exports folder can be linked into
  it. CI and every release run the installer in a Windows runner's WSL2, then doctor, the hello Flow run, the
  ResInsight path and a `C:\` file (`tools/windows/check_wsl.sh`); a failure refuses the release. (#141)
- **ARSNT installs with apt:** `curl -fsSL …/get.sh | bash` now adds ARSNT's signed apt repository and the OPM
  PPA and runs `apt install arsnt`, which brings ARSNT, Java 17 and OPM Flow; `sudo apt upgrade` upgrades it and
  `sudo apt remove arsnt` leaves the workspaces. The package carries its own Python under `/opt/arsnt`. **Ubuntu
  24.04 or newer is required now**: the OPM PPA no longer builds OPM Flow for 22.04. Each release attaches it with
  a flat apt repository signed with the `ARSNT_APT_KEY` secret, read from `releases/latest/download/`
  (`tools/deb/build_deb.sh`, `make_repo.sh`); a package that fails to build refuses the release. `arsnt mode` takes
  `/opt/arsnt` as the user install and upgrades it with apt. The clone install stays for development
  (`INSTALL=clone` or `CHANNEL=main`). CI installs, upgrades and removes the package in a fresh Ubuntu 24.04
  container (`tools/deb/check_apt.sh`). (#140)
- **ARSNT installs from PyPI:** the release workflow publishes the wheel and sdist to PyPI with trusted publishing
  (no token in the repository), so `pipx install "arsnt[geo,opm]"` (or `uv tool install`) installs ARSNT with no
  clone; Java 17 and OPM Flow stay system installs, and `arsnt doctor` now says how to install what's missing. The
  package holds everything it needs at runtime: the agents' skills moved into it (`arsnt/skills/`), and so did the
  launcher (`arsnt/launcher.py`; `tools/arsnt` links to it), so `arsnt mode` works from a package install. The user
  mode runs on the package: `arsnt mode user` installs it from PyPI into `~/arsnt/.venv` (or takes pipx's or uv's),
  and `arsnt mode upgrade` upgrades it with pip, pipx or uv; a user install that is still a checkout keeps
  `tools/upgrade.sh`. CI builds the wheel, installs it in a clean virtual environment and checks it there
  (`tools/check_wheel.sh`), and installs it with pipx in a fresh Ubuntu 24.04 container with Java and Flow. (#139)
- **The data management notes give Volve's deck result:** `testing/data-management.md` said Volve's deck is
  refused; it now gives the 2026-12-05 run (35 of 35, then 6 of 6 once a person accepted the initial states) and
  lists what 0.6.0 fixed for it. (#213)

## 0.6.0 (2026-12-06)

**Upgrade from 0.5:** `~/arsnt/tools/upgrade.sh` (or `arsnt mode upgrade` with modes on), then restart Claude Code in
the workspace. The database is the same as 0.5's: the three new saturation-function tables are added when it opens.

- **Volve's raw data, tested together:** `testing/volve_raw_check.py` takes Equinor's Volve extract (102 files) through
  the data manager, every type at once, and the whole study to a deck that initialises: from the raw data, and from
  Volve's deck where it stops (fluid, SCAL, contacts, two wells' types and perforations), with EDM's surveys tied to
  the OpenWorks picks in depth; a person accepts the initial state, then Flow runs it. testing/data-management.md has
  the results and what the data disagrees on. (#95)
- **A well name longer than 8 characters gets a deck name:** Norwegian wellbore names (15/9-F-12) are longer than a
  deck takes; the well modeler stopped on them. A longer name gets a deck name without its block prefix and spaces
  (F-12, F-15D), listed in the build's assumptions and recorded in the well model; the study keeps its names, and the
  history match reads the study's history under the deck names. (#209)
- **A well that produces with no perforations is said:** a well with production or injection but no perforation
  (Volve's history names 15/9-F-11 where its perforations name F-11 B) is a warning, with the perforated wellbores of
  its well beside it: the deck can't flow it. (#207)
- **Well type and phase from Volve's production data:** a well the wells table gives no type or phase (EDM's) gets
  them from the Volve workbook's WELL_TYPE, its last (OP: PRODUCER of OIL; WI: INJECTOR of WATER); a well whose type
  changed is said. A type the wells table gives is kept. (#203)
- **A horizon export holding two horizons is read:** an OpenWorks export with several horizons one after the other
  (Volve's Seabed file: the Seabed in depth, then Hod in time) is inspected with each horizon's name, domain and
  points; geo.json "horizons" takes any of them by its name, or `{"file", "horizon"}`. (#202)
- **Wells with no type load with a history:** a wells table that gives no type or phase (EDM's wellbores) loaded
  with production history no longer stops the load; the producer/injector check waits for the types. (#201)
- **EDM.XML gives wells and surveys:** a Landmark EDM export (Volve's well technical data) is read, streamed: its
  named wellbores become wells with their wellhead and KB, and their definitive actual surveys the surveys, as x, y,
  TVDSS in metres (EDM keeps feet). Casings and hole sections are counted, not used. (#192)
- **OpenWorks horizons and faults are read and filed:** horizon exports (Volve's) are filed as surfaces with their
  domain (depth or time) and CRS, fault sticks and fault polygons as faults; geo.json "horizons" takes a depth horizon
  as a surface of the geo model instead of the tops, and the build says how far it is from them. (#191)
- **OpenWorks well picks are tops:** an OpenWorks well picks export (Volve's `Well_picks_Volve_v1.dat`) is read as
  tops, TVDSS positive down; picks qualified eroded, faulted out, not logged or not reached, and second crossings, are
  left out and said. (#189)
- **OpenWorks perforations are read:** an OpenWorks perforations export (Volve's) gives the perforations; one with no
  date is open from its well's first production or injection, and a closed or squeezed interval is shut. (#190)
- **VSP data is filed under its well:** a LAS file in a VSP or checkshot folder is borehole seismic of its well, not a
  log the geo modeler needs; checkshots and VSP listings (.ASC) are filed as well data; a folder such as
  `15_9_F_15A_VSP` is well 15/9-F-15 A's. (#193)
- **Log curves are required per well:** porosity, permeability and shale volume are looked for over all of a well's
  LAS files, not file by file, so a well whose raw logs and interpretation are separate files (Volve) isn't flagged;
  a message names the well and its files. (#188)
- **The NO prefix is the same well:** 'NO 15/9-F-12' and 'NO_15/9-F-12', as Sodir and Equinor write them, are
  well 15/9-F-12 in every table, log and inbox folder; the data manager says which names it changed. (#187)
- **PHIF is porosity:** Equinor's effective porosity curve (Volve's interpreted logs) is read as porosity, as PHIE;
  the data manager and the geo modeler take the same curve names. (#186)
- **A run with undefined summary values is stored:** values Flow leaves undefined (NaN, as Volve's ROEW of regions
  with no oil) aren't stored, instead of failing the store of the whole run; a vector with none defined is named.
  `arsnt runs store N` stores a finished run whose results weren't. (#184)
- **deck_study_check passes Volve:** a deck-only compare passes when every difference left is a drop the import
  reported (EQLOPTS QUIESC and MOBILE, PRIORITY), named with the check; any other difference still fails it. A deck
  whose initial state has warnings waits for a person: the script stops (exit 3), says what to look at and accept,
  and `--after-accept` in the same workspace completes the deck tasks and runs the compares, as
  `whole_study_check.py` does. (#182)

- **PRIORITY is dropped, with a warning, when nothing uses it:** OPM Flow refuses PRIORITY as critical, though only
  GCONPRI and WELPRI use its priority formula. A deck with neither (Volve) has it dropped: it changes nothing, and
  the import report, the data manager's warnings and the deck compare name it, with its file and line. A deck that
  uses it is refused with a message, as Flow can't do prioritised group control. (#180)

- **Edit operators are applied once, and none is lost:** an array the deck edits (EQUALS, COPY, MULTIPLY, ADD,
  MINVALUE, MAXVALUE, and now MULTIREG, ADDREG, EQUALREG, COPYREG) is written with every edit applied, and its edits
  are not written again. PORV goes in EDIT (Flow refuses PORV in GRID); Volve's MULTIREG on PORV was written on top
  of its final PORV. Edits on an array OPM's field properties don't hold (Volve's MAXVALUE on TRANZ) are carried
  through as the deck has them; they were dropped. The deck compare checks PORV by value. Volve's built deck now
  initialises in Flow and matches the source deck, but for the EQLOPTS items Flow refuses (#177). (#175)

- **EQLOPTS items Flow doesn't support are dropped, with a warning:** OPM Flow refuses EQLOPTS `QUIESC`, `MOBILE`
  and `IRREVERS` (Volve has the first two), so a deck that has them can't initialise. The importer leaves them out
  and keeps the rest of EQLOPTS (`THPRES`). The import report, the data manager's warnings and the deck compare
  name each one, with its file and line: Flow starts from plain equilibration, so the initial state may differ
  slightly from Eclipse's. (#177)

- **ADDZCORN is applied to ZCORN:** OPM Flow refuses ADDZCORN, which Volve uses to add fault throws, so the importer
  adds its shifts to the deck's ZCORN, by the rules of OPM's parser, and the built deck has no ADDZCORN. Each form
  (a box, with and without its continuity to the neighbouring pillars; one corner of a cell; TOP, BOTTOM, BOTH)
  gives the cell depths and volumes OPM computes for the source deck. (#174)

- **Res models read SWFN, SGFN and SOF3:** a deck's second family of saturation functions (Volve's) becomes its res
  model's SWFN, SGFN and SOF3 tables, kept as the deck had them rather than converted to SWOF/SGOF. The validator
  checks each family's own rules (saturations increasing, kr monotonic and zero at the first row, krow and krog equal
  at the highest So) and refuses a res version holding both families; the deck builder writes back the family the
  version holds, TABDIMS counted from it. The QC report, the review views and the deck model report plot them
  (krow and krog read from SOF3 for the SWOF/SGOF-shaped curves). Older databases get the three tables on opening.
  (#169)

- **What the terminal does and what Claude adds, up front:** the README's new "Two ways to work" section and the
  User Guide's new "Terminal or Claude" section say what you prepare yourself in the terminal and what the agents do
  with Claude, step by step, and what stays the same either way (numbers only from the tools, only you approve, one
  database). Each modeler's section in the User Guide says it in one line. (#143)

- **ARSNT manages its sample data, and a new user learns on it first:** `arsnt samples list | fetch | derive |
  where | verify`. Each open data set (OPM's opm-tests decks, Sodir's PVT and SCAL reports and core photos, FORCE
  2020 logs and tops, a USGS seismic line, Volve's model) has a card: its source, licence, credit, what it holds and
  what ARSNT uses it for. `fetch` downloads from the original sources only, checked against a sha256, into
  `~/.local/share/arsnt/samples` (or `$ARSNT_SAMPLES`); `--from` takes a local copy (a USB disk; Volve's zip,
  which is downloaded by hand). ARSNT never redistributes the files. `derive` rebuilds what ARSNT made from them
  (typed workbooks, interpreted logs, well tables, the Troll West plan, Norne's history, surfaces) and checks each
  against the reference; `verify` checks everything. `arsnt study init <name> --sample troll-west` starts a guided
  study with its inbox filled, and says what comes next. The `testing/` scripts find the data there (their
  variables still override), and `tools/install.sh` fetches the decks with it; `tools/fetch_open_data.sh` now calls
  it. (#144)

- **Decks Eclipse accepts pass OPM's parser, and a refusal is a message:** reading an existing deck (`data
  from-deck`, `import deck`) tolerates records beyond a keyword's declared count and text where a keyword was
  expected, as Eclipse does, and lists each kind it met as a data warning with its file and line (Volve's `ROCK`
  and `RSVD`); any other refusal names the file and line instead of ending in a traceback. Volve now passes the
  parser (108 x 100 x 63, 203,522 active cells). (#92)

- **Decks whose cells OPM deactivates beyond ACTNUM are read:** zero pore volume, `MINPV` or `PINCH` (Volve: 386,892
  cells in ACTNUM, 203,522 active) no longer stop the deck importer. It places OPM's arrays on the grid through
  OPM's own map of its active cells, fills the cells OPM dropped (PORO 0), and keeps ACTNUM, `MINPV` and `PINCH`, so
  the built deck drops the same cells. Volve's geo and well models now rebuild from its deck. (#93)

- **Contacts may have EQUIL records for regions no cell uses:** a res model whose contacts go beyond EQLNUM's
  regions (Volve: 12 EQUIL records for EQLNUM 1..11) passes with a warning naming them, and keeps them so the built
  deck is the source's. A region EQLNUM uses without a contact, or contacts numbered with a gap, are still errors.
  (#170)

- **RSVD above the PVTO's saturated Rs is a warning:** Flow caps Rs at saturation at the cell's pressure, so a deck
  whose RSVD goes above the PVTO's highest saturated Rs runs (Volve: up to 203.8 against 156.9). The fluid validator
  now warns per EQLNUM region, naming the depths and the highest Rs, instead of refusing the model; Volve's fluid
  model rebuilds from its deck. (#168)

## 0.5.0 (2026-12-04)
- **Troubleshooting and Test Cases are published beside the guides:** the messages ARSNT gives when it refuses or
  something doesn't work move from the Developer Guide into a Troubleshooting document, and a Test Cases document
  records every real-data test case and engine scenario (process, data sources, checks, results). Both are written
  in Claude Docs and published to the wiki with each release (`tools/wiki/build_wiki.py`, the `publish-docs`
  skill, `docs/README.md`). (#136)

- **A refusal any command doesn't catch is one line:** `arsnt results open` for a deck the workspace doesn't have
  printed a Python traceback; the CLI now prints the refusal's message on one line and exits 2, for every
  command. (#133)

- **A whole study on real data, to a run:** `testing/whole_study_check.py` loads Troll West's data together (31/2-14
  PVT, 31/2-5 SCAL and contacts, FORCE logs, Sodir's tops, wellheads and an engineer's development plan) and
  takes it through the combined checks, a request round trip, an edited-file refusal, the four modelers and the
  deck builder to an initial state a person accepts, and an OPM Flow run; `testing/data-management.md` is
  finished and `testing/README.md` lists it. (#64)

- **SEG-Y files are inspected, or say why not:** segyio is now in ARSNT's geo extra (with lasio and gstools, which
  `tools/install.sh` and CI install) and `arsnt doctor` checks it. A SEG-Y file it can't read, or no segyio, is a
  data warning giving the reason, and the file is still catalogued; before, it was catalogued with no traces,
  samples or interval and nothing said. (#129)

- **A file can be tied to a well:** a file in an inbox folder named after one of the study's wells (from its
  wells, tops, logs, surveys or history; `31_2-5` or `31 2-5` for 31/2-5) is catalogued as that well's, so
  `study_files(well=…)` finds core photos, reports and other per-well files; a numbered folder that names no well
  is a warning. Only LAS files had a well before, from their header. (#128)

- **File data tested on real files:** `testing/file_data_check.py` loads a USGS SEG-Y line, Norne's EGRID and
  GRDECL, Sodir's PDF reports and core photos, and Troll West's surfaces (IRAP and ZMAP), and checks they're
  stored unchanged, catalogued, found by the geo modeler and open; `testing/data-management.md` has the
  section. 10 of 11 checks pass; the findings are #128 and #129. (#62)

- **A WAG injector's history keeps both phases:** the well history took only the injector's phase from the wells
  table, so Norne's WAG injectors lost their gas (8.68 billion Sm³). Each month's water and gas injection are now
  their own events with their phase (`well_events.inj_phase`); a month that took both is two (the continuing
  phase first, the other from mid-month, each at its volume over its days), and the deck writes each WCONINJH
  or WCONINJE with its phase. (#124)

- **Column names with units are read:** "Oil (Sm3)", "Gas [Sm3]" or "oil_sm3" match on the name alone, and the
  unit is kept with the table's source; "Month" and "Period" are dates, "Days on" and "Producing days" producing
  time (× 24 h); gas injection and producing hours have variants. A table the data manager can't place is a
  warning naming the closest kind of table and the columns it lacks, where it was only listed as not
  recognised. (#123)

- **Production history tested on real data:** `testing/history_check.py` loads Norne's per-well history (36 wells,
  1997–2006) as a plain monthly table and checks it through to the well history; `testing/data-management.md` has
  the section. 1 of 6 checks pass; the failures are #123 and #124. (#61)

- **Inclination/azimuth surveys start at the wellhead and are given in TVDSS:** minimum curvature measured TVD from
  the MD datum (the rig floor), so the trajectory lay one KB below TVDSS tops and logs (25–31 m on Troll West),
  and with no wellhead it started silently at x = 0, y = 0. The wells table's KB (KB, RKB, "KB (m)", datum
  elevation …) is now stored (`data_wells.kb`) and brings the survey to TVDSS; no start point is a required gap,
  and no KB a warning that the MD datum is taken as sea level. (#119)

- **A wellhead list is a wells table:** a table of well names with x, y is read as the wells table; type and phase
  are needed only for wells with perforations, controls or history, and there they must be PRODUCER or INJECTOR
  and OIL, WATER, GAS or LIQ (a required gap otherwise; any type but INJECTOR used to be taken as a producer).
  Wells with none of these serve their trajectories and logs only: they stay out of the well model, and a warning
  names them. (#118)

- **Well inputs tested on real data:** `testing/well_inputs_check.py` loads Troll West's six wells (wellheads and
  deviation surveys in both forms, from the FORCE 2020 LAS positions); `testing/data-management.md` has the
  section. 5 of 12 checks pass; the failures are #118 and #119. Real perforations and controls
  wait for Volve (0.6.0). (#60)

- **Without an OWC the geo build doesn't call the pore volume hydrocarbon:** with no contacts in the geo spec (or
  one set per EQLNUM), the zones' HCPV was the whole pore volume and nothing said so. It is now left out: the
  assumptions and the spoken summary give the pore volume and say there is no OWC, the review metrics carry
  `pore_volume_rm3`, and the QC's HCPV finding is n/a. (#111)

- **The geo QC measures the tops misfit at each pick:** "Surfaces honour the well tops" read the surface at the
  centre of the well's cell, so on a dipping structure it reported the dip times the offset as a misfit (+15.5 m
  on Troll West, where the surface is within 3 m of the pick). The build now keeps the grid's corner points
  (`layer_nodes.npy`) and the QC reads each surface at the pick's own x, y, bilinear between them as the
  corner-point grid is; versions built before fall back to the cell centres. (#110)

- **Tops outside the grid's area don't shape its surfaces:** the geo build used every pick in the study's tops, so
  a well in another field pulled the surfaces off (by up to 1,680 m on Troll West with Sodir's whole tops
  workbook). It now uses only picks inside the area, with a margin of 3 cells (`areal.tops_margin_cells`), names
  the wells it left out in its assumptions, and refuses a surface with no pick inside; the data manager warns
  which wells' tops lie outside. (#113)

- **Sodir's formation tops load as published:** "Well identifier" and "wellbore name" are accepted as the well
  column, and a tops Z that is negative throughout is read as an elevation (TVDSS positive down, tvd = −Z), with a
  warning that says so; a Z with both signs is a required gap. A TVDSS column is taken as given. (#109)

- **Geo inputs tested on real data:** `testing/geo_inputs_check.py` loads Troll West's six wells from the FORCE
  2020 LAS files and Sodir's formation tops, as delivered and interpreted by hand, through to the geo model;
  `testing/data-management.md` has the section. 11 of 14 checks pass; the three failures are #109, #110 and
  #111. (#59)

- **Contacts per EQLNUM from the study data:** `contacts` in `geo.json` can be a list with one set per
  equilibration region (`eqlnum`, else numbered in order); a list used to crash the data loader. `data_contacts`
  keeps the EQLNUM (existing databases keep their set as EQLNUM 1), the contacts read back per region, and the
  res modeler builds EQUIL per EQLNUM from them. A region without its datum depth or pressure, or EQLNUMs that
  don't run 1..n, are required gaps. With several regions the geo volume summary leaves out the HCPV, and the
  OWC-against-logs check is skipped (which region a well is in isn't known there). (#102)

- **Contacts are read back:** `study_data_rows` (and `arsnt data show <study> contacts`) has a `contacts` dataset:
  datum depth and pressure, OWC and GOC as stored, with their source. `study_data` names the geo spec they came
  from as their source, and gives their values, where it gave only a count. (#98)

- **A SCAL table the res validator would refuse is not ready:** a measured SGOF (or SWOF) whose oil kr stops above
  0, the lab having stopped before residual oil, was only a recommended gap, so the data manager said res was ready
  and the build then failed. That gap is now required and asks for the end point (kro 0 at Sg = 1 − Swc − Sorg, or
  Sw = 1 − Sorw) or a Corey rock type; so are a first krw or krg that isn't 0, an SGOF not starting at Sg 0, and kr
  going the wrong way. (#100)

- **A blank capillary pressure in the SCAL workbook is said:** the reader filled a blank Pcow or Pcog with 0 and
  nothing said so, though 0 means no capillary transition zone. A blank Pc is now a recommended gap ("Pcog not
  given; 0, no capillary transition", or how many rows are blank) and an assumption of the res model; an explicit
  0 is neither. (#99)

- **Corey rock types with Sgc, Sorg or Sorw of 0 build:** the Corey SGOF and SWOF added their fixed rows (Sg 0;
  Sg 1 − Swc; Sw 1) even where the curve already had that point, so a rock type with Sgc = 0 (gas mobile from the
  first step), Sorg = 0 or Sorw = 0 crashed the res build on a duplicate saturation. The fixed row is now added only
  where the curve has no point, and at a shared end point the Corey values (krg_max, krw_max) stay. (#101)
- **`--json` prints the JSON alone:** `arsnt data from-deck`, `data from-study`, `data check` / `load`, `deck
  compare` and `hello` printed their text summary before the JSON, so the output didn't parse. With `--json` they
  now print only the JSON (the summary is its `spoken_summary`); `hello` reports its progress on stderr. (#91)
- **Data management on real data, SCAL and contacts:** `testing/scal_contacts_check.py` takes SCAL workbooks typed
  from Sodir's 31/2-5 core analysis (measured tables, and Corey parameters fitted to them) and Norne's contacts
  through the data manager to the res model. 27 of 37 checks pass; what fails is filed: contacts read back (#98),
  blank Pc (#99), an SGOF ending before kro 0 (#100), Corey with Sgc 0 (#101), contacts per EQLNUM (#102). The
  scenario is in `testing/data-management.md`. (#58)
- **A study read from a deck takes the deck's period:** after `arsnt data from-deck` or `data from-study`, the
  study's start and end dates are the deck's, in both the studies table and `study.json` (an end date replaces the
  init's `years`), an event records the period it had, and `study_data`'s deck dataset reports them. Before, the
  study kept the period given at `study init`. Built decks were already right. (#90)
- **Data management on real data, decks:** `testing/deck_study_check.py` takes SPE9 and Norne through `data
  from-deck` and `data from-study`: stored, read back, the four models rebuilt and the source deck found again by
  `study compare`, and `from-study` stopping on a changed source file. 66 of 74 checks pass; the study's period isn't
  read back after loading (#90). Volve's reservoir model (`VOLVE_DECK`) is refused: by the parser (#92), then
  because MINPV and PINCH deactivate cells (#93), both for 0.6.0. The scenario is in `testing/data-management.md`.
  (#63)
- **The test suite in about 1½ minutes instead of 2½:** tests that build a model but don't read its QC report get a
  stand-in for the QC notebook (`tests/qc_stand_in.py`): the same files (notebook, HTML report, `qc_summary.json`)
  without starting a kernel. QC notebooks took 39% of the suite's time (109 runs in 60 tests). Tests that read a
  report, and the QC notebook tests of every kind, are marked `qc` and run it for real (23 tests); `pytest --real-qc`
  runs every notebook for real, and so does CI's weekly run, which now runs everything, the end-to-end study
  included. In the tests, history matching runs 2 cases at a time with 1 Flow thread each, so it doesn't
  oversubscribe the CPUs the parallel suite already uses. (#88)
- **CI: OPM Flow from OPM's Docker image, and no tests for docs-only changes:** the `tests` workflow takes OPM Flow
  from OPM's own Docker image (`openporousmedia/opmreleases`, the release pinned in
  `.github/scripts/opm-flow-from-docker.sh`), copying `flow` and the libraries the runner lacks, in about 50 s. It
  no longer depends on Launchpad, whose outage failed every run on 2026-12-03; the OPM PPA is the fallback if
  Docker Hub fails. Java 17 comes from `actions/setup-java`. A pull request that changes only docs (`docs/`,
  top-level Markdown, `testing/*.md`, `LICENSE`, the issue and pull request templates) passes its `pytest` check in
  seconds without installing anything; the job still runs, as the ruleset requires that check. Code, tests, skills,
  scripts and workflows run the full suite, and so do `main`, the weekly run and runs by hand. (#85)
- **The fluid modeler tunes Bo and Rs:** when the DL Bo or Rs misses its tolerance after the Psat tuning, the
  EOS is regressed to the DL (Bo, Rs, oil density) and Psat together: the C1–plus kij, the plus fraction's molar mass
  and the pseudo-components' critical temperature and pressure (multipliers within bounds, kept in the fluid's spec
  and used by every simulation and table). The oil viscosity is tuned after it, on the regressed fluid. The
  assumptions list each parameter before and after and the errors; a miss left still needs the user's decision. On
  the 15/12-4 report every check is now within tolerance (Bo −1.4%, Rs +2.4%, viscosity +5.5%), with no miss to
  accept. A fluid that already matches is unchanged. The regression stops as soon as everything is within tolerance,
  or when it stops improving (about 10 s on 15/12-4, a few seconds on data no fluid can match).
  `--no-eos-regression` (`arsnt fluid build`, `arsnt study build fluid`) keeps the EOS as characterised and tuned to
  Psat: Bo and Rs are then only checked, as before. (#84)
- **The DL Rs is counted as PVT labs count it:** the fluid modeler's differential liberation now counts the gas
  liberated at each stage as labs do, every mole of it as ideal gas at standard conditions, including what would
  condense there ("liquid dropout included"). Before, only what was still gas at standard conditions counted, which
  undercounts the rich gas of the last stages, so the Rs check compared two different quantities. Two lab reports'
  own numbers give their Rs this way to 0.3–0.4% (Sodir 15/12-4, 31/2-14). The model's DL also gives each stage's
  liberated gas molecular weight, and the assumptions say which Rs is compared. The black-oil Rs (PVTO, through the
  separator) is unchanged. (#82)
- **The fluid modeler tunes the oil viscosity:** when a lab report's oil viscosity misses its tolerance with NeqSim's
  default model (and there are 5 or more points), the five coefficients of the LBC viscosity model are regressed to
  it. The model uses them for every oil viscosity (the lab comparison and the PVTO table), the gas keeps the default,
  and the assumptions list the coefficients and the error before and after. On the 15/12-4 report the viscosity error
  goes from +52% to +5.7%. Bo and Rs are still checked, not tuned. Also, the lab's first DL point is now compared even
  when it lies just above the tuned Psat (it was left out). `scipy` is now a declared dependency. (#73)
- **The test suite runs in about 2 minutes locally instead of 12, 6½ on CI instead of 11:** `pytest` now runs the tests in parallel
  (pytest-xdist, in the `dev` extra: one worker per CPU, at most 8; `-n 0` for one process), and the hello models
  and deck that many tests start from are built once per run and copied for each test
  (`tests/hello_template.py`), instead of being built again for each one. Locally the full run went from 11 min 51 s
  to 2 min 7 s, and CI's tests from 10 min 53 s to 6 min 34 s (4 CPUs); no test was dropped. Reinstall the dev extra (`pip install -e ".[dev]"`) to get pytest-xdist. (#79)
- **A blank salinity is said, not stored as 0:** a PVT workbook whose `salinity_ppm` is blank now gets a warning
  gap ("salinity not given; PVTW at 0 ppm (fresh water)"), listed in the model's assumptions, and the data manager
  stores no salinity instead of 0. An explicit 0 is still fresh water with no gap. The template says "blank if
  unknown" instead of "0 if unknown". (#72)
- **Volume shift reaches Bo:** with the Peneloux volume shift on (the default), the fluid modeler now computes
  every volume with it, as NeqSim's densities already were: Bo (DL, separator and PVTO), Rs, Bg and the CCE
  relative volume. Before, they were computed without it, so turning the shift on or off changed the densities but
  not Bo, and Bo and the densities didn't agree. Fluid models built with the shift on get somewhat higher Bo
  (about 2% on the demo oil). (#71)
- **`arsnt study build fluid` takes the user's decisions:** `--accept-tolerance-miss` (after `needs_decision`)
  and `--allow-default-stages` (a report with no separator stages; the missing stages no longer stop the build as
  "not ready"), and the EOS options `--eos`, `--volume-shift/--no-volume-shift` and `--pseudo-components`, as
  `arsnt fluid build` has them. A study's fluid model can now be finished from the database once the user accepts.
  The options are refused for other builds and for a study read from a deck. (#70)
- **Data management on real data:** a new testing scenario, `testing/data-management.md`, takes each data type
  from real open data through the data manager to its modeler. First, a PVT lab report: Sodir's 15/12-4 FMT 4B
  report, typed into the template as the lab wrote it, is stored, read back by `fluid_sample` and consumed by the
  fluid modeler. The scenario records what was typed by hand, the EOS's misses on this oil and what they showed. (#57)
- **PVT lab reports as labs write them:** the template's Composition sheet now takes single carbon numbers (`C7`,
  `C8`, `C9` ... `C29`), each with its MW and SG, and a plus fraction at any carbon number (`C7+` ... `C30+`, e.g.
  `C10+`), as most lab reports give them. A single carbon number whose MW or SG the report doesn't give takes the
  generalized value (Katz-Firoozabadi): each one is a warning gap and is listed in the model's assumptions. The plus
  fraction still needs the lab's MW and SG. A new Info field, `pressure_reference` (`absolute`, the default, or
  `gauge`), converts a report's barg to bar absolute: 1.01325 bar is added to every pressure in the workbook, and
  this is recorded too. The data manager loads the rows as the lab gave them, nothing filled in, and `fluid_sample`
  returns them as `scn_fractions`. NeqSim gets them as TBP fractions ahead of the plus fraction. Older workbooks
  with C7+ read as before. (#68)
- **Every pull request closes an issue, and main only changes through pull requests:** a new `pr-issue` workflow's
  `issue` check fails a pull request that closes no issue in this repository (`Closes #n` in its description, or an
  issue linked in its Development box). Release pull requests (`release/X.Y.Z`) are exempt; they close a milestone.
  A small fix gets a short issue too. `main` is protected by the "Main Branch Protection" ruleset, with no bypass:
  no direct push, force push or deletion, and a pull request merges only with the `issue` and `pytest` checks passing
  and its branch up to date. `CLAUDE.md`, the `issue` skill, the pull request template and `docs/releasing.md` say
  so. (#66)
- **Tests in GitHub Actions:** a new `tests` workflow runs the suite on every pull request and every push to `main`.
  It runs on Ubuntu with Java 17 and OPM Flow from the OPM packages, installed as `tools/install.sh` does, so the
  tests that need `flow` run instead of skipping. The pull request shows the result before merging. The slow
  end-to-end study (`pytest -m e2e`) runs weekly, and any suite (`unit`, `e2e`, `all`) can be run by hand from the
  Actions tab. The README has the workflow's badge.
- **Issues:** bugs, features and ideas agreed in a Claude session become GitHub issues, and the work follows from
  them. The new `issue` skill drafts an issue in the chat and publishes it only on your go-ahead. "Work on 57" reads
  the issue and its comments, then branches `fix/57-…` or `feat/57-…`. The pull request says `Closes #57`, and the
  CHANGELOG entry ends with `(#57)`. **Milestones are releases:** an issue goes in the milestone named by the version
  it's planned for (`0.5.0`). `tools/release.sh prepare` and `tag` refuse a version whose milestone has open issues
  (`tools/release.sh milestone-check X.Y.Z`). The release workflow checks it too, links the milestone in the release
  notes and closes it. New issue templates for bugs, features and ideas, with an `idea` label for parked ideas, and a
  `Closes #` line in the pull request template. The rules are in `CLAUDE.md`, and the steps in `docs/releasing.md`.
- **Docs published with every release:** a release now requires its documentation. `tools/release.sh wiki-check`
  (run by `tag` and by the release workflow before anything is released) refuses a `docs/wiki/` built for another
  version, and the workflow's `wiki` job publishes it with the release. Building it is quicker: `build_wiki.py`
  records where each picture came from (`docs/wiki/.sources.json`) and reuses the unchanged ones, so a release
  fetches only new or changed pictures. The `publish-docs` skill first checks the guides are ready (unaccepted
  suggestions, open comments, CHANGELOG entries the guides don't cover). A repo `CLAUDE.md` asks Claude sessions to
  update the guides as suggestions with each change, and the pull request template has a **Docs** line.
- **README:** the User Guide and Developer Guide links point to the [wiki](https://github.com/agugun/arsnt/wiki),
  the published documentation; `docs/README.md` says so and keeps the Claude Docs links as the working copies.
- **Documentation in the GitHub wiki, at each release:** the guides stay in Claude Docs (where they are written);
  the `publish-docs` skill exports them into wiki pages in `docs/wiki/` (`tools/wiki/build_wiki.py`: a page per
  section, Home, sidebar, the diagrams and pictures as images), and the release workflow's new `wiki` job
  publishes the tag's `docs/wiki/` to the wiki (`tools/wiki/publish_wiki.sh`). A `wiki` workflow publishes again by
  hand. `tools/release.sh tag` refuses a `docs/wiki/` built for another version (`SKIP_WIKI=1`). Steps in
  `docs/releasing.md`.
- **Docs:** the Architecture doc is now the **Developer Guide**: architecture and internals plus a new Development
  section (setup and user/dev modes, testing, releases, conventions) and the IT side (installation details for
  releases and clones, monitoring, backup, troubleshooting). The **User Guide** is for the reservoir engineer:
  installing from a release, upgrading, checking the install, using it from the terminal and in Claude. Both use the
  `arsnt` names. `docs/README.md` links them. The published documentation is these two guides: the Business
  Requirements and Test Design docs are no longer linked, and their requirement and test-case IDs are gone from the
  Developer Guide ("Requirements alignment" became "Design safeguards").
- **License:** ARSNT is licensed under the GNU GPL v3.0 or later (`LICENSE`), the same terms as OPM; `pyproject.toml`
  declares it (`license = "GPL-3.0-or-later"`), and the wheel carries the license file.
- **README:** a short introduction around the objective (the reservoir simulation workflow on free and open-source
  software and custom logic, with agentic AI as integrator and orchestrator; the Developer and User Guides say the same), what ARSNT is for, what it does, how it works, getting started, where the
  documentation is); the details moved to the two guides.
- **Release flow:** pull requests write their CHANGELOG entry under `## Unreleased`; `tools/release.sh prepare X.Y.Z`
  turns it into the release's section and sets the version, so nothing is bumped or opened on `main` after a release
  ([docs/releasing.md](docs/releasing.md), "The cycle"). `tools/release.sh tag` before the release pull request is
  merged now says so.

## 0.4.0 (2026-12-02)

**Upgrade from 0.3:** `~/arsnt/tools/upgrade.sh` (or `arsnt mode upgrade` with modes on), then restart Claude Code in
the workspace. The database is the same as 0.3's: no fresh database this time. The upgrade moves the workspace to the
new names below; `opmagent` keeps working for now.

**Renamed: `opmagent` is `arsnt`.** The command, the Python package (`import arsnt`), the MCP server commands
(`arsnt-data`, `arsnt-pvt`, `arsnt-sim`, `arsnt-hm`), the workspace config (`arsnt.toml`), the settings folder
(`~/.config/arsnt`), the data folder (`~/.local/share/arsnt`) and the variables (`ARSNT_CONFIG`, `ARSNT_REVIEWER`,
`ARSNT_SLOW`). The MCP server names (`opm-data-*`, `opm-pvt`, ...) and the database stay. Upgrading keeps working:
`opmagent` stays as an alias (with a note) for now, the old config file, settings folder and variables are read after
the new ones, and `arsnt workspace update` moves a workspace over (`opmagent.toml` becomes `arsnt.toml`, the old name
a link to it; the servers and the Claude Code permissions to `arsnt`). `tools/install.sh` removes the old package
from the venv and moves the data folder (a link left at the old name). The `$OPWS` marker lines in `~/.bashrc` keep
their old text, which a 0.3 install still needs.

- **User and developer modes:** `arsnt mode user` and `arsnt mode dev` switch between the latest release (`~/arsnt`,
  its own workspace) and your development clone (its own workspace): the active install, the current workspace and
  `$OPWS` move together, and each workspace's MCP servers keep running its own install and database. `arsnt mode
  upgrade` moves the user install to the newest release from either mode; `arsnt mode sync` refreshes the dev
  install and workspace from the working tree; `arsnt mode` shows both. `arsnt` on PATH is a standalone launcher
  (`tools/arsnt`, copied to `~/.local/bin/arsnt` by `tools/install.sh`): it runs the install of the workspace you
  are in, else the active mode's, and handles `arsnt mode` itself, so it works whichever version is on (a 0.3
  release runs as `opmagent`). Guards: `tools/upgrade.sh` skips a workspace that runs the other install, and
  `arsnt workspace update` says when it moves a workspace to another install.
- **Release workflow on Node 24:** `actions/checkout@v7` and `actions/setup-python@v7` (the v4 and v5 ran on the
  deprecated Node 20).

## 0.3.0 (2026-12-02)

The reservoir-engineering model: a fourth model kind, `res`, with its own agent, review and approval.

**Upgrade: a fresh database.** SCAL, rock compressibility, contacts and the region arrays moved from the geo model
to the res model, and SQLite can't change the existing tables in place. `opmagent` refuses a 0.2 database and says
so; move it aside and run `opmagent init-db` (or `opmagent setup <workspace>`), then rebuild the studies.
No approvals are carried over. Design: [docs/design/res-model.md](docs/design/res-model.md).

- **Releases:** installs follow releases, not `main`. `tools/get.sh` (attached to every GitHub release:
  `curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | bash`) clones the latest `vX.Y.Z`
  release and installs it; `CHANNEL=main` follows the main branch instead, for early adoption. `tools/upgrade.sh`
  moves a clone to the newest release of its channel (or `CHANNEL=…`, `VERSION=…`), reinstalls and updates the
  workspace. `opmagent --version` says the channel (`0.3.0 (release v0.3.0)`, `(main, 4 commits after v0.3.0, …)`).
  Making one: `tools/release.sh prepare|tag`, and a workflow that publishes the GitHub release for each tag
  ([docs/releasing.md](docs/releasing.md)). The version lives only in `opmagent/__init__.py`.
- **Repository renamed to ARSNT** (A Reservoir Simulation ageNT): `github.com/agugun/arsnt`; the old
  `axscnt-agents` URL redirects, and the package and command stay `opmagent`.
- **`opmagent workspace create|update`:** the workspace in one command (setup, options, the default workspace link,
  doctor, hello; `update` after a `git pull`, by default on the current workspace). `switch <folder>` makes another
  workspace current (the default link and `$OPWS`); `show` says which one is; `list` lists the known workspaces
  (`~/.config/opmagent/workspaces.json`); `remove` forgets one, and with `--delete` deletes its folder after you
  type its name (never the current one). `tools/create_workspace.sh` now calls it, its variables mapped to the
  flags. Both write `$OPWS` and its folder variables (`$OPWS_INBOX`, `$OPWS_STUDIES`, `$OPWS_QC`, `$OPWS_RUNS`,
  `$OPWS_DECKS`) to the shell's startup file, between marker lines.
- **QC notebook kernels talk over IPC:** on Linux and macOS they use Unix sockets in a private temporary folder
  (removed after each run), not TCP on localhost. So no ports, and no more "Kernel is running over TCP without
  encryption" warning on every build. Windows keeps TCP. Also: the kernel's working folder is made before it starts
  (a missing one hung nbclient's cleanup).
- **Approve and reject in the review workbench** (design decision 1): a decision box in `opmagent geo|res|well
  review`, with these safeguards:
  - only on a workbench started from a terminal (one an agent starts shows the commands);
  - the model name and version typed to confirm;
  - approval blocked while a "change" comment on the version is open;
  - a reason needed to reject.

  It goes through the reviewer profile, audited, as in the terminal.
- **Review scenario covers res and well:** `testing/geo_review_loop.sh` now also runs a res loop and a well review
  against their own workbenches (47 checks in all, about 50 s). Found on the way: `opmagent res build --from-proposal`
  still required `--name`, so it couldn't run from the CLI.
- **Review workbench, phase 4: res and well**
  ([docs/design/geo-review.md](docs/design/geo-review.md)):
  - **Commands:** `opmagent res review` and `opmagent well review` open the same workbench as geo.
  - **Res:** gets everything geo has. Views: kr and pc curves, region maps, contacts, a contact section, aquifers.
    Anchors: SATNUM curves, EQLNUM contacts, cells, aquifers. Threads, `preview_res_change` (no Flow run) and
    `propose_res_change`; `res build --from-proposal` and `study build res --from-proposal`; What-if knobs for the
    contacts, Corey SCAL and rock compressibility.
  - **Well:** reviewed only. Plan, well paths, perforated cells, history, cumulative and schedule, with anchored
    comments, threads and the live session. Its changes are data edits, so no proposals.
  - **Tools:** kind-neutral `get_proposal`, `decide_proposal`, `request_change` and `preview_change`.
  - **Database:** proposals and previews tables rebuilt in place for res.
  - **Spec diffs:** read per item (`scal.2.nw`).
 ([docs/design/geo-review.md](docs/design/geo-review.md)):
  - **What-if previews:** `preview_geo_change` and the What-if tab run a scratch build of a spec change on the
    version's own data, compared with it (numbers, QC findings, difference maps). The build takes seconds, and no
    version is made. Grids are kept `[geo_review] preview_keep_days`.
  - **Proposals:** an agent's proposal can carry its preview. Your own previewed change becomes a proposal accepted
    at once (`request_geo_change`, "Ask the agent to build this"), which the agent builds.
  - **Models without a QC payload** (from a deck) open in the workbench on cell indices.
  - **Diff numbers:** the version diff also gives every property's mean, and ignores kriging noise.
  - **Database:** new table `review_previews`.
- **Geo review workbench, phase 2** ([docs/design/geo-review.md](docs/design/geo-review.md)):
  - **Threads:** each review comment has a thread (`review_messages`, append-only). The modeler replies with views
    (`reply_review`); writing in an answered thread reopens it.
  - **Proposals:** the agent proposes spec changes (`propose_geo_change`, a merge patch; table `model_proposals`).
    You accept or reject them in the workbench or with `opmagent review proposal`. Only an accepted one is built:
    `opmagent geo build --from-proposal <id>` or `opmagent study build geo <study> --from-proposal <id>`.
  - **Version diff:** `review_diff` and the Diff tab show spec, numbers, QC findings and difference maps by layer
    or zone mean.
  - **Live review session:** `await_review_activity` lets the agent wait for you, shown as "listening" in the
    workbench, where you can end the session.
  - **CLI and status:** `opmagent review thread <id> [--reply]`. `study_status` says which comments wait on the
    modeler.
  - **Testing:** new scenario `testing/geo_review_loop.sh`.
  - **Database:** new tables are added in place (`review_messages`, `model_proposals`, `review_sessions`).
- **Geo review workbench, phase 1** ([docs/design/geo-review.md](docs/design/geo-review.md)): `opmagent geo review
  <version>` serves a local web app (127.0.0.1, a session token for writes) to look at a geo version (surfaces, any
  layer map, sections through a well or a cell, well tracks, at-wells, distributions, QC findings) and pin comments
  on a well, cell, layer, top or QC finding. The comment keeps its anchor and the view it was made on in
  `review_feedback.item` (JSON; free-text items still read). The geo agent reads them with `review_context` and
  `render_review_view` (values at the anchor, what the view shows). `opmagent setup` asks before an agent starts the
  workbench. `plotly>=5.22`.
- **History matching fixes found while capturing the user guide**: a proposal's case no longer takes the base
  run's results when the deck has a run of its own (`hm propose` reported the base misfit, not the proposal's);
  job progress lines give the case number `hm cases` shows, not the row id; the HM report's well plots say in how
  many months a quantity was given to Flow (a well that switches between ORAT and RESV), not "honoured" for all;
  `hm targets` lists the layers when the grid has no zones (an imported deck).
- **History matching, phase 4 (Norne)**: `testing/hm_norne.py` and `testing/history-match-norne.md` import,
  rebuild and run Norne, give its misfit against its own 1997-2006 history, and run a sensitivity on PERMX per
  formation and four faults. Controls are now judged month by month (wells switch between ORAT and RESV). A
  parameter is refused when the deck's own passthrough rewrites its keyword (Norne's PERMZ comes from PERMX).
  Variants keep only their summary unless `[hm] keep_grid_output`. A free-disk check (`[hm] min_free_disk_mb`)
  runs before each case, and the next job retries a failed case.
- **History matching, phase 3**: the search (`hm_optimise`, bounded least squares with a parallel
  finite-difference Jacobian, restartable), match proposals (`hm_propose`: values rounded to what a modeler types,
  run as their own case, changes per owner, flags), the engineer's review (`opmagent review hm show / accept /
  reject`, which raises the requests to the modelers) and the confirmation (`hm_confirm`: the rebuilt deck's run
  equals the proposal). New optional study task `match` (history matcher): it completes only with a confirmed
  proposal, or skipped without history. Table `hm_proposals`; older databases get `study_tasks` and
  `study_requests` rebuilt to allow `match`.
- **History matching, phase 2**: setups with parameters (PERMX / PERMZ / PORO multipliers by zone or layer,
  MULTFLT, Corey parameters per SATNUM, aquifer volume and PI), checked against the deck's models
  (`hm_targets`). Variant decks render the approved deck with the values applied in memory; they write no model,
  deck or run. Variants run in Flow in parallel within `[hm]` capacity, after a memory check. The base case and
  the sensitivity (tornado) are background jobs that can be stopped and restarted; no case runs twice. New tables
  `hm_*`, new HM server tools, `opmagent hm targets / setup / base / sensitivity / status / stop / cases / case /
  match-report`, the `history-matcher` agent (`hm` profile) and skill.
- Fix: Corey SWOF/SGOF with non-integer exponents (e.g. 1.5) no longer produce complex numbers at the end point.
- **History matching, phase 1** ([docs/design/history-match.md](docs/design/history-match.md)): a read-only
  `opmagent-hm` MCP server and `opmagent hm observations / misfit / report`. Misfit of a finished run per well and
  quantity against the study's measured production (`data_production`), the deck's history (`WOPRH` ...) or another
  run; quantities the history control honours are reported but not counted. The HM report notebook plots observed
  against simulated per well, field cumulatives and misfit per well. Decks now also write `WGPR`, `WGIR` and the
  `W*H` history vectors.
- **Res model** (`res_models`, `res_model_versions`, `res_properties`; `swof`, `sgof`, `rock`, `contacts`,
  `aquifers`, `aquifer_connections` now belong to it): the dynamic half of the reservoir model, defined on one geo
  version (`geo_version_id`, required). Region arrays SATNUM, EQLNUM, FIPNUM, ROCKNUM and SWATINIT moved with it;
  PVTNUM stays in geo. The lifecycle triggers, approval gate and review feedback work for `res` like the others.
- **Geo model** is the static model: grid, cell properties, PVTNUM, faults. The geo pipeline no longer writes SCAL,
  rock or contacts (`contacts` in the geo spec is optional, for the HCPV in its summary only); its QC notebook drops
  the contacts and SCAL checks.
- **Res modeler** agent (`res` profile, which also reads geo models) and `res-modeler` skill.
  `opmagent res build --spec --geo-version --name`, `opmagent study build res`: Corey per rock type or measured
  tables, rock, contacts per EQLNUM, region arrays by geo zone or layer range. Validator: region arrays against the
  geo grid, SWOF/SGOF rules per SATNUM, contacts per EQLNUM, aquifer connections. Static QC page for now.
- **Decks take four approved models**: `decks.res_version_id`; a trigger checks it is approved, has the deck's unit
  system and is defined on the deck's geo version. The deck builder merges geo and res (`render.combine`).
- **Studies**: chain `data -> fluid, geo -> res (after geo), well -> deck -> run -> view`; model name `<study>_Res`.
  Contacts are the res modeler's input: their data issues and the contacts-vs-SW-log check are reported for `res`.
- **Reverse process and importer** produce four models; the deck comparison compares the res tables too. SPE1,
  SPE9 and Norne (reverse study and importer round trip) pass unchanged. `hello` builds four demo models.
- The well QC notebook takes the contacts from the res model on its geo version.
- **`opmagent doctor` shows each agent's condition** (`opmagent/doctor.py`): installed, skill current, its MCP
  servers in `.mcp.json` and approved by Claude Code (`--deep`: started over stdio, tools listed), its profile,
  last activity and failed writes (`audit_log`), and its work (study tasks, open requests, models waiting for
  review, runs, runs whose process is gone). Fails if the reviewer server is in the agents' workspace.
  `-v`, `--json`, `--workspace`. The `opm-doctor` skill runs it from Claude Code (`/opm-doctor`, or "how are the
  agents?") and reports what needs attention with the fix.
- **Static view of a geo model in ResInsight** (`opmagent/geo/static_view.py`): the static model as a deck (the shared
  GRID section renderer, placeholder PROPS/SOLUTION so OPM loads it, the res model's region arrays and SWATINIT when
  one exists on that geo, a deck-sourced study's GRID passthrough) made into EGRID + INIT by an OPM Flow dry run.
  Made after every geo build (never fails the build), for drafts too; `opmagent results open --geo <id>`,
  `opmagent geo view <id>`, MCP `static_view` (geo, view, reviewer profiles); `study view` shows it. SPE9 and Norne
  static views match their own decks' INIT (PORV, PERMX, TRANX/Y/Z, FIPNUM) exactly. Not registered as a deck.
  A res build remakes its geo's static view with the region arrays; `results open --geo` remakes it when the res
  model changed. Testing scenario `testing/geo-static-view.md` (+ `geo_static_view.sh`, `geo_static_check.py`):
  raw data, SPE9 and Norne, compared with each deck's own INIT, then opened in ResInsight.
- **Initialisation view of a deck** (`opmagent/deck/init_view.py`): the dynamic model at time zero. The deck is
  copied with one 1e-4 day step and no wells (SUMMARY: FOIP, FGIP, FWIP, FPR and their region vectors) and run in
  OPM Flow; report step 0 is the initial state for ResInsight. Made after every deck build (never fails it); fluids in
  place per field and FIPNUM region, initial pressure range, hydrocarbon pore-volume fraction, and checks against the
  res model's contacts per EQLNUM (cells below the OWC at the table's maximum Sw, n/a with capillary pressure at
  maximum Sw; no free gas below the GOC). `opmagent deck init`, `results open --deck <id> --init`, MCP `init_view`
  (deck, run, view, reviewer); `study view` lists it. Testing scenario `testing/init-view.md` (+ `init_view.sh`,
  `init_view_check.py`): hello, then SPE9 and Norne rebuilt through studies, whose initial state equals their own
  decks' (Norne: all 16 regions).
- **Open test decks in `~/.local/share/opmagent/open-data`** (`$XDG_DATA_HOME/opmagent/open-data`), the standard place
  for per-user application data, instead of `~/opmagent/open-data`: `tools/fetch_open_data.sh`, `tools/install.sh`,
  the testing scripts and the docs. To move an existing checkout: `mkdir -p ~/.local/share/opmagent &&
  mv ~/opmagent/open-data ~/.local/share/opmagent/` (the tests keep reading `OPM_TESTS_DIR`).
- **The initialisation gate**: a deck runs in full only after a person accepts its initial state (the
  initialisation view): `opmagent review accept-init <deck>` / `reject-init <deck> --to res --comment ...`, typed at
  a terminal, or the reviewer server's `accept_init_view` / `reject_init_view`. Recorded in `init_reviews`
  (append-only, new table) with the view it was made on; a rejection is also filed as review feedback on the model
  named. With `[study] auto_approve` it is accepted automatically only when every check passes or is n/a.
  `run_simulation`, `opmagent run` and `opmagent study run` refuse a deck not accepted (`INIT_NOT_ACCEPTED`); a
  study's deck task completes only after it; import round trips are exempt. Hello stops at it too
  (`approve-hello` again accepts it) and reuses its deck. `opmagent review list`, `opmagent doctor` and
  `init_view` show the decision.
- **Fix: QC notebook kernels are shut down.** Each QC notebook run left its Jupyter kernel running (about 200 MB):
  nbclient doesn't stop a kernel manager it is given. A long session (the MCP data server, or the test suite, which
  runs over a hundred notebooks) ran the machine out of memory. The runner now shuts the kernel down after every
  run, passed or failed; a test checks no kernel is left.
- **Imported aquifers**: the deck importer (and a study from a deck) maps `AQUFETP`, `AQUCT` and `AQUANCON` into the
  res model's `aquifers` / `aquifer_connections` (deck units), and `AQUDIMS` is regenerated. A deck with any other
  aquifer form (`AQUFET`, `AQUNUM`/`AQUCON`, `AQUTAB`, salinity or temperature items, internal connections) keeps
  all its aquifer keywords as passthrough; the coverage report gives the reason (`aquifer_passthrough`). The hello
  aquifer deck round-trips with the aquifers mapped.
- **Res QC notebook** (`res_qc.ipynb`, `res_qc_lib`): every res build runs it on the geo version's static view
  made with the version's regions (Flow's PORV, DEPTH and region arrays). Checks: SCAL end points, mobile oil window,
  kro at connate water SWOF vs SGOF, SGOF within 1 - Swc, Pcow; SATNUM/EQLNUM values against tables, unused tables,
  pore volume per FIPNUM; datum and contacts against the cells' faces; rock compressibility; aquifer connections on
  active cells and aquifer size against the reservoir. `opmagent res qc / investigate / run-notebook`, and the
  notebook tools on the res profile. The static page stays for `[qc] report = "html"`. The static view is now made
  before the QC step.
- **Analytical aquifers** in the res model: `"aquifers"` in the res spec (or geo.json in a study), Fetkovich or
  Carter-Tracy, connected to grid faces (a face alone = that edge of the grid; `i`, `j`, `layers` or `zone`
  narrow it; datum defaults to the OWC, initial pressure to equilibrium). Written to `aquifers` /
  `aquifer_connections`, checked (every aquifer connected, ids 1..n, built-in influence table, datum not above
  the grid), shown on the res QC page, and rendered: `AQUDIMS`, `AQUFETP`, `AQUCT`, `AQUANCON`, and the summary
  `AAQR`, `AAQT`, `AAQP` per aquifer. Imported decks' aquifers stay passthrough.
- **SCAL workbook** (`opmagent res template [--example]`): Info, RockTypes (per SATNUM: Corey parameters or
  `tables`, with the source), SWOF, SGOF. The data manager recognises it in a study's inbox (its RockTypes sheet),
  files it in `data/scal/` and loads it into `data_scal` (new table); the res modeler takes its rock types in
  preference to geo.json's `scal`. `opmagent res build --scal <workbook>` uses one directly. The reader stops on
  required gaps (unit system, SATNUM 1..n, increasing saturation, kr in 0-1, Swc + Sorw < 1, missing tables).
- **`opmagent doctor`** says how to undo servers declined in Claude Code ("don't use" at its first start), which
  `/mcp` can't turn back on.
- **`tools/install_resinsight.sh`**: the latest ResInsight release from GitHub (the el8 build, self-contained) into
  `~/.local/opt/ResInsight`, or `/opt/ResInsight` and `/usr/local/bin/resinsight` with `SYSTEM=1`; a downloaded
  archive, `VERSION=`, `BUILD=ubuntu`, `FORCE=1` (the old install kept as `.old`). `tools/install.sh` runs it when
  ResInsight isn't found (`SKIP_RESINSIGHT=1`).
- **`opmagent backup`**: a consistent copy of the database (SQLite online backup), the config and a manifest in one
  archive under `~/.local/share/opmagent/backups`; `--files` adds the file store without the views.
- **`opmagent clean`**: lists, then with `--yes` removes, failed runs' output folders, older imports none of whose
  models are approved, and the initialisation and static views (remade when opened); shows the file store's size by
  folder. Never outside the file store; the agents ask before running it (`ask` rule in `.claude/settings.json`).
- **Upgrade path**: `tools/create_workspace.sh --update <workspace>` refreshes the agents, skills, MCP servers and
  CLAUDE.md after a `git pull`, keeping `opmagent.toml`, the database and the data. README "Upgrade".
- **Default workspace**: the config is looked up in `--config`, `OPMAGENT_CONFIG`, `./opmagent.toml`, then
  `~/.config/opmagent/opmagent.toml`; `create_workspace.sh` links the latter to the new workspace's config when no
  default exists (`NO_DEFAULT=1` skips it). `opmagent doctor` says which config it uses and why.
- **Permissions**: `opmagent setup` writes `.claude/settings.json` allowing `Bash(opmagent:*)` and the workspace's
  MCP servers (merged with what is there); the reviewer is never allowed.
- **`tools/install.sh`** makes the venv from `/usr/bin/python3` by default and links `~/.local/bin/opmagent` to it
  (`NO_LINK=1` skips it; an existing file that isn't a link is left alone).
- **ResInsight outside the workspace**: without `[viewer] resinsight_bin`, the viewer looks on PATH (`resinsight`,
  `ResInsight`), then in `/opt/ResInsight` and `~/.local/opt/ResInsight`; `opmagent setup` no longer looks inside the
  workspace, and `opmagent doctor` shows where ResInsight is. README: install it in `/opt/ResInsight`, with a wrapper in
  `/usr/local/bin` (the launcher can't be symlinked). The testing scripts rely on the same lookup (`RESINSIGHT=` overrides).
- Runs always use the release Flow: a `flow_bin` pointing at the Debug build (`opm_debug_flow`) is refused.

## 0.2.0 (unreleased)

QC notebooks for the fluid modeler.

- **Standard QC notebook** (`opmagent/notebooks/fluid_qc.ipynb`). It is now the fluid QC report: each build
  writes a payload, runs the template in a fresh kernel and registers the HTML export as the version's report.
  The approval stays tied to that file's sha256, and the executed `.ipynb` and the payload are registered with
  it. Its findings cover lab data, lab vs model and the black-oil tables as stored. They go into `qc_json`
  metrics (`qc_overall`, `qc_findings`, `qc_notebook_sha256`). A failing cell leaves the version a draft.
- **Investigation notebooks**: `create_investigation_notebook` / `run_investigation_notebook` (fluid profile)
  and `opmagent fluid investigate | run-notebook`. They are registered as supporting evidence.
- `run_qc_notebook` / `opmagent fluid qc`: re-run the standard QC for a draft and get a new report to resubmit.
- DL lab-vs-model errors are compared on the lab's own steps; DL is path dependent.
- `[qc] report = "notebook" | "html"`, `[qc] timeout_s`. `engine.phase_envelope`, `engine.components`.
- New dependencies: nbformat, nbclient, nbconvert, ipykernel.
- **Geo QC notebook** (`opmagent/notebooks/geo_qc.ipynb`, checks in `geo_qc_lib`): the geo QC report is now a
  notebook as well, kept in `qc/geo_<model>_v<N>/` with the payload and the logs the build used. It reads the
  cell arrays from their registered files (sha256 checked) and the tables from the database. Findings:
  surfaces vs well tops and pinched zones; model vs upscaled logs at the wells, layers without logs, leave one
  well out; PERMY/PERMZ vs the spec, clip limits, NTG, mean porosity vs logs; contacts vs the spec and the grid;
  volumes recomputed from the arrays; SWOF/SGOF end points. Plots: surfaces with tops, layer maps, sections
  through a well, each well's logs against its model column, distributions, poro-perm.
  The notebook tools are on the geo profile too, with `opmagent geo qc | investigate | run-notebook`; the geo
  agent gets NotebookEdit. With `[qc] report = "html"` the static report is kept. Models from a deck keep
  their model view.
- **Well QC notebook** (`opmagent/notebooks/well_qc.ipynb`, checks in `well_qc_lib`), kept in
  `qc/well_<model>_v<N>/` with the measured history (`history.csv`). Findings: heads vs surveys, wells inside the
  geo grid, station spacing, dogleg severity; perforations open before a well flows and, with a geo version,
  placed in the grid as the deck builder does (length outside the layers, tight cells, producers below the OWC
  or above the GOC); the volume the deck applies vs the measured volume per well and phase (downtime: WCONHIST
  applies volume / producing days for the whole month), missing months, spikes, missing BHP; events before the
  start, prediction overlapping the history, targets far above the last rates. Plots: plan view, perforated
  cells, sections through the zones, rates and cumulatives vs measured, the schedule.
  `opmagent well qc | investigate | run-notebook`; the well agent gets NotebookEdit.

Studies: the agents work through one simulation question together.

- **Study board** (`studies`, `study_tasks`, `study_requests`, `study_events`, added to existing databases on
  first use): a fixed task chain data -> fluid, geo, well -> deck -> run -> view. A task is ready when its
  dependencies are done; completing it checks its result (approved model version, validated deck, finished run).
  Requests let an agent ask another for missing or better data; the asking task is blocked until resolved and a
  finished task is reopened. `opmagent study init | list | status | events | build fluid|geo|well|deck`.
- **Coordinator**: a `study` skill for your own session hands each agent its ready task and routes requests and
  confirmations; it never writes data itself.
- **Data manager** agent (`data` profile):
  - recognises a study's inbox by content: lab report workbooks, LAS, tops and well tables in CSV or any Excel sheet, Volve production data, geo.json;
  - maps column-name variants;
  - converts the **tabular** data into the study data tables. Each row points at its source file and sheet in `data_sources`, and what is still missing goes to `data_issues`.
  - **File-native** data stays a file, as it came, so other software can open it: LAS, SEG-Y, surfaces, grids, documents and images. Every original is filed in `<study>/data/<category>/` and catalogued in `data_files` (format, checksum, well, metadata). Each LAS curve's unit, depth range and min/mean/max go to `data_log_curves`; the samples stay in the file.
  - The loaded data is checked with the modelers' own readers. Missing items are reported, never filled in.
  - `opmagent data check | load | show | verify`, MCP `load_study_data`.

  The study data tables are `data_pvt_samples`, `_composition` and `_tests`; `data_tops`; `data_geo_spec`; `data_contacts`; `data_wells`; `data_surveys`; `data_perforations`; `data_controls`; and `data_production`.
- **Study data layer** (`opmagent.data.store`): one way to read a study's data, whether it is a table or a file.
  - It finds a log in the catalog, checks the file is still the one that was loaded, and reads it with the format's reader (`opmagent.data.formats`: LAS now; SEG-Y catalogued). Changed or missing files are refused until reloaded.
  - `verify_study_files`, `opmagent data verify`.
- **Combined checks** (`opmagent.data.checks`) run with every load and as `check_study_data`:
  - tops vs porosity coverage of the reservoir interval
  - perforations vs surveyed depth
  - OWC vs water saturation logs
  - production vs well types
- **Reverse process: a study from an existing deck.** The data manager reads a deck into the study's data: `opmagent data from-deck <study> <deck> [--check]`, MCP `load_deck_data`.
  - Tables go to the database: PVT, SCAL, rock, contacts, faults, wells, groups, IJK completions and the schedule (`data_deck_rows`, exact numbers).
  - The grid and cell arrays stay files in `<study>/data/deck/load-NNN/`, catalogued. Each load gets its own folder.
  - The model headers, deck spec and coverage go to `data_deck`.
  - The modelers build normal versions from it with `opmagent study build`, going through their validators and the approval gate. The deck builder renders the source deck's dates, schedule and passthrough keywords.
  - `opmagent study compare <study>` runs the source deck and checks the study's run reproduces it: static, initial state and every summary vector.
  - Tested through whole studies on the hello deck, a deck built forward from raw data, SPE1, SPE9 and Norne.
  - **Deck comparison** (`opmagent/deck/deck_compare.py`, `opmagent deck compare A B`): are two decks the same simulation deck? Both are read by the OPM parser: grid, every table row, every cell array as OPM processes it, the schedule (dates, report steps, verbatim keywords). Output-only keywords (RPTRST, ...) are listed, not failed. `opmagent study compare` now compares the decks first, then the runs; `--deck-only` needs no run.
  - **Model views before simulation:** a deck-sourced model's QC report now plots what it holds: PVTO/PVDG curves and the water and density tables; per-layer maps, histograms and layer means of each cell array, SWOF/SGOF, contacts and rock; the well map on the grid, completion intervals and the schedule's controls over time. `opmagent study view <study> [--open]` lists or opens them.
  - **Input from another study:** `opmagent data from-study <study> <source>`, MCP `load_study_input` (data manager). Tables are copied row for row; the grid and array files are copied into the study's own folder after an integrity check. The deck is not read again.
  - **The board from a terminal:** `opmagent study task <study> <task> start|complete`, `opmagent study build ... --complete`, `opmagent study run <study>` (runs the study's deck through the simulation service and completes the run task).
  - **Testing scenarios** in `testing/`: the SPE9 reverse loop (two connected scenarios, success criteria, troubleshooting) and `testing/spe9_loop.sh`.
  - Fixed: `opmagent results open --dry-run` crashed when ResInsight wasn't found.
  - A deck holds the modelers' results, not their raw data. So a study from a deck rebuilds that deck as given; it doesn't re-derive lab data, logs or tops.
- **Modelers read through the data layer.** New read tools: `study_data`, `study_data_rows`, `log_stats` (catalog), `log_samples` (from the files), `fluid_sample`, `study_files`, `check_study_data`.
  - The modelers use them for their analysis and interpretation.
  - `opmagent study build fluid|geo|well` builds from the tables. The version records the inbox files the data came from.
  - The geo and well pipelines also take DataFrames.
- **Review feedback** (`review_feedback`):
  - The reviewer comments on a model version, item by item: `opmagent review comment`, MCP `add_review_comment`. A rejection's comment is recorded there too.
  - The modeler reads the open comments (`get_review_feedback`). It answers each one as addressed, with the version that addresses it, or wontfix with the reason (`answer_review_feedback`).
  - Comments can't be edited. `opmagent review feedback` lists them with the answers, and the study board shows open comments.
- **Results viewer** agent (`view` profile): `opmagent results open --study | --run | --case` opens a run in
  ResInsight (`[viewer] resinsight_bin`).
- **Optional auto-approve** (`[study] auto_approve = true`): a model that passes its validator is approved
  automatically, recorded as `auto (approval disabled)`. Default off: approval works as in 0.1.
- Study tools on every agent's data-server profile, acting on that agent's own task only:
  `study_status`, `list_studies`, `start_task`, `complete_task`, `fail_task`, `retry_task`, `raise_request`,
  `resolve_request`; `init_study` for the deck builder.
- Modeler results report the real review state (approved automatically, or waiting for review).

Upgrade: `opmagent setup <workspace>` adds the two agents, their MCP servers, the skills and the new
`CLAUDE.md` (it rewrites the agent files, skills and CLAUDE.md; your `opmagent.toml` is kept: add `[study]`
and `[viewer]` from `opmagent.example.toml`).

## 0.1.0

Fluid, geo and well modelers, deck builder, run agent (live progress, `opmagent runs watch`), deck importer with
bit-exact round trip (SPE1, SPE9, Norne), human approval gate, `hello` demo, workspace setup, DBeaver monitoring.
