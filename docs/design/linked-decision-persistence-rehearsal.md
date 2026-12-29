# Linked decision persistence rehearsal (M0A #672)

## Scope

This extends the isolated ledger rehearsal (#665) with an integration test against actual Core model and approval tables, on a fresh temporary workspace database. It does not introduce a production route, change the schema or contract, qualify a model against the approved policy, authorize an engineer, or adopt a baseline. #651 remains the authority design dependency. The synthetic request digest and warning intents are fixture data, not signed or verified decision requests.

## What is exercised

The test uses Core's real fluid model creation, table writes, submission, `models.decide`, approval rows and status triggers. A previously approved revision is created before the two candidate submissions. Test-only tables link the synthetic request and its ordered targets to the actual legacy approval IDs, associate warning justifications and record consumption. The caller's `db.transaction` encloses both real legacy decisions and all links. The next receipt is not returned until the transaction exits successfully.

- Two approvals, status transitions, warning links and consumption commit together; a second connection can read the results and foreign keys remain valid.
- Identical retry reads the complete linked rows without inserting another legacy decision; modified intent under the same request ID is refused.
- A resubmission of the second target using the same report rejects the stale submission identity and rolls back the first transition.
- Faults at the second target link and second warning insert, and a deferred foreign-key failure at COMMIT, roll back both actual approvals, model status/timestamp changes and test-only rows.
- An incomplete committed projection refuses retry; it is not silently repaired or marked as a new decision.
- Historical approval contents are checked and no deck is created or adopted. This is not evidence of existing adopted-baseline safety.

Run `python -m unittest -v tests.test_linked_decision_persistence_rehearsal tests.test_decision_persistence_prototype` from the repository root.

## Finding for the production writer

The original #672 rehearsal identified that `db.transaction` rolled back ordinary body exceptions but a COMMIT failure could leave an active transaction. #675 addresses this in the shared helper: failed body/COMMIT paths, including cancellation, roll back if the transaction is still active; automatic SQLite rollback does not mask the original exception. A cleanup failure attempts to close the connection and adds diagnostic notes to the original exception. A connection whose cleanup failed must not be reused (reopen the workspace); if closing itself fails, the original exception also carries a note. The rehearsal now relies on the shared helper directly. Failed BEGIN does not roll back a pre-existing caller transaction; `db.atomic` continues to join the caller without a savepoint. No successful receipt may escape a failed commit. This is transaction cleanup, not proof of authenticated approval, crash recovery or distributed atomicity.

Additional tests: `python -m unittest -v tests.test_transaction_cleanup` (deferred constraint, reader-lock COMMIT, ordinary body exception, automatic rollback, interruption, cleanup failure/discard, failed nested BEGIN, caller-owned and new `atomic` scopes).

## Remaining gates

The link tables and fixture-only receipt format are not a production migration or public API. Exact canonical verified request and immutable receipt identity, source currentness, complete approved-policy evaluation, trusted engineer authorization, warning applicability, append-only retention and safe retry, concurrent access, migration from legacy records, and a real adopted baseline regression remain to be integrated and verified. Legacy approvals must not be relabelled as authenticated approvals merely because they exist.

For #651, investigate the supported local Linux/WSL topology first, without introducing a service or choosing a credential provider in this change. A same-user process and unrestricted SQLite writer do not establish a trust boundary. Owner decisions on deployment/provider, enrollment, role scopes, revocation, recovery and legacy migration remain required before implementing a live authorization route. Keep the current acceptance lock and existing workflow unchanged until those conditions are met.

## Documentation impact

This is test and design evidence only. Developer Guide and Test Cases can reference this rehearsal in the release documentation review. No end-user workflow, reference contract or installation change; no master document changes in this PR.
