# Owner-pinned workspace enrollment

M0A #446 / #711. The layout-only measurement (#706) and fixed job
contract (#708) are not in themselves an installed authority. This
internal follow-up derives the independently installed workspace identity
from verified enrollment data, not from worker arguments.

## Candidate format and preflight

The owner-controlled bootstrap must independently retain the expected
manifest SHA-256, absolute bundle/interpreter/workspace paths and enrolled
Core UID/GID and modeler UID. None may come from worker input, environment
or output. The new `audit_enrolled_workspace` refuses absent or malformed
pins and checks the measured manifest against the pin before relying on
its entries. A freshly rehashed bundle is not accepted with an old pin.

The manifest's `workspace.json` is measured exactly once during the
existing root-owned bundle walk. Retain only the bounded verified contents
(no second unchecked open). Parse canonical compact sorted ASCII JSON,
maximum 4096 bytes, exact fields:

- schema: `arsnt.launcher-workspace.v1`
- enrollment_id: owner-selected unique lowercase 64-hex value
- workspace_path: exact canonical absolute path
- core_uid, core_gid, modeler_uid: non-root integer identities, Core and
  modeler UID distinct

Configured workspace path and identities must match independent bootstrap
values. Existing layout/interpreter/actual Core identity/private workspace
checks must pass. Then the SHA-256 of exact enrollment bytes is the
`workspace_sha256` supplied independently to the job contract, never
selected by the modeler. No file path or enrollment fields may be selected
from worker stdout. Existing `audit_deployment_layout` remains layout-only
and does not produce this identity or permit dispatch.

## Identity stability and limits

An approved code-only bundle update changes the manifest pin but preserves
workspace identity when enrollment bytes are unchanged. Changing the
enrollment ID, path, or enrolled identities changes workspace identity;
do not silently re-enroll, migrate old generation bindings or treat a
restored/copied DB as the same workspace. Owner-controlled relocation,
backup/rollback protection, and explicit migration/recovery policy require
separate decisions. Enrollment ID uniqueness and pin retention must be
established by the actual owner bootstrap; this contract does not generate,
store or authenticate them.

Manifest pinning and point-in-time DAC/layout measurement do not establish
interpreter/import provenance, prevent privileged host changes after
measurement, verify database content or attest execution. No public
launcher, actual installed permissions, privileged invocation mechanism,
modeler process containment or engineering authorization is introduced.
The candidate supervisor must bind these results to exact trusted
descriptors and the fixed prepare/submit and bounded worker I/O contracts
before deployment qualification.

## Evidence and documentation

Pure parser regression and existing disposable Ubuntu distinct-UID
fixture tests cover canonical form and fields, pinned manifest mismatch,
incorrect envelope/path/identity, code update stability with a new owner
pin, excessive config size and wrong actual UID. Actual CI results remain
separate. Developer Guide (enrollment and preflight), Test Cases
(qualification evidence) and Troubleshooting (pin/identity/recovery)
planned; User Guide and Engineering Methods not affected.
