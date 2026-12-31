# Exact-action review presentation and transcript candidate (#782)

Parent #446, follows #655 canonical request, #760 synthetic enrollment
and #771 durable rehearsal. Offline non-authorizing Stage B candidate
only. No installed entry point, public contract, permission or acceptance
change. The existing engineering acceptance lock is unchanged.

## Binding

The caller independently obtains the exact canonical request and the
retained challenge identity. The immutable binding carries challenge ID,
principal ID, request ID and SHA-256, workspace, registry epoch and expiry.
The parser checks all canonical request fields; the candidate compares the
retained request/context, checks caller-supplied current time, and refuses
a mismatch. No principal is derived from untrusted text or user login.
The binding itself is not a credential or authenticated input.

The deterministic presentation domain is
`arsnt.prototype.engineer_review_presentation.v1`. It explicitly labels
the requested action (accept/reject), principal and challenge; counts
targets and supplied warning acknowledgments; includes the complete
parsed request and every selection, policy/evaluation/dependency/evidence
identity, warning justification and decision comment. Its pretty printed
JSON is ASCII-framed (Unicode escaped and line breaks inside untrusted
strings escaped, not interpreted). It is reversible demonstration text,
not the final accessible engineer-facing UI. It cannot prove display
integrity or what the engineer saw; in particular a production surface
must present real warning summaries/evidence and readable Unicode in a
protected, independently verified, unambiguous presentation. No silent
truncation: the prototype refuses more than 2 MiB. This is a framing
limit, not production sizing or UX policy.

The canonical compact ASCII transcript has separate domain
`arsnt.prototype.engineer_confirmation_transcript.v1`; it binds presentation
domain and exact bytes SHA-256, purpose, challenge/principal, request
identity and SHA-256, workspace/audience/issuer, registry epoch, issued
and expiry times. It is bounded to 8 KiB. Exact reconstruction and byte
comparison refuse substituted content, even if an attacker recomputes
a presentation hash, alternate serialization, stale context or oversize
input. No function returns an eligibility, authorization or verified-human
result. A matching digest or transcript is not a signature, attestation,
user presence, user verification, credential or grant.

## Rehearsal

Tests use all existing canonical request vectors (individual acceptance
with warning, consolidated acceptance, rejection), compare every field,
and exercise text framing, modified action/target/warning/identity,
rehashed presentation, noncanonical bytes, bounds and expiry. A test-only
harness checks the exact transcript then calls the existing durable
synthetic one-time lifecycle; under concurrent independent connections
only one synthetic consumption succeeds, and revocation/re-enrollment,
restart and replay still refuse. This is not an atomic protected proof
verification/production decision transaction. The pure check has no
durable clock or replay state; a refusal before lifecycle invocation does
not update that store's high-water mark. Clock integrity, credential and
provider verification, exact physical display/confirmation, independent
retention and restore protection, complete current policy evidence, and
atomic proof consumption with actual decision persistence remain required.

Run
`python -m unittest -v tests.test_decision_confirmation_prototype tests.test_engineer_challenge_prototype tests.test_durable_engineer_challenge_rehearsal`.
Standard-library-only; no device, GUI, provider or field model was used.
The candidate lives under `tests/decision_confirmation_prototype.py`,
outside the installed package. No production module references it. This
preserves the existing Stage B parser isolation guards without exceptions.

Docs: Developer Guide (presentation/transcript boundary and contextual
identity), Test Cases (negative binding and lifecycle regression) planned.
User Guide and Troubleshooting require supported UI/provider qualification
before changes. Engineering Methods and protected Command Reference not
affected. No working master edits or approval.
