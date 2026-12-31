"""Test-only SQLite fixture durability, not authority or field qualification."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from arsnt.core.decision_request_prototype import (
    DecisionRequestError, parse_canonical_decision_request, serialize_canonical_request,
)
from tests.durable_engineer_challenge_rehearsal import DurableSyntheticLifecycle
from tests.engineer_challenge_prototype import SyntheticEnrollment


class DurableTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "synthetic.sqlite"
        vector = json.loads((Path(__file__).parent / "fixtures" /
                             "prototype-decision-request-vectors-v1.json").read_text())["vectors"][0]
        self.request = parse_canonical_decision_request(vector["canonical_json"].encode())
        c = self.request.context
        self.now = c.issued_at
        self.config = dict(workspace_id=c.workspace_id, audience=c.audience, issuer=c.issuer, ttl_seconds=900)
        self.state = DurableSyntheticLifecycle.create(self.path, **self.config)
        self.enrollment = SyntheticEnrollment("eng", frozenset({("accept", "fluid")}))
        self.state.enroll_synthetic(self.enrollment)

    def reopen(self):
        return DurableSyntheticLifecycle(self.path, **self.config)

    def raw(self, **changes):
        c = replace(self.request.context, authority_registry_epoch=self.state.epoch, **changes)
        return serialize_canonical_request(replace(self.request, context=c))

    def issue(self, state=None, raw=None):
        return (state or self.state).issue_synthetic(raw or self.raw(), principal_id="eng", now=self.now)

    def consume(self, challenge, raw, state=None, now=None):
        return (state or self.state).consume_synthetic(challenge.challenge_id, raw, principal_id="eng",
                                                      now=now or self.now)

    def test_exact_restart_lifecycle_and_replay(self):
        raw = self.raw()
        c = self.issue(raw=raw)
        self.assertEqual(self.reopen().epoch, self.state.epoch)
        self.assertIsNone(self.consume(c, raw, self.reopen()))
        with self.assertRaises(DecisionRequestError):
            self.consume(c, raw, self.reopen())
        with self.assertRaises(DecisionRequestError):
            self.issue(self.reopen(), raw)

    def test_child_process_consumes_and_restart_refuses(self):
        raw = self.raw()
        c = self.issue(raw=raw)
        code = ("import json,sys; from tests.durable_engineer_challenge_rehearsal "
                "import DurableSyntheticLifecycle; data=json.load(sys.stdin); "
                "s=DurableSyntheticLifecycle(data['path'], **data['config']); "
                "s.consume_synthetic(data['challenge'], data['raw'].encode(), "
                "principal_id='eng', now=data['now'])")
        data = dict(path=str(self.path), config=self.config, challenge=c.challenge_id,
                    raw=raw.decode(), now=self.now)
        proc = subprocess.run([sys.executable, "-c", code], input=json.dumps(data),
                              text=True, capture_output=True, timeout=20,
                              cwd=Path(__file__).resolve().parent.parent)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with self.assertRaises(DecisionRequestError):
            self.consume(c, raw, self.reopen())

    def test_revocation_and_reenrollment_survive_restart(self):
        raw = self.raw()
        c = self.issue(raw=raw)
        self.reopen().revoke_synthetic("eng")
        self.reopen().enroll_synthetic(self.enrollment)
        with self.assertRaises(DecisionRequestError):
            self.consume(c, raw, self.reopen())
        with self.assertRaises(DecisionRequestError):
            self.issue(self.reopen())
        new_raw = self.raw(request_id="new-request")
        self.consume(self.issue(self.reopen(), new_raw), new_raw, self.reopen())

    def test_expiry_rejection_persists_high_water(self):
        raw = self.raw()
        c = self.issue(raw=raw)
        with self.assertRaisesRegex(DecisionRequestError, "not fresh"):
            self.consume(c, raw, self.reopen(), self.request.context.expires_at)
        with self.assertRaisesRegex(DecisionRequestError, "clock moved backward"):
            self.consume(c, raw, self.reopen(), self.now)

    def test_exact_evidence_substitution_refused_after_restart(self):
        raw = self.raw()
        c = self.issue(raw=raw)
        req = parse_canonical_decision_request(raw)
        other = serialize_canonical_request(replace(req, comment="Different engineering review"))
        with self.assertRaisesRegex(DecisionRequestError, "exact request"):
            self.consume(c, other, self.reopen())
        self.consume(c, raw, self.reopen())

    def test_cross_connection_single_consumer(self):
        raw = self.raw()
        c = self.issue(raw=raw)
        def attempt(_):
            try:
                self.consume(c, raw, self.reopen())
                return 1
            except DecisionRequestError:
                return 0
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(attempt, range(16))), 1)

    def test_cross_connection_single_issue(self):
        raw = self.raw()
        def attempt(_):
            try:
                self.issue(self.reopen(), raw)
                return 1
            except DecisionRequestError:
                return 0
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(attempt, range(16))), 1)

    def test_failure_after_write_rolls_back_issue_and_consume(self):
        raw = self.raw()
        original = self.state._write
        def fail(con, state):
            original(con, state)
            raise RuntimeError("synthetic fault before commit")
        with patch.object(self.state, "_write", side_effect=fail):
            with self.assertRaises(RuntimeError):
                self.issue(raw=raw)
        c = self.issue(self.reopen(), raw)
        with patch.object(self.state, "_write", side_effect=fail):
            with self.assertRaises(RuntimeError):
                self.consume(c, raw)
        self.consume(c, raw, self.reopen())
        with self.assertRaises(DecisionRequestError):
            self.consume(c, raw, self.reopen())

    def test_failure_after_write_rolls_back_registry_edit(self):
        epoch = self.state.epoch
        original = self.state._write
        def fail(con, state):
            original(con, state)
            raise RuntimeError("synthetic fault")
        with patch.object(self.state, "_write", side_effect=fail):
            with self.assertRaises(RuntimeError):
                self.state.revoke_synthetic("eng")
        self.assertEqual(self.reopen().epoch, epoch)
        self.issue(self.reopen())

    def test_wrong_fixture_context_and_existing_database_refused(self):
        for key, value in (("workspace_id", "different"), ("audience", "different"),
                           ("issuer", "different"), ("ttl_seconds", 899)):
            with self.subTest(key=key), self.assertRaises(DecisionRequestError):
                DurableSyntheticLifecycle(self.path, **{**self.config, key: value})
        with self.assertRaises(FileExistsError):
            DurableSyntheticLifecycle.create(self.path, **self.config)
        other = Path(self.tmp.name) / "other.sqlite"
        with sqlite3.connect(other) as con:
            con.execute("CREATE TABLE ordinary (value)")
        digest = other.read_bytes()
        with self.assertRaises(DecisionRequestError):
            DurableSyntheticLifecycle(other, **self.config)
        self.assertEqual(other.read_bytes(), digest)
        missing = Path(self.tmp.name) / "missing.sqlite"
        with self.assertRaises(sqlite3.OperationalError):
            DurableSyntheticLifecycle(missing, **self.config)
        self.assertFalse(missing.exists())

    def test_malformed_snapshot_refused_without_reset(self):
        with sqlite3.connect(self.path) as con:
            con.execute("UPDATE synthetic_lifecycle SET snapshot='{}'")
        before = self.path.read_bytes()
        with self.assertRaises(DecisionRequestError):
            self.reopen()
        self.assertEqual(self.path.read_bytes(), before)

    def test_no_production_reference(self):
        root = Path(__file__).resolve().parent.parent
        for path in (root / "arsnt").rglob("*.py"):
            self.assertNotIn("durable_engineer_challenge_rehearsal", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
