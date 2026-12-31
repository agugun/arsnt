# Exact deterministic Well source-emission scope audit (#778)

Parent #439; follows #764 and the separate legacy/notebook source inventory
#770. This is an internal scope audit of the eight pinned identities emitted
by the existing `evaluate_well_checks` source. The original
`review_dataset` interface is unchanged. New `audit_stored_scopes`
(`arsnt.well_scope_audit.v1`) independently enumerates the exact conditional
source scope from a captured well header, linked geo revision and all six
well tables. It retains source statuses/details without evaluating numerical
results, changing thresholds or assigning a production QA/QC classification.

| Source check | Expected source-emission instance |
| --- | --- |
| MD monotonicity; TVD <= MD | One per check for each registered well with any stored trajectory stations |
| Completion MD bounds | One per registered well with at least one non-null endpoint |
| Completion IJK bounds | One per registered well with any non-null I/J/K endpoint |
| Completion diameter positive | One per registered well with at least one numeric diameter (excluding boolean) |
| Event well reference | One revision-scoped failure emission when registered wells exist and any event references an unknown well |
| Event control consistency | One per registered well with events |
| Event date uniqueness | One per registered well with an event date nonblank after the source's string conversion/strip |

No registered wells causes the source's early return: expected instances
are empty even if orphan events exist. Unknown trajectory/completion
well names do not seed source checks; unknown event references are aggregated
into one revision outcome and not per-well passes. Blank dates, absent
optional completion fields and absent trajectories do not invent outcomes.
The capture must have all six table populations in the source capture shape,
nonempty string well names and unique registered well names. It must match
the observed dataset's well population and exact version/model/unit,
origin, start date, model name and linked geo revision fields (version zero
is valid). A linked-but-unresolved geo revision is represented as absent
in both inputs, not as invented dimensions. A type-sensitive mismatch is
refused.

The audit's expected/missing/unexpected keys contain the exact review-local
ID, integer review version and either named well scope or revision scope,
with count and deterministic matched-observation reporting. The existing
review normalisation refuses malformed/unknown/duplicate observed scopes,
statuses and inconsistent source status counts. A same-count scope
substitution is a mismatch. Scope identities do not establish provenance,
immutable input bytes, correctness of numeric findings, full policy scope
completeness, rule-defined applicability or engineering eligibility.
The caller is responsible for independently capturing actual stored
records; the audit is not a trusted receipt. Matching source scope may
include reported warnings/failures or omit source-conditional checks; no
unavailable input is reinterpreted as an engineering pass. The 21 legacy
validator branches and 28 recorded-notebook finding families remain
separate source inventories; no case claims full Well engineering QA/QC
coverage or new policy.

Tests run from a selective checkout against the actual pinned pure well
dataset builder and previous review tests. Cases cover both stored unit
systems; version zero; all eight definitions; empty/unknown wells; orphan
trajectory/completion records; sparse optional completion fields and typed
diameter; blank/zero/nonblank dates; no/missing linked geometry; revision
and source population mismatches; same-count cross-well substitution;
missing and unexpected revision aggregate, independently changed source
scope, malformed rows, duplicate outcomes and catalog drift; preserved
status/detail, deterministic output and non-mutation. The previous source
function SHA-256 and emitted-key tests remain unchanged.

Run `python -m unittest -v tests.test_well_scope_audit tests.test_well_policy_review`.
No field-model validation, simulator well-index validation, trusted authority,
persistence, public transport or acceptance change.

Docs impact: Engineering Methods (source-emission limitations), Developer
Guide (identity audit), Test Cases (coverage) planned. No working master
edits, production public contract changes or Command Reference edits.
