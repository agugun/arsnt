# Joined native enrolled fluid draft qualification

M0A #446 / #731. The native resource/scope lab recorded eight passing cases
in run 52733863490; #730 joined the fixed sequence using simulated scope
controls and mocked enrollment. This extension qualifies their composition
using actual OS identities, owner-pinned enrollment and actual cgroup v2
controls. No production adapter or permission is activated.

## Owner dispatch only

The existing manual-only `native-cgroup-lab` job on reviewed main and a
GitHub-hosted Ubuntu 24.04 disposable VM now requires **11 tests, zero skips**.
Do not run on a shared, self-hosted or production computer; never dispatch
without owner review/approval. No new automatic privileged job is enabled.
The eight previous scope/resource cases remain unchanged.

For each new test, the fixture owner creates one randomly named temporary
root-owned directory with safe ancestors, copies the fixed stdlib-only
Core source and two fixture scripts into its measured read-only bundle,
records their exact manifest and interpreter pin, and provisions a private
current-schema database/store for numeric non-root Core UID/GID 65532.
The fixed Core script runs as that identity with no supplementary groups;
its job comes from exact owner-selected synthetic input admitted through
the actual enrolled Core channel. The separate synthetic modeler uses
numeric UID/GID 65534, no supplementary groups, a fresh owner-pinned
scope, finite fixture-only resource ceilings and fixed trusted start
barrier. It receives verified input on stdin, not Core settings, job,
workspace or operation paths. The actual #730 sequence handles preparation,
startup, bounded collection, verified empty scope and submission.

The new cases assert:
- Protected DB/store read/write opens and bundle/manifest write opens are
  denied to the modeler. Direct fixed Core invocations under that identity
  fail identity audit. Successful actual joined sequence yields exactly one
  atomic draft, zero approvals, expected synthetic PVT scaling, and exact
  explicit receipt replay without another preparation or computation.
- A wrong independent manifest pin refuses prepare before the scope/child
  factory is entered; no preparation, version, outcome or approval created.
- A real live descendant in a separate session refuses otherwise valid
  worker output; scope population is checked after the gate and before
  fallback fixture cleanup. No submit call, version, outcome or approval;
  only the previously committed preparation remains.

Normal nonprivileged tests assemble a bundle under a temporary directory,
verify the exact manifest and canonical enrollment, load the copied Core
module in an isolated stdlib interpreter and confirm the fixture gate
refuses when not opted in. Normal runs skip all eleven native tests.

## Limits and evidence

The privileged fixture owner provisions only its fresh disposable test
paths and dedicated scope; no account creation, shared or parent cgroup
writes, grant, service, or production installation. The tested Core script
is a test-only fixed transport with finite subprocess timeout; captured
responses are small trusted-fixture outputs, not a general protected
transport or durable supervisor journal. The runner checkout, interpreter
and system libraries remain part of the trusted lab; source copying and
manifest checks are not a production secure boot or dependency attestation.
Resource ceilings qualify synthetic fixture behavior, not field sizing.
Actual fluid engineering compute/NeqSim, protected deployment and acceptance
authority are still pending. Prior eight-test evidence does not establish
this new integration; record the new owner-approved native run separately
with commit, run/job ID, results and limitations.

Developer Guide (joined native fixture), Test Cases (normal and native
qualification), Troubleshooting (identity/manifest/scope refusal) planned;
User Guide and Engineering Methods not affected.
