# D1/D3 — stored fluid header and declared usage (candidate, #633)

The stored presence/numeric policy catalog and profile advance to version 2.
The scope identifier and evidence envelope remain v1; existing source rule
versions, exact raw dataset, fingerprint and legacy fluid validator are unchanged.
Five new mandatory revision-level observations use the same captured header and
table populations. Each points to its exact outcome, with supporting header
values or row counts. They add no new engineering tolerance.

| Rule | Candidate behavior |
| --- | --- |
| Phase declaration | Nonempty unique OIL, WATER, GAS tokens (trim and uppercase as renderer does). Unknown, blank or repeated tokens fail. |
| Phase switches | Exact captured integer 0/1; an enabled DISGAS or VAPOIL requires both OIL and GAS. Invalid flags fail even if the phase is absent. Unresolved phase prerequisites block. |
| Model type | Compare the declared type to the existing importer labeling: DISGAS → black_oil, otherwise VAPOIL → wet_gas, otherwise OIL → dead_oil, otherwise GAS → dry_gas. Water-only or invalid prerequisites remain unresolved. A known mismatch fails. |
| PVT family | Count all stored PVTO, PVDO, PVTG, PVDG and PVTW rows against the declared phases/switches. Populated alternate or undeclared-phase families are not evaluated for production semantics rather than assumed invalid or exempt. Missing required populations are handled by existing presence checks. |
| Candidate usage | Only built/imported METRIC/FIELD black-oil declarations with OIL and GAS, DISGAS on and VAPOIL off are in this proposed declaration boundary. Others remain not evaluated. This is not evidence of rendering, solver success or engineering correctness. |

The candidate boundary is intentionally narrower than the importer labels.
The deck renderer emits stored populated PVT tables, so alternate populations
remain visible and subject to the existing finite/sign checks; no deletion,
rewriting or implicit exclusion occurs. Depth table semantic applicability and
source-deck/file provenance still require separate engineering evidence.
DENSITY is independent of phase. Matching a declaration does not imply the
required tables are populated; presence, numeric and remaining scope findings
are separate. There is no rule-level N/A for these five checks.

Historical receipts are immutable. A current review must bind the new catalog,
profile, evidence and manifest; prior stored receipts still load for audit.
Existing production lock, legacy approval, six-scope inventory and acceptance
authority are not changed. Further D3 renderer/Flow fixture verification, D4
lab input/fit authority, D5 case dependency coverage and formal policy activation
remain open.

Source: `arsnt/validators/fluid_header_policy.py`, `fluid_policy_preview.py`,
`fluid_presence.py`, `arsnt/deck/importer.py`, `arsnt/deck/render.py`.
Review status: candidate implementation, no master-guide or production approval.

## Local regression evidence

597 tests passed using all `tests/test_fluid*.py` modules except
`test_fluid_pipeline.py`, plus `tests/test_qc_policy.py` (nine pytest-plugin
deprecation warnings). The excluded pipeline module requires NeqSim, which was
unavailable in this execution environment. This includes stored SQLite header
cases in METRIC/FIELD, alternate-population handling, actual historical receipt
readback and current-review refresh, automatic capture and locked preflight.
No full-suite, OPM/NeqSim execution, field-data or engineering acceptance claim.
