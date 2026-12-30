# Real NeqSim JVM: disposable joined native qualification (#735)

Extends the historical synthetic qualification in
[Native enrolled fluid qualification](native-enrolled-fluid-qualification.md)
and the computation-only [black-oil adapter](blackoil-worker-adapter.md)
(#733/#734). The earlier native run proved synthetic computation, not the
actual thermodynamic engine. This slice is a test candidate only.

## Developer Guide — owner-selected bootstrap and runtime

The existing **manual-only** `native-cgroup-lab` workflow on reviewed main
uses a GitHub-hosted disposable Ubuntu 24.04 VM. Dispatch still requires
owner review and authorization. The workflow installs Java 17 and the
project's NeqSim dependency range in a separate target directory as the
unprivileged runner, logs resolved package and Java versions, and copies
the runtime into a fresh root-owned non-modeler-writable directory.
Neither pip nor the JVM executes as root. The existing stdlib-only Core
channel still runs as the separate Core UID/GID 65532.

The fixture's measured bundle contains the fixed JVM bootstrap and exact
adapter/engine/package source in addition to the existing Core code and
enrollment. The separately provisioned dependency tree is checked for
root ownership, regular files/directories and safe mode bits; dependencies,
host interpreter and Java installation are trusted lab inputs, not included
in the Core manifest or cryptographically attested. No production supply
chain claim is made.

The held child is UID/GID 65534 with no supplementary groups. It reads the
owner barrier before importing the adapter or consuming input. The owner
creates a private disposable modeler scratch/home and sets explicit JVM and
thread settings. The child inherits no Core path, job or privilege and
receives only the verified input bytes on stdin. A private non-inheritable
duplicate of the collector descriptor carries the complete artifact; FD 1
is redirected to discarded stderr before importing NeqSim so Java, native
and Python diagnostics cannot pollute the artifact. Failure returns no
artifact; this lab recognizes the existing engine's below-bubble-point
pressure refusal with a distinct nonzero exit status. All other failures
remain failures; no fallback computation or partial submit.

The already implemented joined supervisor configures and reads back the
fresh pinned cgroup before placing/releasing the held child. The lab JVM
profile is 2 GiB memory, zero swap, 128 tasks including JVM threads,
2 CPU cores of quota (200000/100000 us), 90 seconds collection, Java initial
heap 64 MiB and maximum heap 512 MiB, ActiveProcessorCount=2, and one BLAS/OMP
thread. These are provisional **fixture-only** bounds, not field model or
production capacity recommendations. The synthetic resource cases retain
their original small ceilings. No service, grants, installed public command
or acceptance route is added.

## Test Cases — evidence to collect

The manual job now requires **13 tests, zero skips**: the existing 11
native cases and two real JVM cases:

- The built-in example composition, explicit default separator, 20–400 bar,
  n=10, unchanged NeqSim black-oil computation. The actual separate Core
  and modeler identities, protected-open probes, actual cgroup and fixed
  joined sequence are exercised. Core independently validates and records
  one draft, persisted PVTO/PVDG/PVTW/DENSITY rows equal the actual artifact
  values, the existing demo bubble-point range holds, approval count is
  zero, and exact replay returns the same version without recompute.
- A valid-shaped request with minimum pressure 399 bar and maximum 400 bar
  invokes the actual engine, which refuses because minimum pressure is
  above its bubble point. The distinct pressure-refusal exit status must
  be observed, not merely a generic JVM failure. No submit call, version,
  outcome or approval; one prior preparation remains.

Both cases check recursive scope emptiness before owner fallback cleanup.
Read descriptor-bound CPU, memory and task event counters plus memory peak
before the owner removes the scope; require no OOM kill/task-limit event.
The successful case reports observed CPU usage and peak memory. Evidence
must be recorded with the exact reviewed main commit, run/job IDs, resolved
runtime versions, results and counters after an owner-authorized run.
No privileged result is claimed by this change alone.

Ordinary tests use fake Python/native stdout writers to test descriptor
isolation, closed barrier, specific pressure refusal and empty output
on failure, and verify the copied actual engine and adapter manifest.
No ordinary test changes UID, creates cgroups or runs privileged code.

## Troubleshooting and scope

If the runtime, controller, owner pin, JVM, output, deadline or cleanup
cannot be verified, the job fails rather than skipping or falling back.
The owner checks recorded package versions, exit status and cgroup counters
on the disposable VM; do not weaken controls or reinterpret a preparation
as a draft. The lab-specific pressure-refusal status is not a general
production diagnostic protocol. The actual engine methods are unchanged,
and field accuracy, engineering QA/QC acceptance, protected source/tuning
evidence, installed launcher authority and durable supervisor retention
remain separate gates.

Documentation review: Developer Guide, Test Cases and Troubleshooting
planned; User Guide and Engineering Methods unchanged. This design note
is not an edit to the five Google Docs working masters.
