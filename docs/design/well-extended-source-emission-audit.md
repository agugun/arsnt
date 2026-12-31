# Well legacy and notebook source-emission audit (#787)

Parent #439; extends #770 (21 legacy validator branch definitions and 28
notebook finding definitions). Separate from the eight deterministic Well
dataset checks (#764/#778). This is a review-only replay tool, not a new
validator, eligibility check, receipt or decision route.

## Independent inputs and comparison

- `audit_legacy_emissions(con, version_id, legacy_issues)`: provide an
  independently captured SQLite database, a consistent caller-owned transaction
  and sqlite3.Row rows, and stored observations (list or None). The function
  uses the existing legacy `validate` against that capture; it neither starts
  or commits the caller transaction nor writes data. Caller is responsible for
  creating and retaining a read-only capture (the test fixture uses query_only).
  No version or no wells triggers the actual validator's conditional output.
  Compare the multiset of emitted rule, severity, opaque message and exact
  presence/value of the optional where field. Shared keys/severities retain
  all candidate catalog IDs; message distinguishes emissions, not branches.
- `audit_notebook_emissions(data, version_id, notebook_findings)`: provide
  the independently loaded notebook input (header, tables, arrays, contacts,
  measured-history data where present) and stored findings, without deriving
  loaded inputs from the observations. Validate the exact integer header
  revision ID, optional payload revision ID and provided linked geo revision.
  Run the existing `run_all_checks` on those inputs. Compare revision-aggregate
  area/check-label identities and repeated counts; do not expand into
  fictional per-well rule instances. Compare execution diagnostics separately
  from catalog findings, and compare the complete serialized record multiset
  (status, detail, affected wells/evidence when supplied) separately from
  the aggregate emission scope. Caller is responsible for consistent capture
  of any external arrays and measured data. A missing linked geo payload is
  observed as the original evaluator sees it; no additional applicability
  or eligibility assertion is made.

Both comparisons return the replayed and recorded observations, exact emitted
identity counts, missing and unexpected counts (including equal-total identity
substitutions), and distinguish an unsupplied source from a supplied empty list.
Reordering has no significance. A legacy missing issue is not a pass and a
matched notebook scope is not a matched status/value; execution warnings are
not predicates. A match never asserts that a missing catalogue outcome was
evaluated or was not applicable. All eligibility and full policy scope fields
remain not evaluated. The audit maps the 21/28 pinned definitions through
existing source evaluators with conditional emissions; it does not claim each
definition is emitted in every run.

## Qualification boundary

Source hashes in the report refer to the #770 inventory pins for the two
source modules; the inventory tests enforce those source pins. They do not
authenticate captured data or all transitive source dependencies at runtime.
Reusing the same evaluator allows source-emission reproducibility checking,
not independent engineering verification of its algorithms, thresholds, or
numerical correctness. Captures are caller-supplied, not protected receipts.
This adds no policy classification/applicability, acceptance, production
invocation, schema change, dependency immutability, or QA/QC threshold.

## Test evidence

Run the two targeted modules with the repository's supported dependencies:

```sh
python -m unittest tests.test_well_extended_scope_audit tests.test_well_extended_policy_review
```

Local run: **20/20 tests passed** (10 new, 10 previous). Python 3.12
environment with system Plotly made available on the import path; no figures
rendered. Real legacy validator on a caller-owned read-only synthetic SQLite
snapshot and real notebook source checks on synthetic data frames, grid arrays,
linked contacts and measured history. Tests cover conditional/absent emissions,
same-count label or opaque-message substitution, multiplicity, unknown labels,
revision/link mismatches, execution diagnostics, changed capture and changed
record with unchanged aggregate scope, no writes to the legacy capture, and
source pins. Synthetic fixtures, not reservoir field-model engineering
qualification. Full CI pending.

Documentation review: Engineering Methods (replay limits), Developer Guide
(capture contract and multiset comparison), Test Cases (synthetic fixture and
substitutions) planned; no working-master edits; other guides not affected.
