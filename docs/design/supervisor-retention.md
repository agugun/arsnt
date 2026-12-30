# Durable supervisor retention candidate (#737)

After the actual NeqSim disposable native qualification (#735/#736), this
slice adds a separate protected-supervisor retention mechanism. Core remains
the authoritative generation preparation, seal and outcome ledger. Nothing
in this candidate changes engineering acceptance, equations, database schema,
grants, installed launcher or public commands.

## Developer Guide — owner-selected journal and sequencing

The uninstalled `SupervisorRetention` accepts only a trusted, independently
opened Linux directory descriptor and the owner's workspace SHA-256.
The directory must already be private (0700), owned by the supervisor
identity, separate from the Core store, inaccessible for writes by the
modeler and unrelated accounts, on a durable filesystem supporting the
existing no-replace hardlink and sync primitives. The owner must provision
and sync the directory's parent, retain its identity across restarts and
reopen the same directory; the candidate duplicates the supplied descriptor.
It does not establish installed authority or attest durable storage hardware.

The new `run_retained_enrolled_fluid_job` requires this journal. Its order is:

1. Validate trusted canonical job and timeout. Reserve exactly once by
   workspace/generation, publishing the original job bytes to a 0400
   no-replace record with file sync, verified readback and directory sync.
   An existing reservation (including an identical one) refuses new work.
2. Core prepare commits; verify returned input identity; execute the same
   held resource-limited scoped worker sequence. Do not mark ready until
   successful output collection, confirmed empty descendant scope and
   successful owner recovery/cleanup.
3. Admit exact completed bytes into the supervisor's own content-addressed
   store (4 MiB maximum), independently verify and sync them. Publish the
   immutable ready record binding the job SHA-256, output SHA-256 and
   output size. Verify both records and artifact by readback and sync again
   before any first Core submit. Filenames are derived from canonical IDs,
   never producer paths. Record publication is no-replace; safe metadata,
   bounded regular single-link objects, content identity and exact canonical
   encoding are checked. The journal is not engineering validation or
   proof of source provenance.
4. Submit only the retained original bytes through the existing fixed Core
   channel, which checks its own context and returns a locked draft receipt.
   No automatic retries. The earlier `run_enrolled_fluid_job` remains the
   historical unretained qualification candidate, not a deployment route.

An owner explicitly calls `reconcile_retained_fluid_job` with a separately
selected generation ID, independently reopened workspace journal and fixed
Core channel. It reloads the exact job/ready/artifact, verifies and syncs
the journal, and calls only Core submit. There is no worker factory, prepare,
snapshot refresh or replacement generation in recovery. If the first
response was lost before commit, this can record the first draft; if after
commit, exact replay returns the original recorded revision. The same
locked receipt shape is checked. Core remains authoritative for whether
the draft was recorded; the supervisor deliberately retains ready material
even after a successful receipt and does not maintain a second mutable
outcome status. Concurrent explicit identical reconciliations are subject
to the existing Core atomic exact-replay contract.

## Troubleshooting — fail-closed cases

- Reservation without a complete ready record: unresolved, even if an
  orphan content object exists. Never infer eligibility, auto-recompute,
  refresh Core preparation or delete the reservation to get past the gate.
- A refusal during staging, file/directory sync, readback or cleanup:
  no first submit. A fully published ready record after uncertain directory
  sync can be considered *only* by explicit recovery after successful fresh
  verification and sync. A crash during hardlink staging may leave an extra
  link or unreferenced stage; refuse unsafe metadata pending owner review.
  No automatic deletion, repair or garbage collection is implemented.
- Unknown Core response: do not assume rollback; explicitly recover the
  same ready generation. An independently changed Core snapshot may cause
  a legitimate refusal. Retain the material for reconciliation, never
  regenerate automatically. Core's input object must still be available.
- Corrupt, missing, noncanonical, wrong-context, symlinked, multiply linked,
  or non-private journal material: refuse recovery. The owner must preserve
  and investigate the protected records; no fallback or acceptance.

An installed owner must separately manage quotas, retention lifetime,
privileged directory identity, recovery of reserved-but-not-ready jobs and
journal loss/backup. Loss or detachment of the entire owner journal is not
covered by this local invariant. No production use is enabled.

## Test Cases — scope

Unprivileged Linux storage tests cover abrupt process exit after ready,
fresh descriptor reopening, duplicate/concurrent reservation, workspace and
generation mismatch, corrupted or unsafe objects, byte bounds and injected
sync failure/readback. The existing disposable Core integration exercises
retained success, response loss both before and after Core commit, no new
compute, exact replay, corrupted recorded bytes, reservation sync failure,
retention/owner cleanup failure and no approval. The Core writes are real
SQLite operations, but UID/enrollment and cgroup controls are simulated;
the process-exit test is not power-loss or installed isolated deployment
qualification. The actual NeqSim native run under #736 qualified the prior
sequence, not this journal. A joined native recovery qualification and
installed authority remain separate work.

Developer Guide, Test Cases and Troubleshooting planned (this design note,
not edits to the Google Docs masters). User Guide and Engineering Methods
not affected.
