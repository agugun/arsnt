# Offline ES256 assertion verification candidate (M0A #784)

**Test-only investigation; no provider selection or production authorization.**
Parent #446; follows the local authority investigation (#679). This slice is
independent of #782: its client-data digest represents arbitrary exact
synthetic transcript bytes, not the production canonical transcript format.

The lab calls the installed native libfido2 verifier, not a new cryptographic
implementation. It sets one ES256 assertion, a fixed expected relying-party ID
(the reserved test name arsnt-lab.invalid), a fixed expected 32-byte client-data
hash, an independently supplied public key and mandatory user-presence (UP)
and user-verification (UV) options. The immutable fixture contains raw
authenticator data, public points and DER signatures created once using the
cryptography library; no private key, real credential, signing dependency or
device is needed at test time. The signed flags are synthetic, not evidence
of user presence or user verification by real hardware.

The test only exercises the documented API. It does not implement WebAuthn
client-data/origin validation, untrusted assertion ingestion, credential-ID
lookup, counters, attestation, enrollment, or protected state. The expected
parameters passed to the verifier are lab constants; a future trusted process
must derive them independently rather than accept them from an assertion.

Primary API references:
- [fido_assert_verify](https://developers.yubico.com/libfido2/Manuals/fido_assert_verify.html)
- [fido_assert_set_authdata](https://developers.yubico.com/libfido2/Manuals/fido_assert_set_authdata.html)
- [es256_pk_from_ptr](https://developers.yubico.com/libfido2/Manuals/es256_pk_from_ptr.html)

## Reproduction and measured outcome

On Debian 13 (Python 3.12.16, native libfido2.so.1, no authenticator):
14 tests passed, zero skipped or failed with the strict command below.
Positive verification passed; changed hash, wrong relying party, wrong key,
validly signed missing UP or UV (or both), altered counter/signature,
truncated data/signature, invalid key and invalid hash size were refused.
The same valid assertion verified twice: an explicit negative control
demonstrating that the stateless API does not enforce single use.
This is not evidence of native Ubuntu qualification.

Run the isolated tests without ARSNT runtime dependencies:

```sh
ARSNT_REQUIRE_FIDO2_LAB=1 python -m unittest discover -s tests -v -p test_fido2_offline_candidate.py
```

Without the environment variable, missing native library/API or a non-Linux
host is an explicit skip. With it, an unavailable dependency fails the lab;
no fallback verifier is used. No installation, privileged operations, real
enrollment or workspace modification is performed.

## Remaining gates

- Owner review of provider choice; real hardware with required UV and separate
  owner-managed enrollment, revocation and recovery on native Ubuntu.
- Independently trusted display of exact Core-derived transcript; verify
  challenge, expected credential/algorithm/RP and context using trusted state,
  rather than externally provided expected parameters.
- Protected atomic one-time challenge and decision persistence, source-current
  revalidation, restore/rollback prevention and all legacy-route exclusions.
- Real engineer cancellation, exact-action consent and no-AI UAT before any
  production activation. Windows/WSL2 requires its own host-aware qualification.

Developer Guide (deployment trust architecture), Test Cases (candidate
verification), Troubleshooting (lab dependency): planned; User Guide and
Engineering Methods not affected. No master edits or command-reference changes.
