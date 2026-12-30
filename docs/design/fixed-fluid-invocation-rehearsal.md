# Fixed-operation local fluid draft invocation rehearsal (#697)

Status: internal candidate, **not a supported protected deployment**.
Follows #679, #682, #685 and merged #695/#696. Owner direction is native
Ubuntu first, local/offline, no additional persistent service, WSL2 deferred.
No provider, protected decision, sudo/polkit installation, runtime permissions,
public CLI/MCP/Studio route or approval activation.

## Minimal operation

`fixed_fluid_invocation.invoke_bound_fluid_once` is an internal function
with one operation, no dispatch selector. The protected supervisor must
select the existing DB connection, pre-opened private store descriptor,
workspace and independently retained generation binding. The binary input
stream contains only the exact bounded draft artifact bytes; read to EOF,
reject above 4 MiB and mismatched binding/workspace before publication.
No filename, interpreter, configuration, model, revision or authority is
selected from the request. Admit bytes using #691 and call #695's guarded
transaction. Return only recorded draft version identity, replay flag
and acceptance_enabled=false. Replayed result is historical, not current
readiness. Unknown outcome or lost response must be reconciled with the
identical retained binding and bytes. Stale context or corrupt store fails
closed. Bytes published before a failed DB transaction may be orphaned.

The function does not create or authenticate a retained binding, select
the process/DB, establish a deadline, grant privileges or attest a host.
A supervisor must bound elapsed time and memory, close inherited FDs,
ensure correct real/effective/saved identities and supplementary groups,
protect executable/interpreter/dependencies/configuration and ancestors,
and confine arbitrary modeler code to the unprivileged identity. The
fixture is not an installation recipe. Do not elevate the ordinary CLI,
the test launcher, notebooks, solvers or general Python invocation.

## Test-only supervisor

`tests/test_fixed_fluid_invocation.py` uses a temporary fixture root and
copies the required Core/validator/deck source into a fixed code directory.
The fixture supervisor selects the absolute interpreter and worker script,
uses isolated Python (`-I -S -B`), closes inherited FDs, selects cwd and
environment and bounds subprocess lifetime. Worker reads only the
fixture-owned fixed configuration, checks expected real/effective/saved
UID/GID and supplementary groups, opens fixed private store and current
SQLite workspace, never upgrades it, and invokes the single operation.
Refusal is a generic unconfirmed outcome, not an assertion of rollback.
The supervisor precomputes an example binding from synthetic bytes;
real generation context provisioning/protected retention is not solved.
In default non-root tests, code/config and storage are all under the same
UID; their modes are not a same-UID protection mechanism.

Tests: actual complete draft persistence with exact subprocess replay;
refuse empty/changed/concatenated/oversized/command bytes before admission;
reject extra args, run under hostile cwd/Python environment without shadowing;
timeout without EOF and exact retry. All four default cases passed locally
on Debian 13, non-root. Together with #695 admission/binding/transaction
regression: 71 passed, one opted-in case skipped; compileall passed.

## Opt-in identity rehearsal

The test suite includes a separate experiment gated by root, Linux,
Ubuntu OS identification, a non-WSL kernel string and explicit
`ARSNT_DISPOSABLE_UID_LAB=1`. Run **only inside a separately provisioned
throwaway Ubuntu root container** with a system Python accessible to both
child identities and setuid/setgid capability. No accounts or host access
rules are changed. Root is the fixture supervisor, never the proposed
Core execution identity. Root owns code/config; the protected fixture
DB/store belong to numeric non-admin UID/GID 65532; the modeler probe
is UID/GID 65534; both children receive no supplementary groups and
umask 077. The probe attempts only fixture DB reads/mutation, store reads,
code/config writes and directory rename. The worker must refuse modeler
identity and create/replay a draft as Core. No permission changes outside
the temporary fixture.

Run default tests:
```sh
python -m unittest tests.test_fixed_fluid_invocation -v
```
The opt-in test was **not run** locally (Debian, non-root). A disposable
Ubuntu container provides evidence of tested Linux DAC behavior only,
not bare-metal/native desktop qualification, host administrator resistance,
FIDO2, protected display or production authorization. This opt-in test is
a candidate experiment, not proof of the actual deployment boundary.

Remaining: run in reviewed Ubuntu environment; verify DB WAL/SHM, backups,
file ancestors and executable/interpreter ownership and install integrity,
cross-UID denial and resource/deadline recovery with actual supervisor;
select approved protected launcher/config, durable retained binding
provisioning and coordinated store/DB backup and restore; qualify broader
routine operations and no-AI SPE1 UAT; separate engineer authority and
trusted confirmation. Existing legacy writer access is not restricted by
this PR. No production activation or permission change.

Docs: Developer Guide (launch architecture), Test Cases (process/Lab
matrix), Troubleshooting (unconfirmed outcome/retry) planned; User Guide
after qualification; Engineering Methods unaffected. No master edits.
