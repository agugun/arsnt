# Retained fluid generation context and launcher sequence (#701)

Candidate internal design after #700's successful disposable Ubuntu UID
lab. The fixture's precomputed synthetic binding is not a viable general
pre-computation artifact identity: real worker output is not known yet.
This slice adds durable trusted preparation and a one-time sealed binding.
No new public route, actual launcher installation, permission change,
provider, acceptance or deployment activation.

## Proposed local supervisor sequence

1. An independently protected non-admin Core supervisor selects one installed
   operation, its workspace DB and private store. The caller cannot select
   arbitrary paths, code, settings, operation or writer identity. The
   supervisor determines the exact permitted input digest and generates
   a fresh generation ID; input admission/provenance and generation-ID
   provisioning still require the trusted supervisor integration.
2. **Before computation** call prepare_fluid_generation. Under owned
   BEGIN IMMEDIATE, capture the actual latest model snapshot (#695), and
   retain the fixed workspace, generation ID, model name, input digest,
   latest version and snapshot. No worker result is needed. Exact
   preparation retry returns the original snapshot even after edits;
   conflicting context under the same ID is refused. No automatic rebase.
3. Dispatch untrusted compute under the separately isolated modeler identity.
   Admit bounded output bytes via #691; only a Core-selected receipt from
   the corresponding computation channel goes to seal_fluid_generation.
   Seal reads back and verifies actual bytes, rechecks the latest snapshot
   under the writer lock, and retains the exact #693 artifact binding.
   A seal is a byte identity, not engineering validation or proof a
   producer ran the correct compute. Once sealed, only an identical retry
   is accepted, even after newer drafts; a different artifact is refused.
   A failed seal leaves no seal; content-addressed orphan bytes can remain.
4. Later, the supervisor selects the reserved generation in the protected
   database. load_sealed_fluid_generation verifies the stored binding and
   artifact readback. invoke_prepared_fluid_once uses that binding and
   the existing #697 data-only bounded invocation. #695 rechecks actual
   DB state on a fresh write and commits draft plus generation outcome
   atomically. It refuses stale prepared/then sealed targets; an exact
   committed retry reports the historical receipt. No producer-selected
   expected binding or independent row dictionaries.
5. Unknown commit: reconcile via identical generation/context/artifact;
   never issue a new ID blindly. An invalid or stale result is not
   automatically replaced. A new generation explicitly starts over.
   A missing or inconsistent seal/artifact refuses the retained route.

The operation remains internal. The existing #697 fixture and #700 UID
lab still test the earlier fixed-binding path; running the full sequence
with separate identities is a follow-up. No arbitrary user/agent calls to
the preparation, sealing or persistence helpers are enabled.

## Storage and trust

Append a standard migration (schema 28 to 29) for
`fluid_generation_preparations`, one row per generation ID with explicit
context and optional complete seal fields. Constraints and triggers permit
one UPDATE to seal an unsealed row, with unchanged context; UPDATE of
sealed rows and ordinary DELETE are refused. This is not resistance to
arbitrary SQL, REPLACE, restored older copies or same-UID modification.
The existing #695 historical outcome table is unchanged. Refuse reserving
a generation with an existing outcome but no preparation; refuse sealing
an unsealed preparation with an existing outcome. Existing legacy internal
helpers remain available to trusted Core code; this is not a global gate
on all legacy writers. No existing historical rows are upgraded to trusted
preparations. The DB, store, code, configuration and launcher inputs must
be protected independently of the byte producer. The standard backup
migration applies; production coordinated backup/restore of preparations,
seals, outcomes, store and authority state remains unqualified.

## Deployment decision still required

Native Ubuntu first, local/offline, dedicated non-admin Core identity and
distinct modeler, no permanent service or broad privilege grant, as already
agreed. Before activation, review the concrete installed supervisor
invocation mechanism, owner-controlled code/interpreter/dependencies and
workspace selection, exact input and generation identity provisioning,
transport deadline and cancellation, protected log/backup/restore,
scope/role and legacy-writer isolation. Do not expose generic elevated CLI,
Python, notebooks, arbitrary config or filesystem selection. A separate
owner decision is needed before actual installation, permission or topology
changes; the test root supervisor is not the production Core identity.
Native desktop validation, rollback-resistant restore, provider enrollment
and engineer exact-action confirmation are still separate gates.

## Evidence and documentation

Local partial checkout, Debian/Linux non-root: 12 new tests (preparation
before output; reopen/replay; missing preparation/seal; changed context;
existing unprepared outcome; same-ID snapshot mutation; stale after seal;
swapped output/workspace; corrupt store; concurrent seal; failed commit;
immutability and schema-28 upgrade cases, with some covered together).
84 targeted tests passed and one opted-in Ubuntu case skipped; compileall
passed. Full CI pending, new preparation path not yet separate-UID tested.
No actual solver, production security, acceptance or engineering claim.

Docs: Developer Guide (launcher and migration), Test Cases (preparation,
seal and replay), Troubleshooting (unconfirmed/stale/restore) planned;
User Guide after qualification, Engineering Methods unaffected, no master
edits.
