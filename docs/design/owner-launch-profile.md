# Owner-managed one-shot launch profile (#749)

Parent M0A #446. Prior #746 native qualification passed 18/18 with
zero skips on fbbc28cd3970821e2f19337c4522cd27e578c0a2 (run 52804480297).
The maintainer approved investigation of a one-shot owner-managed
launcher: provision once, initiate routine drafts without repeated
administrator approval, no persistent service or unrestricted elevated
command, explicit independent engineering acceptance.

## Developer Guide — policy and exact authorization

This is the internal **uninstalled** lifecycle candidate. A trusted
bootstrap selects a private root:root 0700 profile directory with
root-owned safe ancestors and an independently provisioned SHA-256 of its
fixed `profile.json`. The profile is canonical bounded ASCII JSON
(16 KiB maximum), with exact fields:

- `schema`: `arsnt.owner-launch-profile.v2` (#755; v1 refused)
- `profile_id`: independently owner-generated 64 lowercase hex
- `settings`: exact enrolled Core settings (bundle/interpreter/workspace,
  manifest pin, Core UID/GID and distinct modeler UID)
- `workspace_sha256`: exact enrolled workspace digest
- `retention_path`: canonical absolute private independent journal path
- `runtime_path`: independent owner-managed absolute runtime tree path
- `runtime_manifest_sha256`: exact owner-pinned managed runtime manifest
  digest; settings' interpreter must be `<runtime_path>/bin/python3`
- `operations`: exactly `["run"]`, `["reconcile"]` or
  `["reconcile","run"]` (draft routes only)
- `limits`: exact existing finite `WorkerResourceLimits` fields,
  verified page alignment and allowed ranges
- `worker_timeout_seconds`, `core_timeout_seconds`: owner-selected
  integer 1–120 seconds, not sizing defaults.

The profile, journal, managed runtime, bundle, and Core workspace must
be independent of each other. The owner provisions one profile directory
per enrolled workspace and retains its pin outside untrusted request
channels. The root supervisor remeasures each invocation and holds a
nonblocking exclusive lock on the open profile directory descriptor
through the exact authorization issuance, dispatch and cleanup. Busy
means refuse, not queue, retry or fall back. This is a cooperating
owner-process lock, not host/admin protection or a global all-profile
lock. No runtime grants or profile path/pin from worker or caller data.

For a run, the trusted bootstrap selects an exact admission record
and fixed held-worker implementation (see protected job admission below).
Workspace identity must match the independently verified profile/enrollment. The profile
selects all resource limits, Core settings and deadlines. The supervisor
creates the existing exact authorization record, publishes under the
profile directory using no-replace staging/link, file sync, exact
readback and directory sync. The record's identity is derived from
operation, generation and exact job SHA. An existing complete identical
record can be reused; conflicting or incomplete records refuse. The
retained generation journal still permits only one new computation.

For reconciliation the trusted bootstrap chooses an exact generation,
not a job or output. Load only valid ready material; select the separate
reconcile authorization and invoke the fixed owner/Core channel, with
no compute parameters. Neither operation grants engineering acceptance.
The earlier internal lower-level dispatch remains available to trusted
test/owner code; an installed launcher must expose only the profile
route, never directly invoke a stale authorization record as a bypass.

## Owner revocation

`revoke_launch_profile` takes the same independently pinned directory,
obtains the same exclusive lock, and publishes a fixed `revoked`
tombstone with file and directory sync. Any existing marker (even
incomplete) refuses future run **and** reconciliation. A busy profile
refuses revocation rather than pretending to cancel a running job.
Revocation never deletes retained evidence or existing issued records.
A repeated revocation is safe. No in-place reactivation, mutable flag
or automatic new policy. An owner who needs later recovery selects a
new independently approved/pinned profile against the original journal;
never bypass a revoked profile or recreate a reservation. The owner must
not swap directories, remove tombstones, restore older copies or grant
access to profile or journal. Root compromise, rollback, filesystem/mount
changes and noncooperating root processes remain outside this candidate.

## Developer Guide — protected job admission (#753)

The uninstalled trusted bootstrap calls `admit_profile_fluid_job` with
the independently pinned profile, already selected model name, exact
bounded input bytes and an independently retained Core artifact receipt.
The profile lock covers admission; the run route must be enabled and
enrollment is remeasured. The owner compares the input length and SHA-256
to the receipt, generates one random 128-bit generation ID internally and
constructs the canonical launcher job. This is input identity, not caller
authentication, proof of origin, or engineering validity. The admission
does not open the Core database or store; Core prepare independently
verifies the actual stored input object before work.

The fixed `admission-<generation_id>` record in the private profile
directory contains a versioned canonical JSON envelope, the exact profile
SHA-256 and canonical job object. It is published without replacement,
read back, file/directory synced and retained at mode 0400. Existing
generation records refuse rather than retry with a new ID. The result is
the exact generation and record digest for independent bootstrap retention,
not a bearer token. The bootstrap must retain that identity independently
from request channels. The record contains identity metadata, not input bytes.

`run_profile_fluid_job` now requires this `AdmittedProfileJob` reference;
the old raw job argument is removed. Under the same profile lock it
reopens only the fixed record name, verifies its read-only mode, exact
digest, canonical form, embedded profile pin, generation and workspace,
then issues the existing exact authorization and dispatches. Missing,
changed, cross-profile or revoked records refuse without preparation or
compute. Direct low-level owner/test routes are not installed entry points.
The durable supervisor reservation still refuses repeat execution of an
already reserved generation, including after response loss. Reconciliation
continues to use only retained ready material and never recomputes.

Each new admission is a distinct intentional bootstrap action, even if
input bytes are identical. This does not deduplicate semantic requests or
allow re-admission as retry. If durable publication is unconfirmed, stop
and investigate the owner directory; never rotate the generation or
recreate the journal to bypass a refusal. The single independently managed
journal per workspace remains required. There is no new public intake,
operator authority, installer or OS permission grant. The input receipt
channel, bootstrap selection and independently retained pins remain
trusted prerequisites; this change alone cannot authenticate them.

## Developer Guide — fixed managed runtime selection (#755)

The v2 profile pins both the existing complete Core bundle and a separate
managed runtime manifest. There is no caller-selected interpreter: its
canonical path is fixed to `<runtime_path>/bin/python3`. The owner must
provision an immutable, root-controlled tree independently and hold the
manifest digest within the pinned profile. `<runtime_path>/manifest.json`
uses canonical ASCII JSON schema `arsnt.owner-managed-runtime.v1`, with
exact `files` entries mapping relative paths to SHA-256 and byte size.
`bin/python3` is mandatory, nonempty, executable and readable by the
other enrolled identities. Limits: 1 MiB manifest, 4,096 files, 256 MiB
per file, 512 MiB total, existing path depth and segment constraints.
No automatic manifest generation, updates, symlinks, hardlinks, unlisted
files/dirs, group/other-writable paths or alternate executable are allowed.
These are protective candidate limits, not production sizing guidance.

Every admission, run and reconciliation checks the pinned exact tree
through root-controlled descriptor paths before enrollment/authorization
or Core/worker work. The existing fixed Core transport independently
remeasures the bundle and actual interpreter bytes before each child.
Revocation remains possible when the runtime is damaged: it does not
require executing or validating that runtime. No fallback to an ambient
interpreter or legacy v1 profile. The previous experimental v1 format is
refused; owner must explicitly provision/pin a separate v2 profile after
review. Preserve the original journal and exact retained recovery material;
do not re-admit old generations merely to get past a refusal. Previously
admitted record pins are profile-specific and cannot be reused across a
new profile pin. No production profiles are migrated by this change.

This measures **only the managed tree** and fixes the selected interpreter
identity. It is not full process/runtime provenance: the already running
owner bootstrap, host loader, system libraries, host Python stdlib and
external JVM/dependency/import resolution remain trusted prerequisites.
It does not install a launcher, choose an operator, impose arbitrary
worker factory behavior, attest the host, or give engineering acceptance.
The owner must not replace/rollback the runtime tree during use; hostile
root and filesystem/mount changes are out of scope. A real installed
bootstrap must independently qualify its actual runtime/import closure,
fixed worker selection and OS-level invocation.

## Test Cases and Troubleshooting

Default tests use actual private temporary records and Linux advisory
locks with mocked owner identity/root layout measurement and dispatch:
strict format and bounds; exact issue/readback/reuse; pin/job/workspace
mismatch; operation restriction; unready recovery; conflicting record
refusal without replacement; busy lock and revocation. The reviewed-main
manual disposable Ubuntu lab adds an actual owner profile case (19
required tests, zero skips): Core/modeler cannot read/create profile
state, wrong pin refuses before work, actual fixed Core synthetic draft
with profile-selected ceilings, exact reconciliation, in-flight busy
revocation refusal, durable tombstone and subsequent run/reconcile
refusal, one computation/draft and zero approvals. Reviewed-main #750
run 52811949926 passed 19/19 with zero skips (NeqSim 3.32.0). The #753
suite required 20 tests, zero skips: extends the existing lifecycle
case to admit a new generation, reject repeat execution and admission
after revocation; adds an actual private record access and input/record
substitution refusal case. Reviewed-main #754 run 52821173474 passed
20/20 with zero skips. #755 adds local actual-tree measurement tests
(owner identity and ancestors mocked) and changes the existing native
profile fixtures to use a byte-exact copied system Python executable in
the managed runtime tree for the fixed Core/worker child. A new native
case checks actual distinct-UID write denial, unlisted/nonexecutable/changed
runtime refusal before compute, and revocation despite runtime damage.
The reviewed-main manual lab now requires 21 tests / zero skips; native
#755 qualification is pending. Earlier real NeqSim fixed-channel cases
remain in the same suite and are not a full runtime provenance proof.

## Remaining deployment work

This profile is not an installed privilege broker, CLI, permission
grant, or public input selection endpoint. Protected owner admission and
generation provisioning still require a trusted receipt/selection channel.
Concrete fixed worker/cgroup provisioning, installed bootstrap and
host/dependency/import integrity, actual owner profile
provisioning and independent pin retention, operator scope and OS
invocation mechanism require further qualification. No sudo/polkit
configuration, accounts, services or production installation changes.
Protected engineer authentication/display and exact-action acceptance
remain disabled and separate. Developer Guide, Test Cases and
Troubleshooting planned; User Guide and Engineering Methods not
affected, no master edits.
