# Fixed internal fluid launcher job contract

Part of M0A's protected persistence boundary (#446, #707). This is an
internal contract for a future trusted supervisor, not an installed
launcher, proof of authorization, or public command.

## Two fixed operations

1. Choose an allowed workspace independently of the worker and select an
   already admitted input through a trusted channel. Create and retain a
   fresh generation ID and canonical job envelope independently of worker
   stdout. The input digest and size are derived from verified readback.
   Prepare checks the independent installed workspace identity and input
   bytes, commits the Core-owned preparation (including current revision
   snapshot), and returns the verified input bytes to the supervisor.
   Dispatch computation only after successful prepare.
2. Supply those exact bytes to the unprivileged modeler. After successful
   bounded computation and exit, submit the same retained control envelope
   separately from its output stream. Core matches workspace, generation,
   model and input digest to the retained preparation and verifies the input
   object again before consuming output. The existing bounded intake, seal,
   snapshot and atomic draft/outcome transaction remain authoritative.

The job format is canonical sorted compact ASCII JSON, schema
`arsnt.fluid-launcher-job.v1`, at most 4096 bytes. Fields are workspace
SHA-256, generation ID, model name, input SHA-256 and input byte size; field
names follow the implementation. No extra keys, command, path, operation,
revision override, or caller-supplied approval are accepted. Input is a
verified private-store content-addressed object, bounded to 4 MiB. The
trusted supervisor must choose the correct input, not accept a worker's
claim about it. A content digest is not source provenance or proof that
the worker actually used the input.

## Failure and retry

Retain the exact envelope across indeterminate responses. Repeated prepare
does not change the original revision snapshot; submit cannot implicitly
prepare or rebase a generation. An identical completed output returns the
durable existing receipt, not a second draft. Changed context, wrong
installed workspace, malformed envelope, missing preparation, missing or
corrupt input (including on exact replay), stale snapshot or changed sealed
output fails closed. The input object must remain available for recovery.
Existing handling of interrupted admissions and unreferenced objects
remains unchanged. The worker is never given the protected DB or store
descriptor by this contract; trusted transport must enforce that property.

## Deployment boundary

The deployment-layout preflight (#706) and this contract are independent
prerequisites. Neither is an OS authorization mechanism. A later candidate
must connect preflight, supervisor-owned control transport, verified input
delivery, bounded worker execution, successful-exit handling and fixed
Core operations under separate identities. The trusted installed workspace
identity and canonical job must come from protected control state, not
untrusted arguments, environment or stdout. Approve an owner-controlled
native Ubuntu invocation mechanism before installing or granting any
permissions; do not expose a general elevated CLI, arbitrary Python entry
point, or permanent server. Demonstrate refusal and recovery in the actual
candidate; this internal test is not deployment qualification, production
authorization, engineering approval, or complete provenance.

Record deployment and failure procedures in Developer Guide, Test Cases and
Troubleshooting when that candidate is qualified, and user-facing workflow
in User Guide only when available. No engineering-method change here.
