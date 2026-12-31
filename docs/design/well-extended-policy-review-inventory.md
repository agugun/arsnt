# Legacy Well and notebook QA/QC source inventory (#770)

Parent #439. Complements the eight deterministic well dataset consistency
checks previously inventoried by #764; do not treat overlapping source
findings as independent production checks.

| Source | Entries |
| --- | ---: |
| Legacy well validator | 21 violation-emitting branches |
| Well notebook | 28 finding label families |

These 49 entries are source inventory, not 49 approved policy rules. The
legacy validator covers well/group existence and hierarchy, trajectory
TVD/MD, completion dates/MD/IJK, event dates, allowed controls and required
targets, VFP table kind, producer prediction BHP, history rates, completion
and event presence, and group controls. Some checks share keys (group_tree,
date, perf_md, control_value); the same missing injection rate can emit two
issues. Map by key/severity to stable review-local candidate IDs; do not
infer which branch fired from free-text detail. No legacy absence is a pass.

The notebook separately covers heads and surveys, position/trajectory/
dogleg, completion timing, overlap, placement, perforated length,
permeability, producer contacts, history cumulative volumes and gaps/spikes,
BHP, start date, prediction overlap and targets. Six label families concern
availability (missing wells/completions/grid placement/contacts/history/
controls) and remain distinct from policy predicates. Generic "check could
run" warnings are preserved separately as execution diagnostics. No missing
outcome is a pass or not-applicable by inference; preserve source statuses
including n/a, evidence and detail exactly. Labels are source names, not
production rule identities. Source hashes and call signature/label tests pin
the reviewed code, conservatively requiring re-review on any source file
change; they do not authenticate runtime sources.

Criteria and constants describe existing comparisons; no new thresholds or
materiality are proposed. For example, legacy completion MD range is exact
(no tolerance) while legacy TVD uses 1e-6. Notebook station chord tolerance
is MD step*1.001+0.01, dogleg 10 deg/30 m, low permeability <1 mD, cumulative
volume 2%/10%, six positive samples and max>5 times median for monthly spike,
and prediction jump >2 times last-three-open-history median. Source label
"above 1 mD" does not warn on equality. The notebook may skip unavailable
inputs or emit a pass with incomplete coverage; review does not reinterpret
it. No recomputed well index, physical validation or reference-state/
unit conversion is included. Input observations are not authenticated;
no source revision, immutable QC run or expected-scope completeness is
asserted. All predicate classifications remain pending engineering review.

Tests use the actual SQLite legacy validator and the actual notebook helpers
on representative synthetic wells, trajectories, controls, completion
placement unavailable, history, measurement comparison and failure states.
Also test source pins, source label sets, ambiguous keys, absent observations,
execution failures, mismatch refusal and evidence preservation. No new
production rules, schema, transport or acceptance changes.

## Next and documentation

Review scope completeness and overlap across the three Well source families,
then engineer-approved materiality and versioned QC-run/evidence binding.
Engineering Methods (existing criteria and limitations), Developer Guide
(source mapping), and Test Cases (representative regression) planned.
User Guide and Troubleshooting not affected; no master edits or approval.
