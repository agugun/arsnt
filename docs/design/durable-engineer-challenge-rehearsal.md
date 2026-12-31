# Durable synthetic engineer challenge rehearsal (#771)

Parent #446, following #760. This is a **test-only** SQLite fixture under
`tests/`, not part of the installed ARSNT package. It reuses the actual
synthetic lifecycle and canonical request from #762 rather than defining a
second acceptance policy. No provider, trusted owner, credential, proof
verification, production privileges, workspace DB, CLI or acceptance writes.

A fresh isolated fixture must be created explicitly; an existing path cannot
be initialized or replaced by creation. Reopen requires a recognized fixture
application/schema marker and exactly matching workspace, audience, issuer
and caller-selected TTL. Missing, mismatched and malformed state is refused.
The fixture stores a single deterministic JSON snapshot (not pickle):
registry epoch, enrollment scopes, exact issued challenge digests and
identities, used request IDs, consumed challenges and UTC clock high-water.
No provider secret or actual decision is stored.

Each mutation opens a separate connection, acquires BEGIN IMMEDIATE,
rehydrates the #762 state, invokes the original lifecycle method and writes
the complete snapshot before committing with SQLite synchronous FULL.
The fixture does not return an issuance or consumption result before commit.
An injected unexpected failure after write rolls back the transaction.
A well-formed rejected request can advance the original test clock; persist
only that clock advance on rejection, to prevent rewinding after expiry.
Other rejected state changes are refused. Epoch edits invalidate existing
challenges and used request IDs are never recycled. Concurrency is tested
across separate connections; a separate child process can consume a retained
challenge and reopening then refuses replay.

No real identity or production durability is established. The fixture is
caller-controlled, has no tamper protection or recovery from wholesale file
rollback/deletion, retains unbounded history in the test snapshot, and has
no power-loss/filesystem qualification. The marker is a format check, not
an authentication boundary. A real protected store needs independent
enrollment, trusted time, identity/UV and protected exact-action display,
durable one-time proof consumption atomic with locked evidence validation
and the Core decision commit. Do not reuse this test helper in production.

## Evidence and documentation

Tested with canonical vectors: restart, cross-process consumption, exact
request and revocation, rejection clock persistence, concurrent issue and
consume, injected pre-commit failures, unknown/malformed fixture refusal
and production reference isolation. Developer Guide and Test Cases planned;
no working master edits or approval. User Guide, Engineering Methods and
Troubleshooting not affected.
