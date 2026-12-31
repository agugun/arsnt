"""Offline libfido2 known-answer lab; synthetic keys, never an authority path."""
import ctypes as C
import ctypes.util
import hashlib
import os
import sys
import unittest

# Public test vectors generated once with cryptography ES256; no private key
# retained and no signing implementation or dependency in this test.
RP = b"arsnt-lab.invalid"
CLIENT_HASH = hashlib.sha256(b"ARSNT offline candidate fixture: exact transcript A").digest()
PUBLIC_KEY = bytes.fromhex("041c40b5543ed63eb401cd840ebcb6a398042da91713b9b1d38ef57caa9aa7f9d6b0c156ff9f6afda76bce9b200e7376d0444725a4a7df90ec12addb49d2a5744e")
OTHER_KEY = bytes.fromhex("048c387b30000df38f03e806d7510f5c25a1ae3f85ef302afec49479aad3367b574ed6c127b7be52b11f8d55fd02771a9045b885e17f8528b352811889516dec24")
VECTORS = {
    5: ("9f3f0b09f110c91852fb3f66b6612e4620f7052f2d99be5bb0e9f37362ff564e0500000001",
        "3044022029a6fe52fbfeb1502781cdaadcdab65f9eee2bb633bc2149a5360cc6367281a602204ef653876308b540add8ff83de6884383d9d2f4b1e03b67225854c50b728e2b0"),
    1: ("9f3f0b09f110c91852fb3f66b6612e4620f7052f2d99be5bb0e9f37362ff564e0100000001",
        "304502205fa2dfd6c270345eae865fe01ccfef7fa975ae3797fc27b4b7805ceb52d4d9e5022100ec10207853be9e4e64f43d3fb69d97cc1c01fbd00a2f54ed428b24153ccdd2c7"),
    4: ("9f3f0b09f110c91852fb3f66b6612e4620f7052f2d99be5bb0e9f37362ff564e0400000001",
        "3046022100a10df9799b787f36496cb3cfdb9e28cfd313823ff0316e5cc52e22d8861e106a022100d4430aae90b76b5c5867bd6ba9c9b0d01c82bed84002d5d68b6cdbac3c30d706"),
    0: ("9f3f0b09f110c91852fb3f66b6612e4620f7052f2d99be5bb0e9f37362ff564e0000000001",
        "304602210087e93f541a0d067a9c333e92dda415b4b2bbd27ca1439436bab563e149a87fee0221008a6062b85682283df87ee2cbda6e8beeca021c135abe60c7b53555e0210089d4"),
}


class NativeVerifier:
    """Minimal test-only binding to the documented libfido2 ABI."""
    def __init__(self, lib):
        self.lib = lib
        pointer, size, integer, data = C.c_void_p, C.c_size_t, C.c_int, C.c_char_p
        functions = {
            "fido_init": ([integer], None),
            "fido_assert_new": ([], pointer),
            "fido_assert_free": ([C.POINTER(pointer)], None),
            "es256_pk_new": ([], pointer),
            "es256_pk_free": ([C.POINTER(pointer)], None),
            "es256_pk_from_ptr": ([pointer, data, size], integer),
            "fido_assert_set_count": ([pointer, size], integer),
            "fido_assert_set_rp": ([pointer, data], integer),
            "fido_assert_set_clientdata_hash": ([pointer, data, size], integer),
            "fido_assert_set_authdata_raw": ([pointer, size, data, size], integer),
            "fido_assert_set_sig": ([pointer, size, data, size], integer),
            "fido_assert_set_up": ([pointer, integer], integer),
            "fido_assert_set_uv": ([pointer, integer], integer),
            "fido_assert_verify": ([pointer, size, integer, pointer], integer),
        }
        for name, (args, result) in functions.items():
            fn = getattr(lib, name)
            fn.argtypes = args
            fn.restype = result
        lib.fido_init(0)

    def verify(self, authdata, signature, *, client_hash=CLIENT_HASH,
               rp=RP, public_key=PUBLIC_KEY):
        """Return native verification result, never a decision or proof token."""
        lib = self.lib
        assertion = C.c_void_p(lib.fido_assert_new())
        key = C.c_void_p(lib.es256_pk_new())
        try:
            if not assertion.value or not key.value:
                raise RuntimeError("native allocation failed")
            setters = (
                (lib.es256_pk_from_ptr, (key, public_key, len(public_key))),
                (lib.fido_assert_set_count, (assertion, 1)),
                (lib.fido_assert_set_rp, (assertion, rp)),
                (lib.fido_assert_set_clientdata_hash,
                 (assertion, client_hash, len(client_hash))),
                (lib.fido_assert_set_authdata_raw,
                 (assertion, 0, authdata, len(authdata))),
                (lib.fido_assert_set_sig, (assertion, 0, signature, len(signature))),
                # FIDO_OPT_TRUE = 2, COSE_ES256 = -7.
                (lib.fido_assert_set_up, (assertion, 2)),
                (lib.fido_assert_set_uv, (assertion, 2)),
            )
            for fn, args in setters:
                if fn(*args) != 0:
                    return False
            return lib.fido_assert_verify(assertion, 0, -7, key) == 0
        finally:
            lib.fido_assert_free(C.byref(assertion))
            lib.es256_pk_free(C.byref(key))


def fixture(flags=5):
    return tuple(bytes.fromhex(value) for value in VECTORS[flags])


class OfflineFidoCandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        strict = os.environ.get("ARSNT_REQUIRE_FIDO2_LAB") == "1"
        try:
            if not sys.platform.startswith("linux"):
                raise OSError("Linux lab required")
            name = ctypes.util.find_library("fido2")
            if not name:
                raise OSError("libfido2 not installed")
            cls.verifier = NativeVerifier(C.CDLL(name))
        except (OSError, AttributeError) as exc:
            if strict:
                raise RuntimeError("required libfido2 lab unavailable") from exc
            raise unittest.SkipTest(str(exc)) from exc

    def test_positive_exact_hash_rp_key_and_flags(self):
        self.assertTrue(self.verifier.verify(*fixture()))

    def test_other_transcript(self):
        h = hashlib.sha256(b"ARSNT offline candidate fixture: exact transcript B").digest()
        self.assertFalse(self.verifier.verify(*fixture(), client_hash=h))

    def test_wrong_rp(self):
        self.assertFalse(self.verifier.verify(*fixture(), rp=b"other-lab.invalid"))

    def test_wrong_key(self):
        self.assertFalse(self.verifier.verify(*fixture(), public_key=OTHER_KEY))

    def test_validly_signed_no_uv(self):
        self.assertFalse(self.verifier.verify(*fixture(1)))

    def test_validly_signed_no_up(self):
        self.assertFalse(self.verifier.verify(*fixture(4)))

    def test_validly_signed_neither_flag(self):
        self.assertFalse(self.verifier.verify(*fixture(0)))

    def test_mutated_signature(self):
        data, sig = fixture()
        self.assertFalse(self.verifier.verify(data, sig[:-1] + bytes([sig[-1] ^ 1])))

    def test_mutated_counter(self):
        data, sig = fixture()
        self.assertFalse(self.verifier.verify(data[:-1] + b"\x02", sig))

    def test_truncated_authenticator_data(self):
        data, sig = fixture()
        self.assertFalse(self.verifier.verify(data[:-1], sig))

    def test_truncated_signature(self):
        data, sig = fixture()
        self.assertFalse(self.verifier.verify(data, sig[:-1]))

    def test_malformed_key(self):
        self.assertFalse(self.verifier.verify(*fixture(), public_key=b"not-a-key"))

    def test_invalid_hash_length(self):
        self.assertFalse(self.verifier.verify(*fixture(), client_hash=b"x"))

    def test_same_assertion_again_is_not_replay_protection(self):
        # The native stateless primitive deliberately accepts identical bytes
        # twice. The protected one-time lifecycle must reject the second use.
        self.assertTrue(self.verifier.verify(*fixture()))
        self.assertTrue(self.verifier.verify(*fixture()))
