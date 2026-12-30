# Owner-pinned retained fluid dispatch (#741)

M0A #446; follows #740's recorded native lab (run 52788085560,
16 tests, zero skips). This is an internal, uninstalled owner bootstrap
candidate, not a new operational permission or engineering authority.

## Developer Guide — exact action

The already trusted Linux root bootstrap selects an independent
authorization path and SHA-256 pin, enrolled Core settings (including
their separate manifest pin), fixed Core channel, and fixed resource
policy/held worker factory. Root is the proposed candidate supervisor
for this experiment only, **not** the Core writer or a decision to
install a root-running application. The authorization file is measured
once from a no-follow descriptor walk of root-owned non-writable
ancestors; root-owned regular single-link file, bounded to 4096 bytes.
The independent pin must match the measured bytes; its own secure
provisioning remains an owner bootstrap responsibility.

The record is canonical compact sorted ASCII JSON, exact fields:

- schema: `arsnt.owner-fluid-dispatch.v1`
- operation: `run` or `reconcile`
- manifest_sha256, workspace_sha256, job_sha256: lowercase 64-hex
- generation_id: lowercase 32-hex
- retention_path: canonical absolute, independently owner-selected path

No arbitrary operation, executable or role selector. The private
retention directory must be independent of the authorization,
interpreter, bundle, and Core workspace trees. Its ancestry must be
root-controlled and final directory root:root 0700. The supervisor has a
descriptor open throughout the operation. Core and modeler processes
must not inherit it. The existing durable reservation/ready mechanism
remains responsible for one computation per generation in this journal.

A separate read-only owner enrollment audit checks actual root real,
effective and saved UID/GID and no non-root supplementary group, exact
pinned installed bundle, interpreter and private Core layout; compare
the measured workspace digest to the authorization before dispatch.
The existing Core audit still checks actual distinct non-root Core
credentials at every prepare/submit, unchanged. Root never opens the
database through the enrolled Core operations.

Run requires the separately retained canonical job bytes; all job digest,
workspace and generation fields must agree before reservation. The
existing retained worker sequence prepares, computes, verifies cleanup,
retains exact output and submits it. Reconcile accepts **no** job,
worker factory, deadline or limits. Load only the authorized generation
from the private journal, compare its exact job SHA/context before
submission and return the same locked receipt contract. No automatic
recovery or fallback to an unretained path. A changed operation requires
a separately selected root-owned record and independent matching pin.
No new approval, acceptance, or baseline state is written.

## Test Cases and Troubleshooting

Default local mocked owner layout tests use actual temporary retention
records and cover exact parsing, malformed/pinned/changed job,
manifest/workspace, operation, overlapping directory, non-owner entry
refusal, missing ready state and wrong retained job SHA. The existing
manual native workflow adds one actual root-owned authorization case
(17 tests required, zero skips): denied Core/modeler policy read and
direct owner dispatch, invalid pin, writable policy and non-private
journal refusal before any prepare, real separate-UID enrolled synthetic
draft, repeated run refusal, changed operation requires new pin, exact
reconcile with one computation and zero approvals. Native test not yet
executed on this change; actual prior NeqSim recovery remains separate
recorded evidence.

Refusal never authorizes a new generation; retain records for explicit
owner investigation. Do not recreate a journal, rotate workspace
identity, supply a new generation, edit a record or relax file modes
merely to get past a refusal. An exact owner-authorized reconciliation
may be chosen only when a valid ready record exists. A changed manifest
requires an explicit new matching record and independent pin.

## Remaining qualification

No OS invocation broker, installed bootstrap, full runtime integrity,
owner pin issuance/revocation mechanism, caller authorization,
authenticated transport, rollback protection, production deployment,
or independent engineer exact-action confirmation is introduced.
This is not a generic privileged interface: the internal Python
parameters are supplied only by the trusted bootstrap, never a modeler
request. In particular the channel and worker factory are trusted
implementations, not dynamically selected code. The authorization file
and SHA values are identities, not bearer tokens. The root directory
namespace, retention lifecycle and same-UID root remain trusted;
replacing/rolling back the journal, host compromise or arbitrary root
changes are not prevented. No public CLI, installer, sudo/polkit rule,
OS permission change or engineering acceptance. Native qualification
is a separate explicit reviewed-main dispatch.

Docs: Developer Guide, Test Cases and Troubleshooting planned; User
Guide and Engineering Methods not affected; no master edits.
