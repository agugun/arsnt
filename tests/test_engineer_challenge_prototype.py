"""Synthetic state-machine tests, not provider or engineering acceptance tests."""
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from arsnt.core.decision_request_prototype import (
    DecisionRequestError, parse_canonical_decision_request, serialize_canonical_request,
)
from tests.engineer_challenge_prototype import SyntheticChallengeLifecycle, SyntheticEnrollment


class ChallengeTests(unittest.TestCase):
    def test_synthetic_helper_not_imported_by_production(self):
        root = Path(__file__).resolve().parent.parent
        for path in (root / "arsnt").rglob("*.py"):
            self.assertNotIn("engineer_challenge_prototype", path.read_text(encoding="utf-8"),
                             f"production module {path.relative_to(root)} references test helper")

    def setUp(self):
        vectors = json.loads((Path(__file__).parent / "fixtures"
                              / "prototype-decision-request-vectors-v1.json").read_text())["vectors"]
        self.request = parse_canonical_decision_request(vectors[0]["canonical_json"].encode())
        self.context = self.request.context
        self.now = self.context.issued_at
        self.state = SyntheticChallengeLifecycle(workspace_id=self.context.workspace_id,
                                                 audience=self.context.audience, issuer=self.context.issuer,
                                                 ttl_seconds=900)
        self.enroll("eng", {("accept", "fluid")})

    def enroll(self, principal, actions):
        self.state.enroll_synthetic(SyntheticEnrollment(principal, frozenset(actions)))

    def raw(self, request=None, **changes):
        request = request or self.request
        context = replace(request.context, authority_registry_epoch=self.state.epoch, **changes)
        return serialize_canonical_request(replace(request, context=context))

    def issue(self, raw=None, principal="eng", now=None):
        return self.state.issue_synthetic(raw or self.raw(), principal_id=principal, now=now or self.now)

    def consume(self, challenge, raw=None, principal="eng", now=None):
        return self.state.consume_synthetic(challenge.challenge_id, raw or self.raw(),
                                            principal_id=principal, now=now or self.now)

    def test_exact_single_use(self):
        c = self.issue()
        self.assertIsNone(self.consume(c))
        with self.assertRaises(DecisionRequestError):
            self.consume(c)
        with self.assertRaises(DecisionRequestError):
            self.issue()

    def test_exact_evidence_and_comment(self):
        c = self.issue()
        altered = replace(self.request, comment="Changed review")
        with self.assertRaises(DecisionRequestError):
            self.consume(c, self.raw(altered))
        selection = replace(self.request.selections[0], report_sha256="f" * 64)
        with self.assertRaises(DecisionRequestError):
            self.consume(c, self.raw(replace(self.request, selections=(selection,))))
        self.consume(c)

    def test_principal_mismatch(self):
        self.enroll("other", {("accept", "fluid")})
        c = self.issue()
        with self.assertRaises(DecisionRequestError):
            self.consume(c, principal="other")
        self.consume(c)

    def test_unknown_principal_and_action(self):
        with self.assertRaises(DecisionRequestError):
            self.issue(principal="stranger")
        reject = replace(self.request, purpose="reject", comment="Rejected",
                         selections=(replace(self.request.selections[0], warning_acknowledgments=()),))
        with self.assertRaises(DecisionRequestError):
            self.issue(self.raw(reject))

    def test_all_components_required(self):
        selection = replace(self.request.selections[0], component_kind="geo", model_id=99,
                            version_id=99, review_id="other-review", receipt_file_id=99, report_file_id=100,
                            warning_acknowledgments=())
        batch = replace(self.request, selections=(self.request.selections[0], selection))
        with self.assertRaises(DecisionRequestError):
            self.issue(self.raw(batch))
        self.state.revoke_synthetic("eng")
        self.enroll("eng", {("accept", "fluid"), ("accept", "geo")})
        c = self.issue(self.raw(batch))
        self.consume(c, self.raw(batch))

    def test_revoke_reenroll_invalidates_original(self):
        raw = self.raw()
        c = self.issue(raw)
        self.state.revoke_synthetic("eng")
        self.enroll("eng", {("accept", "fluid")})
        with self.assertRaises(DecisionRequestError):
            self.consume(c, raw)
        with self.assertRaises(DecisionRequestError):
            self.consume(c)
        with self.assertRaises(DecisionRequestError):
            self.issue()

    def test_context_mismatch(self):
        for field in ("workspace_id", "issuer", "audience"):
            with self.subTest(field=field), self.assertRaises(DecisionRequestError):
                self.issue(self.raw(**{field: "different"}))

    def test_expiry_and_clock_rollback(self):
        c = self.issue()
        with self.assertRaises(DecisionRequestError):
            self.consume(c, now=self.context.expires_at)
        with self.assertRaises(DecisionRequestError):
            self.consume(c, now=self.now)

    def test_future_or_old_at_issue(self):
        with self.assertRaises(DecisionRequestError):
            self.issue(now="2026-12-29T09:59:59Z")
        with self.assertRaises(DecisionRequestError):
            self.issue(now="2026-12-29T10:00:01Z")

    def test_ttl_bound(self):
        with self.assertRaises(DecisionRequestError):
            self.issue(self.raw(expires_at="2026-12-29T10:15:01Z"))

    def test_concurrent_consume(self):
        c = self.issue()
        def attempt(_):
            try:
                self.consume(c)
                return 1
            except DecisionRequestError:
                return 0
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(attempt, range(16))), 1)

    def test_bad_enrollment(self):
        for actions in (frozenset(), frozenset({("accept", "*")}), frozenset({("execute", "fluid")})):
            with self.assertRaises(DecisionRequestError):
                SyntheticEnrollment("eng", actions)
        with self.assertRaises(DecisionRequestError):
            self.enroll("eng", {("accept", "geo")})


if __name__ == "__main__":
    unittest.main()
