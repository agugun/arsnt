# Draft generation artifact binding (#693)

## Scope

This is a pure internal Core primitive for the narrow fluid draft generation
operation. It binds one bounded byte artifact, not a file path, to an exact
Core-selected context. It can be implemented independently while #690
(atomic validated draft) and #692 (bounded store readback) are pending.
No production caller, database schema or approval/acceptance change.

Context fields:
- protected workspace identity digest (its derivation/provisioning is deferred);
- Core-selected 128-bit generation/request ID, encoded as 32 lowercase hex digits;
- exact model name, a nonblank UTF-8 value within 256 bytes, without ASCII controls;
- digest of the exact generation input (established independently by Core);
- expected latest version ID and snapshot digest, both absent only for a new
  model, both present otherwise. The digest must cover relevant mutable state,
  not merely a version ID; actual snapshot selection and canonicalization
  remain integration work.

The byte object must be nonempty immutable bytes, at most 4 MiB, matching
the initial #692 limit. Fixed-schema sorted compact ASCII JSON of these
context fields, artifact SHA-256 and byte count is domain-separated with
the ASCII prefix `arsnt.fluid-draft-generation-artifact.v1` plus a NUL byte.
SHA-256 of that sequence is the binding identity. Model names are not
trimmed or normalized. A golden test pins the encoding.

## Protected caller obligation

1. Core establishes context independently of the producer. Admit bytes
   using the trusted store and use verified readback bytes, not a path.
2. Core constructs and retains the expected binding, independently of any
   later request. A digest is not a signature or an authorization credential.
3. Before the actual draft write, obtain current context inside the same
   owned writer transaction, including the actual snapshot digest, and
   reread/verify the admitted bytes. Compare that context and exact bytes
   against the independently retained binding. Consume only the returned
   immutable bytes through the intended bounded parser.
4. On any mismatch, refuse the attempt. Do not silently substitute a new
   expected context or refresh the retained binding. Reconcile the state
   and establish a new generation explicitly when appropriate.

This API validates matching context and content only. It does not establish
a trusted workspace, create unique IDs, prove that a worker used the given
inputs, calculate a database snapshot, validate the engineering payload,
persist a binding, enforce single use, or record retry outcomes. A producer
can calculate the same digest; a producer-supplied record has no authority.
Matching a record twice is intentionally possible here; consuming a request
once and linking the resulting draft identity atomically is a subsequent
protected persistence task. No new invocation, permissions or approval
claim; same-UID isolation remains unproven. Existing root/INCLUDE closure
and approved-policy locks remain unchanged.

## Evidence

Local partial checkout: 11 new standard-library unittest cases pass:
exact bytes and deterministic golden digest, cross-workspace/generation/
model/input/version/snapshot refusals, content and binding tampering, new
model case, malformed contexts, bounds, Unicode identity and frozen types.
Combined with #692's 12 existing admission tests, 23 passed; a local
temporary-store readback/binding smoke test and limit consistency assertion
passed. compileall passed. These are primitive/synthetic results, not field
engineering or production OS isolation qualification. Full CI pending.

Docs: Developer Guide (binding and protected caller contract), Test Cases
(positive and negative vectors), Troubleshooting (stale context/refusal)
planned for integrated operation; User Guide and Engineering Methods not
affected. No master edits.
