# Verified launcher job integration rehearsal

M0A #446 / #713, following #708 and #710. The existing disposable
prepared-generation supervisor fixture previously supplied a trusted
input digest but did not exercise verified input admission or the fixed
launcher job contract. The revised fixture joins the merged contracts
without introducing a production dispatcher or a privilege mechanism.

## Sequence (synthetic test only)

1. Fixture owner selects input bytes and separately supplies their expected
   digest and generation/model/workspace context. A fixed Core-identity test
   program admits those bytes and calls `create_launcher_job` from the
   verified receipt. The test supervisor retains the canonical job in a
   fixture-owner-controlled read-only file. This file is not a capability,
   secret, or authentication credential.
2. A separate fixed Core prepare invocation takes no request on stdin.
   It reads the retained job and calls `prepare_launcher_job` with the
   independently set workspace identity. Only verified exact input bytes
   are returned, after preparation commits.
3. Supervisor delivers the exact returned bytes to the fixed modeler
   process using `collect_worker_output`. Input and output are bounded;
   failed, incomplete or timed-out compute is not submitted.
4. Fixed Core submit reads the same retained job separately from worker
   output and invokes `submit_launcher_job`. Independently verified input,
   retained context, snapshot, output seal, and final draft transaction
   remain authoritative. No acceptance records are created.

## Negative and recovery evidence

Existing test-only same-UID and opt-in Ubuntu distinct-UID sequences now
exercise refusal of unprepared submit, unexpected prepare request, wrong
workspace, changed retained model identity, malformed/oversize output,
failed computation, corrupted input before submission, missing input on
exact retry, and changed sealed output. Exact replay returns the existing
draft receipt. The Ubuntu fixture additionally attempts direct invocation
from the modeler identity and mutation of retained job/config/code, DB,
store and live database sidecars. Root fixture mutations are deliberate
negative tests only, not supported operator actions.

Restore checks copy the consistent database backup, exact retained job,
and both original verified input and output objects; restore does not
recreate the input through a new admission. Exact replay must return
the existing receipt. This is fixture backup/replay evidence, not
rollback resistance or authorization for workspace relocation.

## Limits

The disposable test supervisor uses synthetic independently fixed
workspace identity, not the pending installed enrollment preflight
(#712). It runs fixed test scripts and is not a production invocation
interface. It does not qualify actual installed executable/import
provenance, owner authorization, process-tree containment, operator
permission provisioning, or field-model computation. The same-UID
fixture is process-mechanics evidence only. Actual distinct-UID CI
results are recorded separately.

Developer Guide (integration), Test Cases (qualification evidence), and
Troubleshooting (exact recovery/refusal) planned for the qualified
launcher; no User Guide or Engineering Methods change.
