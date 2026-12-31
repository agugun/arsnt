# Exact stored Rock/SCAL source-instance coverage audit (#774)

Parent #439; follows #759. The review-only audit independently enumerates
the source outcome identities from a captured set of six stored rock tables
and compares them to the pinned catalog/outcomes. The caller must supply the
actual captured rows independently of the dataset under review; no dataset
row reconstruction or source provenance assertion is provided here.

| Source family | Definitions | Expected source-emission instances |
| --- | ---: | --- |
| Presence | 5 | One per definition even if all populations are empty |
| Numeric | 19 | One per definition even when its table is empty |
| Region key | 6 | One per definition even when its table is empty |
| Table | 32 | One per definition per existing typed SATNUM group |
| Region and notebook | 24 | Explicitly excluded from this audit |

The instance key comprises rule ID, exact rule version, and full canonical
scope (table, column when applicable, typed SATNUM when applicable).
The independent enumeration includes invalid keys and mixed families rather
than omitting their not-evaluated observations. An empty table has no
table-group instance; that is not evidence that the table is optional.
Required-but-empty populations still have the existing aggregate presence
outcomes where the source defines them. No new applicability is inferred.

The capture must include all six table populations with exact column sets and
valid captured revision IDs, and no duplicate composite keys. Reuse the
existing review catalog/metadata/duplicate checks. Missing and unexpected
instances are returned separately even when counts match; matching unknown
or not-evaluated observations retain their reason. The result is deterministic
and does not alter the input. Matching instance coverage is not evidence of
correct calculated results, sufficient engineering policy, authenticated
capture, immutable evidence, or an eligible revision. There is no comparison
of arbitrary source numeric content or underlying evidence bytes in this audit.
Array-region and notebook checks, independent required-scope/applicability
policy, immutable capture/run identity, and engineering approval remain
separate requirements. No command, schema, threshold, policy or gate changes.

Tests: actual source builder for both saturation families and METRIC/FIELD;
multiple groups, same-count substitution, missing aggregate and group,
empty inputs, invalid/mixed groups, revision/row mismatch, duplicate outcomes,
independently changed source group, excluded observations, exact typed
scope/extra fields and metadata/version drift. Run
`python -m unittest -v tests.test_rock_scope_audit tests.test_rock_policy_review`.
No field-model validation claimed.

Docs impact: Engineering Methods (coverage limits), Developer Guide
(identity comparison), Test Cases (negative scope tests) planned. No user
surface or Command Reference changes; no working master edits or approval.
