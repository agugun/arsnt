# Fixed enrolled Core process transport (#745)

M0A #446. Prior #742 actual native lab run 52798558289 passed 17 tests,
zero skips, including the distinct-UID owner-pinned run/reconcile case.
The existing Core transport there is fixture-only. This candidate replaces
that callback with a fixed internal one-shot channel; still no installed
launcher, OS broker or engineering authority.

## Developer Guide — candidate invocation

The trusted owner bootstrap uses `dispatch_fixed_owner_fluid_job` with
independently provisioned settings, authorization path and pin, explicit
finite Core transport deadline, and the existing owner-selected worker
factory and resource policy for run only. The fixed channel is constructed
from the measured authorization's exact job digest, never worker output.
Reconciliation needs no compute factory, job bytes, worker limits or
worker deadline; it uses only the exact ready journal material.

`FixedEnrolledCoreChannel` refuses non-root supervisor credentials,
unbounded deadlines, changed job, operation or payload. Before every
prepare/submit child, repeat the owner read-only enrolled layout audit,
including pinned manifest, interpreter, and workspace identity. No Core
database connection in the owner process. Use only the absolute measured
interpreter, isolated/no-site/no-bytecode flags, and fixed
`arsnt/core/fixed_core_entry.py` beneath the measured bundle. The entire
bundle file set must be measured; missing entry prevents execution.
No shell, PATH lookup, requester-selected script, settings, UID,
environment, operation or inherited journal descriptor. Child runs as
the independently enrolled non-root Core UID/GID, empty supplementary
groups, private umask, fixed working directory and minimal environment,
with only binary stdin/stdout pipes and discarded stderr. Root is a
candidate fixture/bootstrap identity, not an approved production decision.

The child exposes only prepare (one fixed marker byte) and submit (bounded
output bytes) to the trusted parent. Canonical independently selected
settings and exact canonical job are bounded arguments; no secrets or
worker result are command-line arguments. The child repeats the existing
Core identity, manifest, workspace and fixed-resource audits before
database access. The one-shot entry opens no other routes. Parent owns
bounded collection (4 MiB maximum, finite deadline), requires full pipe
delivery, nonempty output, clean exit and direct child reap. Prepare must
match the exact length and SHA of the admitted input; submit response is
canonical ASCII JSON, at most 1024 bytes after bounded collection, exact
locked receipt fields. No success from nonzero exit, malformed or unlocked
receipt. The existing sequence treats any failed submit as unconfirmed
and recovery retries only retained bytes. No fallback or auto retry.

The child cannot establish its own import integrity after execution;
the root-installed runtime and manifest must be independently trusted.
Same-Core-UID and host/administrator compromise, external library
provenance, mount changes and backup rollback remain out of scope.
The collection deadline begins after process creation; auditing/spawn
and root/OS failure are not hard real-time bounded. Direct-child reap
assumes trusted stdlib-only Core code with no spawned descendants; this
does not qualify arbitrary subprocess execution or a generic broker.
The channel does not add a privilege mechanism or authenticate a human.

## Test Cases / Troubleshooting

Local default tests exercise fixed subprocess argument construction with
mocked owner audit/spawn/collector, exact prepare response, constrained
receipt, invalid job/identity/deadline/output refusal and fixed entry
operation handling. Existing owner/worker/retention tests preserve the
previous contracts. The explicit disposable Ubuntu lab adds one actual
real NeqSim sample using the fixed owner dispatch and real separate-UID
Core child: direct modeler/root Core-entry refusal, real draft, exact
stored rows and retention, reconciliation via fresh Core child, one
compute and zero approvals. The reviewed-main workflow requires 18
tests and zero skips; this new case is pending native execution.

A failed prepare stops computation; a failed submit can be ambiguous.
Do not bypass pin or layout refusals, issue a replacement generation,
delete retained state, broaden user grants, or run the Core entry
manually as root. Use explicit exact authorized recovery, and investigate
unresolved retention separately.

No public CLI, sudo/polkit rule, persistent service, installer, owner
pin issuance/revocation or protected engineer exact-action authority
included. Actual deployment mechanism, permissions and topology require
a separate owner decision. Developer Guide, Test Cases, Troubleshooting
updates planned; User Guide and Engineering Methods not affected; no
master edits.
