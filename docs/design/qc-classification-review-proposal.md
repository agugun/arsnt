# Engineering QA/QC classification review proposal (#792)

**Classified by the owner on 2026-12-31.** The register below was the
proposal. The owner decided all 185 rules in two comments on #439, and
`arsnt/validators/qc_rule_set.py` (#811) records them as a versioned, pinned rule
set. Its material class is in use: approving a version needs a justification of
each material warning (#815). Its mandatory class blocks nothing yet: that needs
the owner's separate approval of that version. The other 14 rows are availability or
descriptive rows, not rules.

## Owner's decision

The register's last columns: `owner_review` (`decided_2026-12-31` or `not_a_rule`),
`owner_disposition` (the class; by source outcome where one check was split) and
`owner_decision` (`A1` to `A10`: the first comment's topics, `B1` to `B11`: the
second's). `proposed_disposition` keeps what was proposed.

| Class | Rules |
| --- | ---: |
| Mandatory | 129 |
| Material | 51 |
| Advisory | 7 |

187 rules from 185 rows: `well.notebook.perforated_length` and
`well.source.events.event_control_consistency` are two rules each.

- **Limits** were not reviewed as engineering tolerances, and none changed.
- **Not applicable:** the rule set holds only the reasons the decisions give: a
  relative permeability table not normalized to 1, an imported grid (PERMY = PERMX
  and fixed kv/kh), completions given by cell (trajectory), and a well that never
  opens (completion, #810).
- **A producer on `RATE` control** shares the source outcome of an open well with no
  control, so it carries that class here. `well.legacy.control_type`, mandatory,
  refuses it separately.
- **A changed source definition** changes the set's digest: `pinned()` refuses it, and
  the owner decides again for a new version.

The rest of this document is the proposal as it was reviewed.

## Review register

[Open the review CSV](qc-classification-review-proposal.csv) in a spreadsheet
or text editor. Each source row has an exact review-local ID, the existing
inventory criterion, source signal/locator, explicit units when the inventory
has them, a source-definition digest, a proposed disposition, proposed
applicability condition, missing-evidence treatment, rationale and pending
owner-review state. Blank units mean the inventory did not expose a standalone
unit label, not that a physical quantity is dimensionless; the existing
criterion may contain units.

Pinned source baseline: Core `34b8ad6aa0c03a2607de742f28dc0ffe9bc240a0`.
Source definitions are taken from
`arsnt/validators/rock_policy_review.py` (#759),
`geo_policy_review.py` (#767),
`well_policy_review.py` (#764), and
`well_extended_policy_review.py` (#770). Later scope/replay audits
(#774/#776/#778/#779 and pending #787/#788 PRs) check emitted scope or record
replay, not engineering classification. They are not dependencies of this
register: this file covers the merged inventories.

The source digest is SHA-256 over sorted-key, compact, ASCII JSON of the
inventory row (Rock: ordered METRIC/FIELD inventory-row pair) as returned by
the corresponding review catalog. It detects definition drift in the
review artifact, not source authenticity or engineering truth. Rock criteria
and unit labels, including any unit-dependent constants in the digest, are
kept exact. A changed source definition needs review of the affected proposal.

| Inventory | Source definitions | Candidate mandatory | Candidate material | Candidate advisory | Unresolved | Source-only |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rock/SCAL | 86 | 37 | 13 | 1 | 35 | 0 |
| Geological (legacy 14, built 20, imported 22) | 56 | 21 | 12 | 4 | 11 | 8 |
| Well (dataset 8, legacy 21, notebook 28) | 57 | 29 | 12 | 1 | 9 | 6 |
| **Total** | **199** | **87** | **37** | **6** | **55** | **14** |

Counts are **source definitions, not distinct production rules**. Overlapping
legacy and modern predicates can describe the same engineering check; multiple
legacy branches emit the same key/severity; some checks aggregate mixed
conditions; multiple source rows can become one versioned rule or require
later separation. A candidate disposition is applied to the proposed
predicate, not retrospectively to an ambiguous emitted record. No
classification is automatically mapped from existing fail/warn/error labels.
No numeric bounds, thresholds, formulas, source paths or existing guard
behavior have been changed.

### Fluid scope — preserve the approved decision

The existing #650 P1–P4 owner-approved
`fluid.direct_import_blackoil.approved` v1 contains 73 base definitions
(59 mandatory, 9 material, 5 advisory) under the exact narrow imported
METRIC/FIELD black-oil route in `arsnt/fluid/approved_policy.py` (#667).
Its pinned digest is
`50ab20ede72cf2b281020881e86f1856075567701ef2c0f70c823336de71ae8a`.
Do not reclassify these with the non-Fluid proposal. It is still an inactive
pure evaluator, with provider and acceptance activation separate. The owner-
approved D4 lab dispositions remain inactive; lab-generated route requirements,
input authenticity, other supported phase/model routes and complete evidence
coverage are still separate work.

## Disposition and missing-evidence review

These are candidate dispositions of predicates, not translations of observed
severity. Preserve every existing stricter gate independently. Any eventual
change to a legacy rule requires separate approved rule/profile/version and
compatibility review; accepting this document does not weaken a gate.

- **candidate_mandatory:** proposed non-waivable constraint on an explicitly
  supported route and independently established expected population. Failure
  or not-evaluated evidence blocks when applicable; if required applicability
  is unknown, block rather than assume exclusion. A source check can still
  be structurally incomplete and need additional evidence before activation.
- **candidate_material:** proposed engineering comparison or concern to
  present beside the hydrocarbon-model evidence. An applicable, evaluated
  material failure would require explicit acknowledgment and nonblank
  justification tied to exact immutable finding/rule/profile/evidence.
  Missing data is not an artificial warning or pass; keep it visible and
  block if another applicable mandatory rule requires the evidence.
- **candidate_advisory:** proposed contextual diagnostic without mandatory
  acknowledgment. Missing evidence remains visible, and independently
  mandatory evidence stays mandatory.
- **unresolved:** route/criteria, completeness, mixed result tiers or
  applicability must be resolved with the owner. Do not manufacture a
  severity or result; do not infer eligibility while relevant policy remains
  incomplete. Existing legacy semantics remain.
- **source_only:** source availability/descriptive observation, not a
  predicate. It can identify a required prerequisite that must be evaluated
  separately. It never implies an approved N/A, pass or waived requirement.

The CSV applicability text is a **proposed condition for review**, not
executable logic or an approved N/A reason. Conditional emission, absent
rows, missing arrays, no observations and unchecked/errored source stages
remain distinct from a confirmed excluded route. Source N/A and default
statements must be checked against the approved route and independently
captured dependencies; a valid N/A is not pass. A violation-only legacy or
notebook source needs independent coverage evidence and cannot become a
positive evaluation merely because it emitted no violation. Execution
pending/error/interrupted remains separate from rule result and is never a
basis for inferred success. A present pass with skipped inputs or partial
population also cannot establish policy completeness.

For the owner: review classification and applicability together; amend
the proposed disposition/rationale where appropriate and decide which
existing criterion can be retained. A future production adapter needs
explicit approved rule IDs/versions, physical/reference units, applicability
and N/A reasons, criteria and tolerance provenance, required source population,
dependency identities and expected coverage. The owner must approve that
artifact separately; do not call the CSV a policy profile.

## Decisions needed first

1. **Rock/SCAL:** supported saturation-family selection and required tables
   for each black-oil phase route; mandatory interpolation/shape and endpoint
   semantics versus valid physical exceptions; relative permeability bound
   normalization; pressure/reference and compressibility model assumptions.
   Decide active/inactive and default region populations and expected table
   coverage. The source shows ROCKNUM versus ROCK records but explicitly has
   no outcome tying them together; independent selector validation and
   evidence-only endpoints/pore-volume/origin sections remain gaps. Resolve
   overlapping table/notebook criteria and avoid redundant acknowledgment.
2. **Geological:** built versus imported geometry and property prerequisites;
   imported defaults and activity/fault/region population, exact depth datum
   and expected geometry. Built comparison pass/warn/fail tiers for tops
   and upscaled logs need owner review, not automatic downgrade; PERMY=PERMX
   and fixed kv/kh are builder assumptions. Define expected matched zones
   for PV reproduction and distinguish HCPV/contact evidence from independent
   initialization/FIP acceptance. Resolve reused legacy key ambiguity.
3. **Well:** trajectory-based versus index-based completions, supported
   producer/injector control contracts and required field/default semantics,
   intentional inactive/future wells and event schedules. Resolve source
   combined control-consistency findings and interval-placement tier
   interpretation; history cadence/basis/completeness, measured-volume
   comparison tiers and phase-specific history-rate proxy limitations.
   Set separate exact rule identities for overlapping legacy and notebook
   checks, retaining all stricter legacy behavior.
4. **Cross-component:** independent unit/reference and finite-population
   verification, source integrity, full immutable evidence and currentness at
   commit, explicit approved severity and permitted profile overrides
   (never mandatory), warning deduplication and justification identity.
   Native engineering plots must show scope/criterion/evidence without
   requiring redundant manual administrative actions. Acceptance remains
   distinct from eligibility, blocked pending #446 trusted authority and
   release gates.

## Verification and documentation impact

`tests/test_qc_classification_review_proposal.py` compares the exact source
definition projection and digest against all merged inventories, demands unique
and exact 199-row coverage, verifies every review state and missing-handling
sentence, separates availability/descriptive rows and checks representative
proposals are not mechanically derived from source status. It does not validate
physics, classify affected field revisions or qualify acceptance. Four local
targeted tests passed via unittest (partial source checkout, Python 3.12,
locally available system Plotly); compile check passed. Full CI still required.

- Engineering Methods and References (candidate severity/applicability, unit
  and reference decisions): **planned** after owner approval, not edited.
- Developer Guide (inventory vs reviewed policy, exact scope and version):
  **planned**, not edited.
- Test Cases (review-artifact coverage and independent engineering fixtures):
  **planned**, not edited.
- User Guide (material warnings and mandatory prerequisites when eventually
  activated): **planned**, no current reader-visible workflow change.
- Troubleshooting: **not affected** by this review-only artifact.

No Google Doc master edits, command-reference changes, migrations, runtime
imports, canonical production rule registration, new numerical tolerances,
authentication or acceptance activation.
