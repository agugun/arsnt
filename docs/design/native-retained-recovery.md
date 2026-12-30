# Native retained NeqSim recovery qualification (#739)

Follows the successful actual-engine native qualification (#735/#736,
run 52768930803) and the internal durable journal (#737/#738).
This extends the same explicitly owner-dispatched, reviewed-main-only
disposable GitHub-hosted Ubuntu 24.04 lab. It is not an installed launcher.

## Developer Guide — fresh recovery interpreter

The existing real Core/modeler identities, measured bundled source, JVM
bootstrap, separate dependency runtime, resource limits, exact Core
preparation, verified held scope and independent owner cleanup remain
unchanged. For the new retained cases the root fixture owner creates an
additional 0700 supervisor-owned directory beside (not inside) the Core
workspace or modeler scratch, syncs its parent and retains its device/inode
for independently reopened descriptors. The actual modeler and Core child
receive no journal path or descriptor; only separate DAC probes receive
fixture paths to verify denied reads and writes to the directory and
records from both numeric non-root identities.

The new fixed `recovery.py` fixture helper, copied into the measured bundle
along with the actual retained sequence and journal module, starts in a
fresh isolated stdlib interpreter. The owner provides the independently
pinned journal FD, workspace identity, generation ID and fixed Core
settings. The original job and output bytes are **not** passed. It calls
the actual `reconcile_retained_fluid_job` and has only one fixed Core submit
channel: no prepare, worker factory, recomputation, snapshot refresh or
alternate route. The helper runs only in the gated disposable root-owned
lab; its Core child runs under the existing independent non-root Core UID
without inheriting the journal FD. It returns the locked receipt and the
digest/size identity of the actual submitted material, not engineering
bytes. A journal refusal returns a distinct failure status plus an empty
submission list. It is not a public CLI or an authentication protocol.

## Test Cases — native gate and pending evidence

The manual workflow preserves the existing 13 native cases and requires
**16 tests, zero skips**. Three new cases execute the actual NeqSim JVM
under its previously qualified fixture limits:

1. Simulated transport loss at the first submission boundary **before**
   the actual Core call. The sequence has durably reserved, computed,
   confirmed cleanup and retained the original artifact. The first
   outcome is unconfirmed with one preparation, zero drafts/approvals.
   A freshly opened journal in a new interpreter submits the original
   bytes and creates one draft (not replay); a second fresh recovery
   returns the same revision as exact replay.
2. Simulated loss **after** the actual Core commit. The first call really
   records a draft, but its response is withheld from the sequence.
   Fresh recovery returns exact replay of that revision, and a second
   fresh recovery remains exact replay. No extra prepare or compute.
3. Actual engine below-Psat pressure refusal leaves only the durable job
   reservation (no ready record or artifact). Fresh recovery refuses
   without a submit; duplicate reservation also refuses before computation.
   No draft, outcome or approval is created.

Both successful cases assert the ready journal exists and is readable
through a separately reopened FD before first submit is attempted, verify
the new interpreter's actual submitted digest/size against the original
job/artifact, compare all persisted PVTO/PVDG/PVTW/DENSITY numerical rows
with the retained artifact, assert one preparation/worker/draft and zero
approvals, and check both identities' denied journal opens. Existing
resource telemetry, verified empty scope before fallback cleanup and
engine failure discrimination are retained. No power interruption is
simulated: transport losses are deliberately injected, journal handles
are closed, and recovery runs in a real fresh interpreter. Actual abrupt
process exit after ready is covered by the ordinary #737 journal test;
this slice does not claim native supervisor crash or power-loss proof.

Ordinary nonprivileged tests verify copied helper and journal manifest,
the gate before privileged activity, and the fixed submit-only channel
argument/identity/byte forwarding through a mocked subprocess. All native
cases remain skipped outside explicit opt-in. Qualification evidence
requires separate owner authorization after merge and recording reviewed
main commit, workflow/job IDs, all results, runtime versions and measured
counters. No success is inferred from PR CI.

## Troubleshooting and limits

A reservation without ready, broken binding, uncertain sync, or invalid
response remains unresolved. Do not regenerate automatically or delete
the reservation. Only independently selected retained generations may
reconcile through the same fixed Core channel. The underlying owner
provisioning and identity, filesystem durability/backup, quotas, retention
lifetime, installed authorization, source/tuning evidence and engineering
acceptance remain separate work. The fixture is not evidence of power-loss
durability, production sizing or field-model accuracy.

Developer Guide, Test Cases and Troubleshooting planned; User Guide
and Engineering Methods not affected. This is a repo design note, not
an edit to the Google Docs working masters.
