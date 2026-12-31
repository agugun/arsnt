# Rock/SCAL source-rule inventory for policy review (#759)

Parent #439. Reuse the current version-one rock source dataset (#469, #471,
and later extensions); no new engineering comparison or gate. The review
projection is internal and read-only, with no CLI, persisted QC run,
acceptance or Studio change. It is not a RuleProfile.

## Pinned source definitions

| Source family | Rule identities | Basis |
| --- | ---: | --- |
| Presence | 5 | Existing saturation-family and ROCK presence checks |
| Numeric | 19 | Stored finite values and schema-defined bounds |
| Region key | 6 | Stored integer region keys |
| Table | 32 | Existing saturation-function tables and endpoint comparisons |
| Region | 18 | Existing SATNUM/ROCKNUM array and coverage checks |
| Notebook | 6 | Existing QC diagnostic predicates and constants |
| Total | 86 | All current catalog entries |

All 86 retain their original rule IDs, versions, definitions, criteria,
units, legacy keys and severity (which may be absent). The METRIC and FIELD
inventories have separate pinned SHA-256 digests of canonical source catalog
JSON. Drift raises rather than silently folding in a new rule/version.
Definitions are taken from the current dataset catalog; the review does not
duplicate predicate calculations. Legacy error/warning/fail/warn labels
are **not** mandatory/material/advisory classifications. Each item is marked
pending engineering review; no thresholds or materiality proposed.

## Outcome mapping

The source catalog must exactly match the pinned definitions. Each observed
outcome is grouped by rule identity with its original scope, applicability,
result, reason, evidence (including typed row and cell anchors), and legacy
metadata. Unknown IDs, mismatched metadata, invalid result vocabulary and
duplicate rule scopes are refused. Missing outcome groups are explicit, not
passes. Presence of outcomes does not demonstrate all expected scopes were
evaluated; neither completeness nor engineering eligibility is evaluated.
The stored fingerprint is reported as supplied, not authenticated or a QC-run
receipt. Review of the source catalog is not validation of arbitrary input
dataset integrity.

Existing source gap codes are carried through. The ROCKNUM/ROCK correspondence,
derived endpoints, simulator endpoints, ROCK pore-volume projection, record
selection QA/QC and table origin are identified separately outside the
catalog; they are not silently promoted into rules. Some include their own
diagnostic state, not reproduced by this review. Remaining applicability,
unsupported keywords, lab SCAL and simulator-specific gaps require review;
do not infer a pass from absence. The production validator is unchanged.

## Evidence and next step

Targeted tests use the real pure source projection for both saturation
families and stored unit systems, empty inputs, missing outcomes, mismatched
catalog/metadata, duplicate scope refusal and preservation of source evidence.

Next: engineer reviews criteria, rule-defined applicability and expected
scope, severity/materiality, and remaining source gaps before a separately
versioned policy adapter, immutable run binding and protected acceptance.
No new thresholds or classification are adopted in this slice.

Engineering Methods (criteria, units, limitations), Developer Guide (mapping
and source identity), Test Cases (review coverage) planned. User Guide and
Troubleshooting not affected; no working master edits or human approval.
