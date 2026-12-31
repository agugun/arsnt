"""Test-only composition of real native signature verification with legacy decision writes.

Software-generated ephemeral keys and fabricated UP/UV bits are never
human evidence. No installed code, trust root, production schema or route.
"""
from concurrent.futures import ThreadPoolExecutor
import ctypes
import ctypes.util
from dataclasses import asdict, dataclass, replace
from datetime import datetime
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
from threading import Barrier
import unittest
from unittest.mock import patch

from arsnt.core import db, models
from arsnt.core.decision_request_prototype import (
    DecisionRequestError, parse_canonical_decision_request, serialize_canonical_request,
)
from tests.decision_confirmation_prototype import (
    ReviewChallengeBinding, build_review_presentation, check_review_transcript,
)
from tests.test_atomic_challenge_decision_rehearsal import (
    ACTOR, NOW, LATER, EXPIRY, AtomicChallengeDecisionFixture,
)
from tests.test_fido2_offline_candidate import NativeVerifier, RP

# Exactly the DER SubjectPublicKeyInfo prefix emitted by OpenSSL for an
# uncompressed P-256 point. Refuse other formats: not a general key parser.
P256_SPKI_PREFIX = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200")
CREDENTIAL = "synthetic-software-credential"


@dataclass(frozen=True)
class AssertionFixture:
    presentation: bytes
    transcript: bytes
    authdata: bytes
    signature: bytes
    credential_id: str = CREDENTIAL


class SignedChallengeDecisionTests(AtomicChallengeDecisionFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        strict = os.environ.get("ARSNT_REQUIRE_FIDO2_LAB") == "1"
        try:
            if not sys.platform.startswith("linux"):
                raise OSError("Linux lab required")
            name = ctypes.util.find_library("fido2")
            cls.openssl = shutil.which("openssl")
            if not name or not cls.openssl:
                raise OSError("native libfido2 and OpenSSL required")
            cls.verifier = NativeVerifier(ctypes.CDLL(name))
        except (OSError, AttributeError) as exc:
            if strict:
                raise RuntimeError("required signed challenge lab unavailable") from exc
            raise unittest.SkipTest(str(exc)) from exc

    def openssl_call(self, args, data=None):
        return subprocess.run([self.openssl, *args], input=data, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, check=True, timeout=10).stdout

    def create_key(self, name):
        path = self.root / name
        # Ephemeral software test key in the already-private temp directory.
        self.openssl_call(["ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(path)])
        der = self.openssl_call(["ec", "-in", str(path), "-pubout", "-conv_form",
                                "uncompressed", "-outform", "DER"])
        if not der.startswith(P256_SPKI_PREFIX) or len(der) != len(P256_SPKI_PREFIX) + 65:
            raise RuntimeError("unexpected synthetic public key encoding")
        return path, der[len(P256_SPKI_PREFIX):]

    def setUp(self):
        super().setUp()
        self.key, self.public_key = self.create_key("fixture-key.pem")
        self.binding = ReviewChallengeBinding(**asdict(self.challenge))
        self.display = build_review_presentation(self.raw, self.binding, now=NOW)
        self.assertion = self.sign()
        self.con.execute("""CREATE TABLE signed_lab_proof (
            challenge_id TEXT PRIMARY KEY REFERENCES atomic_lab_batch(challenge_id),
            credential_id TEXT NOT NULL, public_key_sha256 TEXT NOT NULL,
            relying_party BLOB NOT NULL, client_hash BLOB NOT NULL,
            presentation BLOB NOT NULL, transcript BLOB NOT NULL,
            authenticator_data BLOB NOT NULL, signature BLOB NOT NULL)""")

    def sign(self, *, presentation=None, transcript=None, flags=5, rp=RP, key=None):
        # Software can fabricate this authenticator data: it is a test vector,
        # not evidence of physical presence, verified PIN, or trusted display.
        transcript = self.display.transcript if transcript is None else transcript
        presentation = self.display.presentation if presentation is None else presentation
        authdata = hashlib.sha256(rp).digest() + bytes([flags]) + (1).to_bytes(4, "big")
        signature = self.openssl_call(["dgst", "-sha256", "-sign", str(key or self.key)],
                                      authdata + hashlib.sha256(transcript).digest())
        return AssertionFixture(presentation, transcript, authdata, signature)

    def verify_fixture_assertion(self, con, state, raw, actor, now):
        if not con.in_transaction:
            raise AssertionError("verification outside write transaction")
        # These expected values come from test-owned retained state, not the
        # incoming assertion. The real lifecycle separately checks current
        # registry epoch, enrollment, TTL and single use.
        retained = state._challenges.get(self.challenge.challenge_id)
        if retained is None:
            raise DecisionRequestError("unknown retained challenge")
        binding = ReviewChallengeBinding(**asdict(retained))
        proof = self.assertion
        if actor != binding.principal_id or actor != ACTOR or proof.credential_id != CREDENTIAL:
            raise DecisionRequestError("synthetic credential/principal mismatch")
        check_review_transcript(raw, binding, presentation=proof.presentation,
                                transcript=proof.transcript, now=now)
        client_hash = hashlib.sha256(proof.transcript).digest()
        if not self.verifier.verify(proof.authdata, proof.signature, client_hash=client_hash,
                                    rp=RP, public_key=self.public_key):
            raise DecisionRequestError("native signature or required flags refused")
        return (proof.credential_id, hashlib.sha256(self.public_key).hexdigest(), RP, client_hash,
                proof.presentation, proof.transcript, proof.authdata, proof.signature)

    def record_fixture_assertion(self, con, challenge_id, verified):
        con.execute("INSERT INTO signed_lab_proof VALUES (?,?,?,?,?,?,?,?,?)",
                    (challenge_id, *verified))

    def assert_clean(self):
        super().assert_clean()
        self.assertEqual(self.con.execute("SELECT count(*) FROM signed_lab_proof").fetchone()[0], 0)

    def assert_signed(self, con=None):
        con = self.con if con is None else con
        self.assert_committed(con)
        self.assertEqual(tuple(con.execute("SELECT * FROM signed_lab_proof").fetchone()),
                         (self.challenge.challenge_id, CREDENTIAL,
                          hashlib.sha256(self.public_key).hexdigest(), RP,
                          hashlib.sha256(self.assertion.transcript).digest(),
                          self.assertion.presentation, self.assertion.transcript,
                          self.assertion.authdata, self.assertion.signature))

    def test_native_signature_atomic_receipt_and_replay_after_reopen(self):
        self.apply(self.con)
        con = db.connect(self.path)
        try:
            self.assert_signed(con)
            with self.assertRaisesRegex(DecisionRequestError, "consumed"):
                self.apply(con)
            self.assert_signed(con)
        finally:
            con.close()

    def test_valid_signature_for_substituted_transcript_refused(self):
        # Sign the wrong transcript, not just flip its unsigned bytes.
        self.assertion = self.sign(transcript=self.display.transcript + b" ")
        self.assertTrue(self.verifier.verify(self.assertion.authdata, self.assertion.signature,
                          client_hash=hashlib.sha256(self.assertion.transcript).digest(),
                          rp=RP, public_key=self.public_key))
        with self.assertRaisesRegex(DecisionRequestError, "differs from exact binding"):
            self.apply(self.con)
        self.assert_clean()

    def test_changed_request_or_presentation_refused(self):
        changed = serialize_canonical_request(replace(parse_canonical_decision_request(self.raw),
                                                      comment="Different intent"))
        with self.assertRaises(DecisionRequestError):
            self.apply(self.con, changed)
        self.assert_clean()
        self.assertion = replace(self.assertion, presentation=b"substituted display")
        with self.assertRaises(DecisionRequestError):
            self.apply(self.con)
        self.assert_clean()

    def test_wrong_credential_and_principal_refused(self):
        with self.assertRaisesRegex(DecisionRequestError, "credential/principal"):
            self.apply(self.con, actor="different-engineer")
        self.assert_clean()
        self.assertion = replace(self.assertion, credential_id="different-credential")
        with self.assertRaisesRegex(DecisionRequestError, "credential/principal"):
            self.apply(self.con)
        self.assert_clean()

    def test_valid_signature_wrong_key_rp_or_uv_up_refused(self):
        other, _ = self.create_key("other-key.pem")
        for proof in (self.sign(key=other), self.sign(rp=b"other-lab.invalid"),
                      self.sign(flags=1), self.sign(flags=4), self.sign(flags=0)):
            with self.subTest(proof=proof.authdata[:33].hex()):
                self.assertion = proof
                with self.assertRaisesRegex(DecisionRequestError, "native signature"):
                    self.apply(self.con)
                self.assert_clean()

    def test_signature_tamper_refused(self):
        sig = self.assertion.signature
        self.assertion = replace(self.assertion, signature=sig[:-1] + bytes([sig[-1] ^ 1]))
        with self.assertRaisesRegex(DecisionRequestError, "native signature"):
            self.apply(self.con)
        self.assert_clean()

    def test_revocation_and_clock_expiry_refuse_valid_signature(self):
        with db.transaction(self.con):
            state = self.load(self.con)
            state.revoke_synthetic(ACTOR)
            self.save(self.con, state)
        with self.assertRaises(DecisionRequestError):
            self.apply(self.con)
        self.assert_clean()
        with self.assertRaises(DecisionRequestError):
            self.apply(self.con, now=EXPIRY)
        self.assert_clean()
        with self.assertRaisesRegex(DecisionRequestError, "clock moved backward"):
            self.apply(self.con, now=NOW)
        self.assert_clean()

    def test_stale_second_submission_rolls_back_verified_proof(self):
        models.return_to_draft(self.con, "fluid", self.b.version_id)
        with patch.object(models, "_now", return_value=datetime.fromisoformat(self.b.submitted_at)):
            models.submit_for_review(self.con, "fluid", self.b.version_id, self.b.report_file_id)
        with self.assertRaisesRegex(DecisionRequestError, "exact legacy submission changed"):
            self.apply(self.con)
        self.assert_clean()

    def test_late_warning_failure_rolls_back_verified_proof_and_retry(self):
        self.con.execute("CREATE TRIGGER fail_signed_late BEFORE INSERT ON atomic_lab_warning "
                         "WHEN NEW.position=1 BEGIN SELECT RAISE(ABORT,'test warning failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.apply(self.con, now=LATER)
        self.assert_clean()
        self.con.execute("DROP TRIGGER fail_signed_late")
        self.apply(self.con, now=LATER)
        self.assert_signed()

    def test_commit_failure_rolls_back_verified_proof(self):
        self.con.executescript("""
            CREATE TABLE signed_deferred_failure (
                challenge_id TEXT REFERENCES atomic_lab_batch(challenge_id) DEFERRABLE INITIALLY DEFERRED);
            CREATE TRIGGER fail_signed_commit AFTER INSERT ON signed_lab_proof
            BEGIN INSERT INTO signed_deferred_failure VALUES ('missing'); END;
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.apply(self.con)
        self.assert_clean()
        self.assertEqual(self.con.execute("SELECT count(*) FROM signed_deferred_failure").fetchone()[0], 0)
        self.con.execute("DROP TRIGGER fail_signed_commit")
        self.apply(self.con)
        self.assert_signed()

    def test_concurrent_valid_assertion_only_one_commit(self):
        gate = Barrier(2)

        def worker():
            con = db.connect(self.path)
            try:
                gate.wait(timeout=10)
                try:
                    self.apply(con)
                    return "committed"
                except DecisionRequestError as exc:
                    if "consumed" not in str(exc):
                        raise
                    return "refused"
            finally:
                con.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker) for _ in range(2)]
            self.assertCountEqual([f.result(timeout=20) for f in futures], ["committed", "refused"])
        self.assert_signed()
