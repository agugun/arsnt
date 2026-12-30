# Worker descendant-scope completion gate

M0A #446 / #717. The existing worker exchange (#710) only proves
direct-child exit and pipe bounds. A future trusted supervisor must
also contain all descendants and establish scope completion before
submitting any output. This slice introduces the internal gate and
testable lifecycle contract, not an installed containment provider.

## Trusted scope contract

The owner-selected bootstrap must create an exclusive fresh scope,
prevent worker migration/escape, confirm the fixed worker is inside
before untrusted execution (for example using an independently
controlled start barrier), and keep supervisor and unrelated processes
outside. The scope adapter must be independently trusted and never
derived from worker data. It is one-shot: claim the verified binding
to the exact direct child once, report whether the scope contains live
processes, and terminate only that dedicated scope. Each method must
honor the supplied absolute monotonic deadline; synchronous Python
calls cannot interrupt a blocking adapter or establish its honesty.

`collect_scoped_worker_output` accepts only a confirmed claim, then
runs the existing bounded worker I/O collector. Return output only
after full pipe delivery, output EOF, successful direct-child exit and
a separately confirmed empty scope. A populated scope after successful
exit invalidates output, even if subsequent termination succeeds.
Unknown state is not proof of emptiness. There is no fallback to
direct-child-only results, guessed PIDs or process groups.

On any failure after a confirmed claim, attempt scope termination if
population is present or unknown, and verify emptiness within a
separate two-second cleanup deadline. Cleanup uncertainty produces
a distinct refusal; supervisor recovery is required before retry.
If binding is unconfirmed, only the exclusively owned direct child is
reaped; no unverified scope may be signaled. Independent supervisor
recovery is required. Existing direct-only collector remains available
for prior non-production fixture tests, not qualified containment.

## Candidate for owner review

Native Ubuntu Linux cgroup v2 is a possible implementation. The
kernel documents recursive live-process status through
`cgroup.events` (populated), and subtree termination through
`cgroup.kill` in an eligible non-root cgroup:
https://docs.kernel.org/admin-guide/cgroup-v2.html

A concrete deployment still needs independently selected dedicated
scope creation, race-free pre-execution placement, control file identity
and permissions, prevention of migration/escape, bounded control
operations, realistic resource limits, cleanup/reap and recovery.
No actual cgroup is created, selected or signaled by this slice.
Do not grant broad sudo, system manager or cgroup write permissions.
The maintainer must review the native invocation/containment design
before provisioning or activating it.

## Evidence

Tests use ordinary synthetic child processes and an injected simulated
scope adapter, checking independent claim, successful completion,
leftover descendants, wrong/failed/reused claim, abnormal exit,
timeout, unknown population, termination failure and cleanup deadline.
These tests establish gate logic only, not actual OS process isolation
or descendant containment. Actual Ubuntu containment qualification
requires a separate disposable suitable cgroup environment and
approved installation design. No engineering or production
authorization change.

Developer Guide (scope lifecycle), Test Cases, Troubleshooting planned;
User Guide and Engineering Methods unchanged.
