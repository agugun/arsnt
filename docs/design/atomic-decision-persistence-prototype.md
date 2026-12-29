# Atomic decision persistence — synthetic transaction experiment (#665)

Parent #446/#439; follows [trusted engineer authorization](trusted-engineer-authorization.md),
[offline request prototype](decision-request-prototype.md) and #663/#664.
Baseline Core main `9dfe9f204496018b3e696e39108a24cc303aa6d8` after #659.
**Test-only; no production acceptance, migration, authority provider or workspace writer.**
The independent experiment can be reviewed while #664 runs CI.

## Current Core behavior and proposed relationship

At this baseline `arsnt/core/models.py:decide` uses `db.atomic`, checking
the legacy current review guard and inserting one row in `approvals`.
`arsnt/core/schema.sql` requires a qc_ready revision and matching report
on that insert; `approvals_apply` updates its version status and timestamp.
Approval rows are append-only for cooperating SQLite clients. Decks require
approved model references, so no experiment may populate approvals or change
revision status. Legacy reviewer text is not verified human identity. A
trusted batch must eventually share the existing writer transaction and
version-state invariants; it cannot create an alternative status engine.

Proposed relation responsibilities for future owner review (not a migration):

| Record | What it binds | Prototype relation |
| --- | --- | --- |
| Pending challenge | Request ID, canonical digest, synthetic principal/credential and registry epoch | simulated_challenge |
| Batch/decision context | Exact request bytes/digest, purpose and synthetic actor context; one per request | simulated_batch |
| Per-target decision | Target ordinal, kind, model/revision identity, canonical review/scope/dependency binding | simulated_target |
| Per-target warning | Scope/finding identity, canonical justification, rule/evidence/run/snapshot association | simulated_warning |
| One-use success | Exactly one consumed request linked to committed batch | simulated_consumption |

In production the per-target record would link to the **existing** approval
row when its approved policy and verified principal permit the decision;
successful consumption and those legacy-triggered state changes must share
one transaction. The relationship/constraints, history and migration are
still design decisions. No legacy approval backfill or new status
interpretation is proposed. Historic decisions remain readable. Baseline
adoption, initialization acceptance and execution remain distinct.

## Experiment

`tests/test_decision_persistence_prototype.py` creates a new temporary
SQLite ledger, using existing canonical **synthetic** #655 vectors. It
retains request bytes and target/warning projections so readback can compare
the complete stored request, not only row counts.
The fixture challenge match stands in for a previously verified statement;
the synthetic actor/credential strings, epoch and digest are not proof.
No real credential, signing provider, role, expiry/revocation check,
approved policy, live revision or warning completeness is evaluated by
this test. #664's currentness/complete-intent checks are separate.

The prototype acquires BEGIN IMMEDIATE, checks the fixture binding, then
writes the batch, all targets, all warnings and successful consumption.
A single commit publishes the complete simulated receipt. A duplicate
with the same request bytes, actor and credential reads the same receipt
without writes; changed payload or binding is refused. On failure, including
a deferred constraint at commit, rollback leaves no batch/target/warning/
consumption rows and the unconsumed fixture challenge remains. A corrupted
projection is refused on retry. Test ledger identification (application_id)
is merely an accidental-use guard, **not a security boundary**.

The test module exists only under tests, not imported by Core or Studio.
The storage redundancies make comparison straightforward for this experiment;
production retention, privacy, digest references, trusted timestamps, audit
append-only enforcement, enrollment/revocation, tamper/restore protection
and provider selection must be separately reviewed. No live storage, backup,
external artifact or deployment protection is established.

## Verification

Python 3.12, standard-library unittest, actual SQLite temporary files:
`python -m unittest -v tests.test_decision_persistence_prototype`
**10 passed**. Includes single/cohort accept/reject records, exact byte
readback and retry, changed request/actor/credential, failure at the second
target, warning, consumption, deferred commit constraint, two concurrent
connections, corrupt receipt refusal and refusal to write to a temporary
actual Core workspace initialized with the existing schema (zero approvals
or decks and unchanged database bytes). No pytest, OPM Flow, live provider,
production migration or engineering UAT executed locally. Full CI pending.

Next stage: after owner reviews the policy and provider/deployment boundary,
integrate a protected writer with exact currentness/coverage checks under
one transaction, link existing approvals without bypasses, verify legacy
compatibility and regression/rollback with real protected evidence, and only
then seek activation approval. No acceptance lock is changed here.

Docs impact: Developer Guide (decision transaction/provenance) and Test Cases
(synthetic transaction and rollback evidence) planned. User Guide,
Troubleshooting, Engineering Methods and References, and protected Command
Reference not affected. Google masters not edited or approved.
