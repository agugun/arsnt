# Manual native cgroup qualification lab

M0A #446 / #721. The adapter (#720) and scope completion gate (#718)
are merged. Ordinary regression exercises both using simulated controls.
Actual cgroup evidence requires a separate disposable native Ubuntu VM.

## Owner-dispatched qualification

The new native-cgroup-lab workflow is manual only and restricted to
reviewed main and GitHub-hosted Ubuntu 24.04. It has read-only repository
permissions, no persisted checkout credentials, five-minute job bound,
and an explicit runner-environment check before fixture root execution.
Do not dispatch on a shared, self-hosted or production computer. Owner
reviews/merges this PR and approves the manual workflow run. The workflow
fails on any skip, failure or missing case. No host cgroup operation has
been executed during development.

The root test fixture creates a randomly named dedicated scope on the
disposable VM only, retains the directory descriptor and device/inode,
and never writes the parent scope's membership or termination controls.
The synthetic modeler runs as numeric non-root UID/GID 65534, without
supplementary groups; the trusted fixed script blocks on a private
one-byte pipe before executing its synthetic body. The supervisor places
only its actual held child into its freshly created scope, records
membership through the candidate, then releases the barrier. The
existing gate handles bounded I/O and scoped completion. Fixture cleanup
uses only the pinned newly created scope, never guesses a scope or PID.

Cases:
- successful output and confirmed empty scope;
- child leaves a live descendant in a separate session: refuse output
  and verify scope cleanup;
- nonzero direct worker exit: refuse;
- deadline exceeded: refuse and confirm scope emptiness;
- worker cannot open scope/ancestor membership or kill controls for
  writing (open probe only; no attempted migration to the parent).

The simulated regression additionally exercises the two merged modules
together without OS scope claims.

## Qualification limits

A passing manual run establishes actual synthetic cgroup mechanism
evidence on that runner only. It is not installed native desktop
qualification or proof of a hostile-worker-safe general bootstrap.
Fixed trusted test code executes the barrier; actual installed
interpreter/code integrity, privilege boundary, resource limits,
migration policy, root-managed enrollment, field-model runs and
engineering authorization remain separate. No production permission,
account, service, or launcher activation changes are introduced.
The maintainer must approve the real native invocation mechanism
before deployment.

Developer Guide (qualification), Test Cases and Troubleshooting planned;
User Guide and Engineering Methods unaffected.
