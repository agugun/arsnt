# Atomic synthetic challenge and legacy decision rehearsal (#786)

Parent #446. Test-only integration of the existing #760/#771 synthetic
lifecycle snapshot and #672 real legacy decision fixture. No production
schema, provider, role, policy, privileged route or engineering acceptance
is introduced. In particular the actual legacy approvals in this disposable
database are not trusted engineering decisions.

## Integration boundary

The test class exclusively owns a fresh temporary Core database with normal
Core schema, two submitted synthetic Fluid versions (different model IDs)
and one historical approval. Additional tables exist only in the test.
It reuses the existing lifecycle snapshot encoding/restoration and the
actual #672 submission helper. A canonical request carries exact report ID
and digest, synthetic receipt ID and bytes, full selection and acknowledged
warning intents. Policy catalog/profile, scope/run, revision, inventory and
dependency hashes are explicitly synthetic placeholders, not evaluated
policy or qualified immutable evidence.

The canonical timestamp is second-resolution; a domain-separated digest
of the exact original microsecond submission stamp and model/version/report
identity is retained as the synthetic submission ID. No normalization to
seconds is used to conclude currentness. At commit the fixture checks the
ID and displayed seconds against the current legacy submission and compares
the registered and on-disk report and synthetic receipt digests. This is
not OS-protected storage: adversarial file replacement between checks or
external restore/rollback is outside this rehearsal.

A separate transaction records only the synthetic clock high-water
observation, including refused or rolled-back attempts. Then one actual
Core BEGIN IMMEDIATE transaction restores the enrolled state, consumes the
exact challenge, checks legacy submission and file identity, calls
models.decide for each selected version, links the actual newly inserted
approval IDs, records the exact warning acknowledgment bytes, saves the
consumed snapshot and commits all or none. A same-request replay is refused
rather than returning a receipt; authenticated idempotent receipt retrieval
remains separate. The simulated principal and clock do not authenticate a
human. The fixture is accept-only and tests two Fluid models, not a
production multi-component or rejection path.

## Reproduction and results

On the local isolated partial source checkout (Python 3.12), the following
41 tests passed: 10 new integration cases, six existing linked persistence
tests, 12 durable lifecycle and 13 in-memory lifecycle tests. Compile check
passed. Full repository CI remains separate.

```sh
python -m unittest tests.test_atomic_challenge_decision_rehearsal \
  tests.test_linked_decision_persistence_rehearsal \
  tests.test_durable_engineer_challenge_rehearsal \
  tests.test_engineer_challenge_prototype -v
```

New tests cover exact links and warning bytes, preserved historical approval,
reopen and replay refusal, same-report same-second resubmission, changed
report, actual legacy open-change-comment rejection, request/principal
substitution, expiry and clock rewind, registry revocation, rollback from a
later warning insert and deferred COMMIT failure, and simultaneous duplicate
attempts (one batch, one refusal). Failed operations leave the selected
targets and challenge unconsumed; the prior clock observation can persist.
Successful operations do not create decks or activate any production path.

Still required: real proof bound to exact protected presentation, owner
enrollment, trusted clock and restore protection, immutable evidence and
currentness at commit, complete #439 policy, actual protected writer,
baseline and initialization paths, legacy route fail-closed behavior and
native Ubuntu engineer UAT. Developer Guide (architecture), Test Cases
(integration and negative controls), Troubleshooting (failure/retry): planned;
User Guide and Engineering Methods not affected. No master edits.
