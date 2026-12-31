# Synthetic engineer enrollment and exact-action challenge (#760)

Parent #446. This is a non-authorizing, in-process lifecycle experiment on top
of the canonical request (#655), not a qualified local identity provider.
It does not connect to the legacy approval path, locked policy preflight,
Core operation permissions, Studio, CLI, persistence, or PR #755 runtime work.
The lifecycle helper lives exclusively in `tests/engineer_challenge_prototype.py`;
it is not shipped in the installed package. Production prototype import guards
remain unchanged, and the test suite also checks that production modules do
not reference this helper.

| State change | Synthetic invariant |
| --- | --- |
| Enroll | A named principal has explicit (accept/reject, component kind) pairs in one workspace. |
| Revoke | Remove enrollment; every registry edit advances the workspace epoch, including re-enrollment. |
| Issue | Exact canonical bytes, workspace/audience/issuer, all selected component actions and current epoch; caller-specified expiry bounded by explicit test TTL. Request ID is reserved once. |
| Consume | One-time challenge ID, same principal and exact request digest, current epoch and freshness; all checks and transition under the same in-process lock. |
| Expired or stale | Refuse; no implicit renewal or substitution. Clock rollback refused. |

The test clock uses UTC seconds and exact issuance time. The synthetic TTL is
a required input within the already established serialization bound, not a
production policy decision. Request digest covers revisions, evidence,
warning acknowledgments, justification and context via the canonical
serializer; it is not a credential. No identity assertion or cryptographic
proof is evaluated; consumption returns no grant, only a test state change.
There is no trusted owner identity, protected display, enrolled credential,
provider selection, durable revocation or crash-safe replay state. Memory is
unbounded for the finite experiment and restart discards all state.

Next: qualify independent engineer identity/UV and protected exact-action
display, then design owner-protected durable credential/registry/challenge
storage and atomic proof consumption with the locked evidence validation and
decision commit. A real acceptance remains locked pending all prerequisites
and owner review. Retain existing historical decisions.

## Evidence and documentation impact

The targeted tests use the existing canonical vectors and cover issue,
consumption/replay, changed evidence/comment, principal/action/workspace,
consolidated scope, revocation/re-enrollment, expiry, clock rollback, TTL and
concurrent consumption. They demonstrate synthetic behavior only, not
engineering acceptance or security of an installed system.

Developer Guide (trust boundary and planned lifecycle) and Test Cases
(synthetic evidence) planned; User Guide, Engineering Methods and
Troubleshooting not affected. No working master edits or approval.
