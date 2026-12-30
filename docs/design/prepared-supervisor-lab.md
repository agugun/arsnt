# Prepared generation supervisor rehearsal (#703)

Depends on #701/#702. Extends #697/#700's UID fixture to the actual
retained-context path. Candidate internal operation, not production
installation, privilege setup, authentication or acceptance.

## Sequence

Supervisor independently selects a protected generation and workspace,
then prepares exact context and input digest before scheduling computation.
The test supervisor derives an input digest from synthetic tabular input
and a numerical scale factor; fixed test-only Core preparation child has
no input or output artifact. Modeler child executes a small synthetic
numerical transformation, under a distinct non-admin UID in the opt-in
lab. Supervisor collects stdout to EOF under a byte bound and deadline,
checks worker exit success before forwarding any bytes. There is no output
digest in the initial trusted configuration. This does not verify a real
solver, worker execution provenance, dynamic input capture or field model.

Internal submit_prepared_fluid_once reads only bounded artifact bytes,
with no writer lock held while waiting for EOF. It requires the retained
preparation under the writer lock; fresh stale/unprepared outcomes and
malformed envelope are refused before publication. Core measures digest,
admits bytes, seals via #701 and invokes the fixed guarded persistence via
#697 and #695. Existing seal retry checks identical content; changed
output refuses before publication. Actual numerical/legacy validation is
still in the final transaction. Concurrent competing seals can leave an
orphan object but only one immutable seal; no automatic rebase.
A sealed invalid numerical artifact cannot be replaced; create a new
generation explicitly. A failed final commit may leave a valid seal but
no draft/outcome: identical retry can finish it, never change artifact.
An unknown response is not proof of rollback. Missing/corrupt retained
artifact is refused. No new schema or workflow interface.

## Disposable process fixture

The new lab creates root/same-user-owned readonly test-only code/config,
a private Core database/store and fixed scripts for Core prepare, modeler
compute and Core submit. Supervisor chooses commands and identities,
absolute interpreter, isolated Python mode, environment, closed inherited
FDs and deadlines. The modeler is not passed database/store paths to
compute; the successful worker stdout is bounded and forwarded as data.
Root lab checks real/effective/saved Core identity/groups inside its
workers, rejects modeler direct prepare/submit, and tests direct
DB/store/config/code/WAL/SHM/backup access refusal. It verifies one actual
draft, one sealed preparation, one generation outcome, zero approvals;
the exact numeric change is stored. Rejected empty/malformed/oversized
output, failed modeler exit and different output replay leave no extra
draft or replacement. Repeat exact output after restoring a consistent
SQLite backup plus admitted object into a new fixture; no rollback
resistance or coordinated production backup claim.

The existing Ubuntu UID CI job now runs both opted-in test classes, failing
on skipped tests. Root provisions only a disposable container fixture.
Default non-root Debian local run: one new process test and two focused
unit tests passed, 87 targeted tests passed, two opt-in Ubuntu cases
skipped, compileall passed. Dedicated CI evidence pending.
New path requires actual Ubuntu container results before claiming
distinct-UID evidence; native desktop qualification remains separate.

## Remaining deployment gates

This is not a trusted installed supervisor. Need owner review of a
concrete one-shot launch mechanism and privilege scope; independently
protected input selection, identity provisioning, installation and
dependency integrity; cancellation, real process resource control,
backup/restore rollback detection; additional minimum Core operations and
no-AI engineering UAT. Native Ubuntu first, no broad elevated CLI or
permanent service; WSL deferred. Engineer-specific exact-action
authentication and protected approvals are separate. No actual account
or privilege configuration change.

Docs: Developer Guide (supervisor design), Test Cases (two UID flow,
failure/recovery), Troubleshooting (unknown outcome) planned; User Guide
after deployment qualification, Engineering Methods not affected. No
master edits.
