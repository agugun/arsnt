# Trusted launcher deployment layout preflight (#705)

Candidate internal verification after merged #704's full prepared-generation
Ubuntu container lab. Owner-approved direction remains native Ubuntu first,
local/offline, distinct non-admin Core/modeler, no broad elevated CLI or
persistent server. This code is **not an installed launcher** and does not
grant permissions or enable a protected approval endpoint.

## Proposed installed layout

A trusted bootstrap, selected independently of the requester, supplies
absolute canonical paths, expected Core UID/GID and different modeler UID.
The installed bundle and all its ancestors must be root-owned directories,
not group/other writable, without symlinks or special mode bits. Root
owns the fixed supervisor and workspace configuration. A bounded canonical
manifest names the complete bundle file set (including supervisor.py and
workspace.json) with exact sizes and SHA-256, plus the pinned interpreter
identity. Unlisted files, dirs, aliases, links and unexpected or malformed
paths are refused. Interpreter is a canonical root-owned regular executable,
not a symlink; root-owned ancestry is checked. The manifest is root-owned
trusted configuration, not a signature or producer assertion. It is
limited to 256 KiB, at most 1024 entries, 16 path components, 64 MiB total
bundle and separately at most 64 MiB interpreter; these are initial
candidate bounds, not a qualified full distribution size.

The protected data directory has root-owned non-writable ancestors and
a final Core-owned directory with exact mode 0700. Fixed model.db and
store entries are mandatory: DB regular nonempty single-link file mode
0600, store directory mode 0700. WAL, SHM, journal and backup.db if present
must be private regular single-link Core files. Unknown workspace entries
refuse this initial narrow layout. Actual SQLite schema/contents, store
object digest and generation validation remain in the existing guarded
operation; this preflight does not open SQLite or inspect engineering data.

`deployment_layout.audit_deployment_layout` checks actual real/effective/
saved non-root Core UID/GID and empty supplementary groups; modeler UID
must differ. It walks new directory descriptors from / without following
links, uses descriptor-relative file measurement with bounded reads and
checks identity before/after. It reports only manifest digest and
acceptance_enabled=false on success; callers must fail closed on error.
No actual launch, DB write, chmod/chown, account or permission installation.

## Limits and deployment decision

The audit is a point-in-time check, not proof of trusted execution. It
must be reached through an already trusted bootstrap; a program cannot
establish its own import integrity after running untrusted code. The
manifest pins the specified interpreter and bundle only; the complete
bootstrap/stdlib/native libraries/dependency installation, mount/namespace
and host privilege posture, and integrity from check through execution
must be independently reviewed. Root/host administrator, same-Core-UID
compromise, hostile mounts, arbitrary SQL and backup rollback are outside
this check. The modeler cannot supply the path/identity arguments.
No arbitrary user-facing configuration selection or general elevated CLI.

Next proposed design is a fixed owner-installed one-shot entry mechanism
running as the dedicated non-admin Core identity, with independent
selection of exact prepared generation/workspace and a fixed reviewed
operation. Review which OS broker/entry mechanism and caller scope the
owner accepts before any actual privilege or topology change. No generic
sudo/Python/CLI grant or permission policy is introduced in this PR.
Further qualify trusted bootstrap and full installed runtime, cancellation,
coordinated recovery/rollback, native desktop and real engineering UAT.
Engineer exact-action authentication and protected acceptance remain separate.

## Evidence

Local Debian non-root: 5 new manifest/identity refusal tests passed,
3 new opt-in ownership tests skipped; combined 92 targeted tests passed,
5 Ubuntu-only skipped; compileall passed. Dedicated Ubuntu CI now runs
the #700/#704 opt-in cases plus 3 new preflight cases under distinct UIDs.
A dedicated root-owned temporary /lab tmpfs avoids unsafe /tmp ancestry;
no real host paths are provisioned. Tests check actual expected identity,
root-owned bundle and interpreter, tampered/missing/extra/aliased/symlink
files and writable ancestors, private data mode and synthetic sidecar
ownership/links. Actual live sidecar and recovery tests remain in
#700/#704. Dedicated CI evidence pending. This is disposable-container
DAC/layout evidence only, not native desktop deployment qualification.

Docs: Developer Guide (installed layout/launch prerequisite), Test Cases
(manifest and distinct UID matrix), Troubleshooting (layout refusal)
planned; User Guide after qualification; Engineering Methods unaffected.
No master edits.
