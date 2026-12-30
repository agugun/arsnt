# Bound fluid draft transaction (#695)

This internal Core unit integrates merged #690, #692 and #694. No public
CLI, MCP, Studio dispatch, approval/policy, adoption or provider changes.
The launcher must select and protect the database, private store descriptor,
workspace identity, generation/input identity and independently retained
binding. A worker-supplied binding cannot establish trust.

## Operation

Core captures the latest model snapshot at preparation. The snapshot is a
versioned SHA-256 over deterministic compact JSON lines of the actual model
row, latest version row, all eight fluid table rows ordered by existing
primary keys, and version-source link rows. The no-model state is
(None, None); a model with no revision is refused. Snapshot bounds: 100,000
rows and 16 MiB encoded data (the DB itself must be trusted). This covers
stored model/revision data, not external files, study dependencies, approvals
or the actual generation-input derivation. Same-ID edits to hashed rows
invalidate the expected snapshot. It is not a source closure or policy digest.

The sole worker payload is the admitted immutable UTF-8 JSON artifact
`{"schema":"arsnt.fluid-draft.v1","header":{...},"tables":{...}}`.
No separate caller-supplied header/rows, paths, identity, permissions or
status fields. The 4 MiB admission limit applies. Duplicate keys, constants
NaN/Infinity, malformed JSON, unexpected envelope fields and unsupported
header/row data are refused. The existing narrow complete fluid draft
legacy validator remains mandatory; no automatic QC or acceptance claimed.

Within one owned BEGIN IMMEDIATE, Core verifies readback bytes and binding,
checks the separately selected workspace identity, checks the durable
generation outcome, or re-derives the latest snapshot and compares the exact
expected context. For a fresh generation it consumes only verified bytes,
reuses the existing locked validated-draft implementation, and inserts the
generation outcome in that same transaction. Receipt and complete draft
both commit or both roll back. Legacy standalone entry point still owns
its transaction. No previous version is overwritten.

## Migration and retry semantics

Append the `fluid_generation_outcomes` migration via existing db.MIGRATIONS
(version increments; standard existing backup/upgrade behavior applies).
The generation ID is unique within the database; each outcome links to
one version via a foreign key and retains the workspace/binding digests and
historical JSON creation result. Ordinary UPDATE/DELETE are blocked by
triggers. They are consistency guards, not protection from arbitrary SQL,
same-UID access, REPLACE or privileged schema modification. No public
writer is added. Fresh databases obtain the table through db.init_db's
normal migration step, as with other migration-only objects.

Exact retry with the same retained binding and verified artifact returns
the historical creation result (recorded_draft) and replayed=true even
after later draft changes; it is not a current readiness/status or QC
statement. Changed binding under the same generation ID is refused.
Fresh stale requests are refused, never auto-rebased. If an attempt rolls
back no receipt remains; exact retry may be possible if context is unchanged.
Uncertain commit: reopen with protected context, use the identical binding
and verify its outcome, not a new ID. Missing/corrupt artifact means even
exact retry refuses; there is no automatic repair or garbage collection.
Artifact publication and DB commit are not one filesystem/SQLite transaction;
orphan content may remain. Protected binding retention, coordinated
store/DB backup and restore, transport, cancellation, end-to-end native
Ubuntu separate-UID isolation, and actual input provenance remain follow-ups.

## Verification

Local partial source checkout, Linux: 13 focused new tests including fresh
commit and exact replay after reopening and editing, a distinct refreshed
generation, ID/context/content mismatch, same-ID mutation, stale new
revision, duplicate/malformed JSON, legacy validation rollback, late
receipt failure, deferred COMMIT failure, concurrent exact replay, migration
and append-only triggers. 67 targeted tests passed including admission,
binding, legacy atomic draft, compute/persistence separation and previous
transaction/linked-decision rehearsals. compileall passed. No full CI,
privileged invocation, real solver or field engineering qualification.

Docs: Developer Guide (internal transaction/migration), Test Cases
(rollback/concurrent/retry evidence), Troubleshooting (uncertain commit,
backup/recovery) planned for integrated operation. User Guide and Engineering
Methods not affected by the unexposed operation; standard database version
upgrade behavior is unchanged, with new migration noted for release review.
No master edits.
