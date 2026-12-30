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

- `schema`: `arsnt.owner-launch-profile.v1`
- `profile_id`: independently owner-generated 64 lowercase hex
- `settings`: exact enrolled Core settings (bundle/interpreter/workspace,
  manifest pin, Core UID/GID and distinct modeler UID)
- `workspace_sha256`: exact enrolled workspace digest
- `retention_path`: canonical absolute private independent journal path
- `operations`: exactly `["run"]`, `["reconcile"]` or
  `["reconcile","run"]` (draft routes only)
- `limits`: exact existing finite `WorkerResourceLimits` fields,
  verified page alignment and allowed ranges
- `worker_timeout_seconds`, `core_timeout_seconds`: owner-selected
  integer 1–120 seconds, not sizing defaults.

The profile and journal must be independent of each other, interpreter,
bundle and Core workspace. The owner provisions one profile directory
per enrolled workspace and retains its pin outside untrusted request
channels. The root supervisor remeasures each invocation and holds a
nonblocking exclusive lock on the open profile directory descriptor
through the exact authorization issuance, dispatch and cleanup. Busy
means refuse, not queue, retry or fall back. This is a cooperating
owner-process lock, not host/admin protection or a global all-profile
lock. No runtime grants or profile path/pin from worker or caller data.

For a run, the trusted bootstrap selects an already admitted exact
canonical job and fixed held-worker implementation. Workspace identity
must match the independently verified profile/enrollment. The profile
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
refusal, one computation/draft and zero approvals. Native case pending.
Earlier real NeqSim fixed-channel case remains in the same suite.

## Remaining deployment work

This profile is not an installed privilege broker, CLI, permission
grant, or public input selection endpoint. The trusted job admission,
unique generation provisioning, concrete fixed worker/cgroup provisioning,
installed interpreter and dependency integrity, actual owner profile
provisioning and independent pin retention, operator scope and OS
invocation mechanism require further qualification. No sudo/polkit
configuration, accounts, services or production installation changes.
Protected engineer authentication/display and exact-action acceptance
remain disabled and separate. Developer Guide, Test Cases and
Troubleshooting planned; User Guide and Engineering Methods not
affected, no master edits.
