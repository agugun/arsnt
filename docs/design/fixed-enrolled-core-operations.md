# Fixed enrolled Core operations

M0A #446 / #715. Connect owner-pinned enrollment (#712) with fixed job
prepare and submit (#708), independently of #714. This is an internal
Core adapter, not a user-accessible or installed invocation service.

## Fixed operations

Trusted owner bootstrap constructs frozen `EnrolledCoreSettings` from
independently managed manifest pin, bundle/interpreter/workspace paths,
and Core/modeler identities. The job envelope is retained through a
trusted channel. Neither settings nor job may originate from workers.

Each of `prepare_enrolled_job` and `submit_enrolled_job` reruns
`audit_enrolled_workspace` and compares the decoded job workspace to
the measured enrollment digest before opening the protected resources.
Then the adapter rechecks the private workspace directory and fixed
objects, opens the exact `store` directory descriptor, and opens only
`model.db` in the enrolled workspace using SQLite URI mode=rw. There
is no caller-selected database, store, SQL, or operation resolver.
No database creation, upgrade, migration or backup is attempted.
SQLite current user_version and no pending migrations are required;
foreign keys and existing busy timeout are enabled. This is a structural
schema readiness check, not a complete database content validation.

The existing Core job contract prepares the retained snapshot, returns
verified input, and checks input, context, seal, latest snapshot and
atomic draft outcome on submit; exact replay returns the existing
receipt. Core owns and closes the connection and store descriptor for
each invocation. Refusals must not be reported as successful outcomes.

Input selection/admission and owner setting provisioning remain separate
trusted operations; this adapter does not expose those operations or
launch the modeler. Future trusted supervisor must ensure successful
bounded computation and no worker access to resources before submit.

## Boundary and limitations

Path and owner checks are point-in-time; SQLite resolves its own fixed
path internally. Existing model.db inode is checked before and just
after connection open. This does not attest SQLite's native file
descriptor or protect against adversarial root or same-Core-UID writers.
The root-managed ancestors and Core account must remain trusted; no
installation changes, privilege transitions, worker/descendant
containment or production acceptance/approval route are included.
Keep exact retained job and input/output objects for retry; changed
enrollment requires an explicit owner recovery decision.

Local tests exercise actual private resources with mocked enrollment
preflight and ancestor walk, intentionally not a DAC claim. The existing
disposable Ubuntu UID workflow adds an actual enrolled Core invocation
fixture: owner-selected synthetic input, real Core prepare/submit,
wrong pin and wrong UID refusal, new enrollment mismatch, exact replay,
and zero approvals. CI evidence is recorded separately. No field-model
or actual desktop deployment qualification is claimed.

Developer Guide (integration), Test Cases, and Troubleshooting planned;
User Guide and Engineering Methods not affected.
