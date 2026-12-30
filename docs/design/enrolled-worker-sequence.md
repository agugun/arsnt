# Fixed enrolled fluid worker sequence

M0A #446 / #729 follows the enrolled Core adapter (#715), scoped
completion (#717), startup and resource ceilings (#727). The earlier
manual native run 52733863490 measured eight synthetic cgroup cases,
not this integrated sequence.

## Internal candidate

The owner-provisioned, protected supervisor retains the canonical fluid
launcher job separately from the modeler. Its fixed enrolled Core channel
must invoke only prepare_enrolled_job / submit_enrolled_job under the
independently configured Core identity, authenticate responses and bound
transport time. The worker context factory is a trusted, fixed bootstrap
hook; **not** a request-selectable factory or authorization mechanism.

1. Decode the trusted job and call Core prepare. Verify returned bytes
   against the independently retained job's exact length and SHA-256.
2. Only then obtain a fresh held child and independently pinned dedicated
   scope from the owner. Resource ceilings are explicit owner inputs;
   configure and verify them on the pinned empty scope before placement
   and release, using the existing native-worker-start candidate. The
   factory receives no job, input, database, or output selector.
3. Deliver the verified bytes to the released worker via bounded binary
   pipes. Require successful direct exit and independently confirmed empty
   descendant scope. Refusals never fall back to an unscoped exchange.
4. Close the scope adapter, complete owner cleanup, then submit only the
   exact collected bytes through the same Core channel and retained job.
   Require the fixed recorded-draft receipt with acceptance disabled.

The owner context must close the barrier and recover/reap the actual
child and independently owned scope, raising on any uncertainty. The
sequence does not automatically signal an unverified scope. A refused
worker may leave a committed preparation, but cannot create a draft
through this sequence. Do not refresh a stale preparation or regenerate
with a different identity as an automatic retry.

If submission is attempted but the response is lost, invalid or refused,
report an unconfirmed outcome. The exception retains exact job/output
bytes in memory, not a durable journal and not a log. An owner-controlled
transport must retain material independently before deployment. Reconcile
through the existing exact-context replay contract; do not rerun compute
or submit automatically. A failed response is not proof of rollback.

## Evidence and limits

Ordinary Linux regression uses the actual enrolled Core operations on
a disposable current-schema SQLite database and verified artifact store,
with mocked owner preflight and directory audit. The held process and
bounded exchange are real; cgroup controls/resource configuration are
simulated. Synthetic PVT viscosity scaling exercises real atomic fluid
draft persistence, not an engineering computation or NeqSim validation.
Tests cover preparation/input refusal, configuration/readback/placement
refusal, nonzero exit, simulated leftover descendants, owner recovery
failure, exact replay, lost receipt and invalid unlocked receipt, and
verify zero approvals.

A joined disposable native Ubuntu run with real distinct identities,
owner-pinned enrollment, actual scope and fixed Core channel remains
required. No new native job is dispatched here. A production launcher,
immutable trusted bootstrap, actual solver adapter, owner resource sizing,
durable retention, installed authorization and engineering acceptance
remain separately reviewed work. No CLI, schema, grants, installer,
production permissions, or approval behavior is changed.

Developer Guide (fixed sequence, trust boundaries), Test Cases
(regression vs qualification), Troubleshooting (cleanup/reconciliation)
planned; User Guide and Engineering Methods not affected.
