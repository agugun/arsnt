# Descriptor-bound cgroup v2 scope candidate

M0A #446 / #719, following #717. The internal candidate structurally
implements the worker-scope protocol from #718 without importing that
pending module. No installed adapter is active; no public route invokes it.

## Owner prerequisites

The future owner-reviewed bootstrap must create or select a **new,
exclusive, non-root domain cgroup v2** for one worker job, independently
retain its device/inode identity and open its directory descriptor. The
trusted supervisor and all unrelated processes must be outside it.
Prevent worker migration, delegation, access to cgroup controls, and
scope repopulation or replacement by concurrent actors. Supervisor
must own the unreaped fixed child, have the same PID view as the
control reads, and hold it behind an independently enforced
pre-execution barrier until placement is recorded. The adapter does
not create/select a cgroup, place/launch/stop a process, set resource
limits, prove the barrier, or grant permissions. Root/owner and
trusted supervisor integrity are prerequisites, not results.

## Control candidate

`CgroupV2WorkerScope` duplicates the independently supplied directory
descriptor (not a request path), compares exact device/inode, checks
root ownership and no group/other write or special mode bits. It uses
the kernel descriptor mount ID and mountinfo to require cgroup v2.
Control file opens are relative, fixed-name, no-follow and noninheritable;
root-owned regular control files must be on the same mount/device.
Refuse layouts without normal domain type, empty process scope or
available writable termination control; checking the kill control opens
it without writing. No cgroup.procs write or migration API exists.

Before untrusted execution, `record_placed_worker` checks the exact sole
direct worker PID and populated status. Successful one-shot
`claim_bound_worker` permits scope population observations and explicit
termination. A wrong/failed claim is not reusable. Population must be
unambiguous; malformed, unknown or oversized reads fail closed. The
only termination write is the kernel-defined value to the fixed
`cgroup.kill` file in the pinned scope, after a confirmed claim and
at most once. Closing descriptors never implicitly signals anything.
A failed or uncertain placement/cleanup requires owner recovery.
Controls check the monotonic deadline before/after operations and
bound bytes; synchronous kernel calls are not interruptible by these
checks. Native qualification must establish operational deadlines.

Kernel reference (Linux 6.13 admin guide):
https://docs.kernel.org/6.13/admin-guide/cgroup-v2.html
The recursive populated status and scoped kill semantics are the
candidate basis; the actual Ubuntu kernel and permission model must
be verified in the qualification environment.

## Evidence and next gate

Tests cover strict parser, mount identity, actual normal-filesystem
rejection, empty domain scope, exact placement, failed/repeated claim,
wrong membership, termination access, closure and deadline behavior.
Lifecycle control operations are simulated. No real cgroup creation,
migration, signal, permission changes or field-model execution was
performed. After #718 merges, connect the adapter to the completion
gate in a disposable environment with dedicated owner-reviewed
scope provisioning, race-free placement, migration refusal, resource
limits and real descendant cleanup tests. Approve the narrow native
bootstrap mechanism before installation or permission activation.
A cgroup candidate is not a general elevated CLI or server.

Developer Guide (scope lifecycle/installation), Test Cases and
Troubleshooting planned; User Guide and Engineering Methods unchanged.
