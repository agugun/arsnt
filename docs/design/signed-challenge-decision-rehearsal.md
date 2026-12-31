# Signed exact challenge and atomic decision rehearsal (#796)

Parent #446; composes the merged #782 confirmation, #784 native assertion
verification and #786 atomic legacy decision rehearsal. **Test-only,
non-authorizing; not selection or deployment of a production provider.**
There are no installed changes, schema migrations, production policy,
privileges or acceptance routes.

## Integration

The shared disposable fixture still exercises actual Core legacy review
guards, decision insertion, exact legacy submission and report/receipt
identity, warning linkage and the durable synthetic challenge snapshot.
The previous unsigned test cases retain their unsigned behavior. The new
signed extension verifies before in-memory consumption/decision persistence
inside the same writer-serialized transaction.

OpenSSL generates an ephemeral P-256 software key in the fixture's private
temporary directory. A small fixed-format extraction of its uncompressed
public point refuses unexpected encodings. The independently retained
fixture public key, relying-party test identifier and principal/credential
are supplied to the native libfido2 ES256 verifier from the test, not the
incoming assertion. The held challenge comes from the current SQLite
snapshot. The existing canonical confirmation code checks the exact
request, retained challenge, presentation and domain-separated transcript.
The native verifier uses SHA-256 of the exact canonical transcript as its
client-data hash, checks the ES256 signature over authenticator data plus
that hash, and requires UP and UV. This is a local test convention, not a
production WebAuthn client-data/origin or credential-enrollment protocol.

Only after verification does the existing synthetic lifecycle consume
the challenge in memory with current enrollment, expiry, epoch and replay
checks. The actual legacy decision writes, exact synthetic proof bytes
(credential ID, public key hash, RP, transcript hash, full presentation,
transcript, authenticator data and signature), warning intents and consumed
snapshot commit or roll back together. The separate mock clock observation
still survives failed attempts and rejects rewinds. Reopening and replay
refusal are tested; the software key is held only by the fixture, not a
protected or durable enrollment store.

## Reproduction

Linux with native libfido2 and OpenSSL CLI; no real device needed. On the
local Debian 13 Python 3.12 environment, libfido2.so.1.15.0 and OpenSSL 3.5.10,
strict regression completed 78 tests with zero skipped or failed
(11 new integration, 14 verifier, 12 confirmation, 10 atomic, 6 linked
persistence, 12 durable lifecycle, 13 in-memory lifecycle). Python compile
check also passed. Full repository CI pending.

```sh
ARSNT_REQUIRE_FIDO2_LAB=1 python -m unittest \
  tests.test_signed_challenge_decision_rehearsal \
  tests.test_fido2_offline_candidate \
  tests.test_decision_confirmation_prototype \
  tests.test_atomic_challenge_decision_rehearsal \
  tests.test_linked_decision_persistence_rehearsal \
  tests.test_durable_engineer_challenge_rehearsal \
  tests.test_engineer_challenge_prototype -v
```

Without strict mode, absent native library/API, OpenSSL or unsupported
platform is an explicit skip, never a substitute verification. Strict
missing dependency fails. Actual OpenSSL errors fail, not skip.

New integration tests: exact signed receipt and reopen/replay, separately
valid signature for substituted transcript, changed request/display,
wrong credential/principal, separately signed wrong key/RP or missing
UP/UV, signature tamper, revocation/expiry/clock rewind, stale same-report
second submission, later warning failure/rollback/retry, deferred COMMIT
failure and simultaneous duplicate (one commit, one refusal).

## Remaining constraints

Software signs fabricated presence and verification bits; it is a negative
control against assuming that valid signatures prove hardware or verified
human action. No real authenticator, protected display, actual provider
choice, protected enrollment, credential recovery, trusted clock, anti-
restore replay, exact immutable real engineering evidence, #439 complete
policy, initialization authority, production legacy bypass closure or
native engineer UAT has been qualified. A test-only method cannot be
promoted into a production writer without separate owner review.

Developer Guide (authority integration), Test Cases (negative controls)
and Troubleshooting (strict lab dependencies) planned. User Guide and
Engineering Methods not affected; no master or Command Reference edits.
