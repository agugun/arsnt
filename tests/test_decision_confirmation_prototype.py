"""Exact review byte binding; no provider or production authorization."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.decision_confirmation_prototype import (
    MAX_PRESENTATION_BYTES, ReviewChallengeBinding, build_review_presentation,
    check_review_transcript,
)
from arsnt.core.decision_request_prototype import (
    DecisionRequestError, decision_request_digest, parse_canonical_decision_request,
    serialize_canonical_request,
)
from tests.durable_engineer_challenge_rehearsal import DurableSyntheticLifecycle
from tests.engineer_challenge_prototype import SyntheticEnrollment


def vectors():
    return [parse_canonical_decision_request(v["canonical_json"].encode())
            for v in json.loads((Path(__file__).parent / "fixtures" /
                                 "prototype-decision-request-vectors-v1.json").read_text())["vectors"]]


def retained(request):
    c = request.context
    return ReviewChallengeBinding("challenge-1", "eng", c.request_id,
                                  decision_request_digest(request), c.workspace_id,
                                  c.authority_registry_epoch, c.expires_at)


class ConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.request = vectors()[0]
        self.raw = serialize_canonical_request(self.request)
        self.binding = retained(self.request)
        self.now = self.request.context.issued_at
        self.review = build_review_presentation(self.raw, self.binding, now=self.now)

    def check(self, *, raw=None, binding=None, presentation=None, transcript=None, now=None):
        return check_review_transcript(
            self.raw if raw is None else raw, self.binding if binding is None else binding,
            presentation=self.review.presentation if presentation is None else presentation,
            transcript=self.review.transcript if transcript is None else transcript,
            now=self.now if now is None else now)

    def test_all_vectors_full_request_and_exact_transcript(self):
        for request in vectors():
            with self.subTest(request=request.context.request_id):
                raw = serialize_canonical_request(request)
                binding = retained(request)
                view = build_review_presentation(raw, binding, now=request.context.issued_at)
                display = json.loads(view.presentation)
                transcript = json.loads(view.transcript)
                self.assertEqual(display["request"], json.loads(raw))
                self.assertEqual(display["action"], request.purpose.upper())
                self.assertEqual(display["target_count"], len(request.selections))
                self.assertEqual(display["warning_acknowledgment_count"],
                                 sum(len(s.warning_acknowledgments) for s in request.selections))
                self.assertEqual(transcript["presentation_sha256"], hashlib.sha256(view.presentation).hexdigest())
                self.assertEqual(transcript["request_sha256"], hashlib.sha256(raw).hexdigest())
                self.assertIsNone(check_review_transcript(raw, binding, presentation=view.presentation,
                                                           transcript=view.transcript, now=request.context.issued_at))
                self.assertEqual(view, build_review_presentation(raw, binding, now=request.context.issued_at))

    def test_text_is_reversible_and_safely_framed(self):
        request = replace(self.request, comment='REJECT?\n"action": "ACCEPT" — Café')
        raw = serialize_canonical_request(request)
        view = build_review_presentation(raw, retained(request), now=self.now)
        self.assertEqual(json.loads(view.presentation)["request"]["comment"], request.comment)
        self.assertTrue(view.presentation.isascii())
        self.assertIn(b'\\n', view.presentation)
        self.assertIn(b'\\u00e9', view.presentation)
        self.assertNotIn(b'\n"action":', view.presentation)

    def test_warning_change_and_target_substitution(self):
        sel = self.request.selections[0]
        ack = replace(sel.warning_acknowledgments[0], justification="Different justification")
        for changed in (replace(sel, warning_acknowledgments=(ack,)),
                        replace(sel, version_id=sel.version_id + 1),
                        replace(sel, report_sha256="f" * 64)):
            request = replace(self.request, selections=(changed,))
            raw = serialize_canonical_request(request)
            with self.subTest(changed=changed):
                with self.assertRaises(DecisionRequestError):
                    self.check(raw=raw)
                with self.assertRaises(DecisionRequestError):
                    self.check(raw=raw, binding=retained(request))

    def test_changed_challenge_principal_and_context(self):
        for field, value in (("challenge_id", "other-challenge"), ("principal_id", "other-principal"),
                             ("workspace_id", "other-workspace"), ("request_id", "other-request"),
                             ("request_sha256", "f" * 64), ("registry_epoch", self.binding.registry_epoch + 1),
                             ("expires_at", "2026-12-29T11:00:00Z")):
            with self.subTest(field=field), self.assertRaises(DecisionRequestError):
                self.check(binding=replace(self.binding, **{field: value}))
        for field in ("audience", "issuer"):
            changed = replace(self.request, context=replace(self.request.context, **{field: "other"}))
            with self.subTest(field=field), self.assertRaises(DecisionRequestError):
                self.check(raw=serialize_canonical_request(changed), binding=retained(changed))

    def test_rehashed_forged_presentation_is_not_exact(self):
        display = json.loads(self.review.presentation)
        display["action"] = "REJECT"
        forged = json.dumps(display, sort_keys=True, ensure_ascii=True, indent=2).encode() + b"\n"
        transcript = json.loads(self.review.transcript)
        transcript["presentation_sha256"] = hashlib.sha256(forged).hexdigest()
        with self.assertRaises(DecisionRequestError):
            self.check(presentation=forged, transcript=json.dumps(transcript, sort_keys=True,
                                                                  separators=(",", ":")).encode())

    def test_alternate_serialization_and_malformed_bytes_refused(self):
        for field, value in (("raw", b" " + self.raw), ("presentation", self.review.presentation[:-1]),
                             ("transcript", self.review.transcript + b"\n"),
                             ("transcript", b'{"domain":"bad"}'), ("presentation", "text"),
                             ("transcript", b"x" * 8193), ("presentation", b"x" * (MAX_PRESENTATION_BYTES + 1))):
            with self.subTest(field=field), self.assertRaises(DecisionRequestError):
                self.check(**{field: value})

    def test_bound_refuses_instead_of_truncating(self):
        with patch("tests.decision_confirmation_prototype.MAX_PRESENTATION_BYTES", 50):
            with self.assertRaisesRegex(DecisionRequestError, "no truncation"):
                build_review_presentation(self.raw, self.binding, now=self.now)

    def test_expired_and_future_review_refused(self):
        for now in (self.request.context.expires_at, "2000-01-01T00:00:00Z"):
            with self.subTest(now=now), self.assertRaises(DecisionRequestError):
                self.check(now=now)

    def test_prototype_not_referenced_by_production(self):
        root = Path(__file__).resolve().parent.parent / "arsnt"
        for path in root.rglob("*.py"):
            self.assertNotIn("decision_confirmation_prototype", path.read_text(encoding="utf-8"))
        self.assertFalse((root / "core" / "decision_confirmation_prototype.py").exists())


class LifecycleBindingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "synthetic-review.sqlite"
        request = vectors()[0]
        c = request.context
        self.now = c.issued_at
        self.config = dict(workspace_id=c.workspace_id, audience=c.audience, issuer=c.issuer, ttl_seconds=900)
        self.state = DurableSyntheticLifecycle.create(self.path, **self.config)
        self.enrollment = SyntheticEnrollment("eng", frozenset({("accept", "fluid")}))
        self.state.enroll_synthetic(self.enrollment)
        self.request = replace(request, context=replace(c, authority_registry_epoch=self.state.epoch))
        self.raw = serialize_canonical_request(self.request)
        challenge = self.state.issue_synthetic(self.raw, principal_id="eng", now=self.now)
        self.binding = ReviewChallengeBinding(**asdict(challenge))
        self.view = build_review_presentation(self.raw, self.binding, now=self.now)

    def reopen(self):
        return DurableSyntheticLifecycle(self.path, **self.config)

    def check_and_consume(self, *, presentation=None, transcript=None):
        # Deliberately test-only. Byte equality is not proof, and neither
        # this helper nor the lifecycle performs an engineering decision.
        check_review_transcript(self.raw, self.binding,
                                presentation=self.view.presentation if presentation is None else presentation,
                                transcript=self.view.transcript if transcript is None else transcript,
                                now=self.now)
        self.reopen().consume_synthetic(self.binding.challenge_id, self.raw,
                                        principal_id=self.binding.principal_id, now=self.now)

    def test_mismatch_then_exact_and_replay_after_reopen(self):
        with self.assertRaises(DecisionRequestError):
            self.check_and_consume(presentation=b"substituted")
        self.check_and_consume()
        with self.assertRaises(DecisionRequestError):
            self.check_and_consume()

    def test_revoked_challenge_refused_even_when_bytes_match(self):
        self.reopen().revoke_synthetic("eng")
        self.reopen().enroll_synthetic(self.enrollment)
        with self.assertRaises(DecisionRequestError):
            self.check_and_consume()

    def test_only_one_synthetic_consume_with_concurrency(self):
        def attempt(_):
            try:
                self.check_and_consume()
                return 1
            except DecisionRequestError:
                return 0
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(attempt, range(8))), 1)


if __name__ == "__main__":
    unittest.main()
