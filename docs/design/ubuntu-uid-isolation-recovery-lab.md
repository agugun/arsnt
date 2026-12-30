# Disposable Ubuntu UID isolation and recovery lab (#699)

This evidence-producing test follows #697/#698 and exercises the actual
fixed fluid draft transaction in a disposable environment. No user workspace,
privilege policy, production launcher, provider, permissions, service,
acceptance or hardware authenticator change. This is not native desktop
qualification or a production security claim.

## Coverage

The earlier root-supervisor fixture uses distinct unprivileged numeric
Core/modeler identities (65532/65534), no supplementary groups, protected
Core DB/store and root-owned readonly fixture code/config. This extension
keeps SQLite WAL and SHM live using a fixed test-only Core child, disables
autocheckpoint, edits only the synthetic draft, and makes a consistent
SQLite backup with journal mode DELETE. The supervisor checks actual
database, sidecar and backup file ownership, regular type, mode 0600 and
nonzero length. The modeler child must be denied read and write opens of
live WAL/SHM and backup as well as the original DB/store and code/config
tampering and directory rename. Modeler direct worker invocation fails.
Core's identical invocation replays the historical result while WAL is live.

Restore the captured backup into a NEW disposable fixture, copy the
matching admitted bytes and independently prepared identical synthetic
binding, verify DB integrity and the later draft edit, then replay the
original invocation and compare exact receipt, with one version and one
generation outcome and no approvals. No raw-copy-of-live-DB assumption.
The same backup/replay mechanics are also tested in default same-UID mode,
without any OS isolation claim.

This is a consistent-backup positive case only. It does not qualify
coordinated production backup/restore of the database, artifact store,
binding/authority state and executable/configuration, detect rollback to
an earlier backup, protect from administrator access, establish actual
input provenance or authenticate a caller. Crash/disk-full, stale backup
and revoked authority handling, real installation and native Ubuntu
desktop qualification remain separate.

## Dedicated CI evidence

`.github/workflows/ubuntu-uid-lab.yml` runs on hosted Ubuntu 24.04, using
a disposable Ubuntu 24.04 image with system Python. Build installs only
Python. At runtime the container has no network, no secrets passed,
readonly repo mount and root filesystem, writable temporary fixture area,
bounded runtime/process/memory/CPU, no privileged flag, no host Docker
socket and only UID/GID, owner and DAC capabilities needed by the
supervisor. Root is confined to fixture management; both experiment
children are non-admin. A skip or zero tests is failure. Existing pytest
and release gates remain unchanged. A CI pass is disposable Ubuntu
container evidence only, not a claim about a user's native Ubuntu or WSL.

Default local evidence: Debian 13 non-root, 5 fixed invocation cases
passed including WAL/backup restore and exact replay; opt-in UID case
skipped. Combined targeted unit tests: 72 passed, one skipped; compileall
passed. Docker unavailable locally. Dedicated Ubuntu CI run pending;
report actual outcome after it completes, not as measured evidence yet.

Docs: Developer Guide (deployment/backup trust boundary), Test Cases
(actual DAC and recovery matrix), Troubleshooting (restore and replay)
planned; User Guide after qualification, Engineering Methods not affected.
No master edits.
