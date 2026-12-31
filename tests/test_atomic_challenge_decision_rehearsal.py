"""Disposable integration of synthetic challenge state and real legacy decisions.

No authority or production route. Test-owned workspace only. The synthetic
clock, enrollment, policy identities and warning evidence are not trusted.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from arsnt.core import db, files, models, review
from arsnt.core.errors import ToolError
from arsnt.core.decision_request_prototype import (
    DecisionRequestError, DecisionContext, DecisionSelection, EvidenceReference,
    PrototypeDecisionRequest, ScopeEvaluationBinding, WarningAcknowledgment,
    PROTOTYPE_DOMAIN, PROTOTYPE_SCHEMA_VERSION, _check_utc_timestamp,
    decision_request_digest, parse_canonical_decision_request, serialize_canonical_request,
)
from tests import test_linked_decision_persistence_rehearsal as prior
from tests.durable_engineer_challenge_rehearsal import _encode, _restore, _snapshot
from tests.engineer_challenge_prototype import SyntheticChallengeLifecycle, SyntheticEnrollment

CONFIG = dict(workspace_id="synthetic-workspace", audience="synthetic-audience",
              issuer="synthetic-issuer", ttl_seconds=900)
ACTOR = "synthetic-engineer"
NOW = "2026-12-31T00:00:00Z"
LATER = "2026-12-31T00:05:00Z"
EXPIRY = "2026-12-31T00:10:00Z"

SCHEMA = """
CREATE TABLE atomic_lab_state (
    id INTEGER PRIMARY KEY CHECK(id=1), snapshot TEXT NOT NULL);
CREATE TABLE atomic_lab_batch (
    challenge_id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE,
    request_digest TEXT NOT NULL, request_bytes BLOB NOT NULL, principal TEXT NOT NULL);
CREATE TABLE atomic_lab_target (
    challenge_id TEXT NOT NULL REFERENCES atomic_lab_batch(challenge_id),
    position INTEGER NOT NULL, approval_id INTEGER NOT NULL UNIQUE REFERENCES approvals(id),
    selection_bytes TEXT NOT NULL, full_submission TEXT NOT NULL,
    PRIMARY KEY(challenge_id, position));
CREATE TABLE atomic_lab_warning (
    challenge_id TEXT NOT NULL, position INTEGER NOT NULL, finding_digest TEXT NOT NULL,
    acknowledgment_bytes TEXT NOT NULL,
    PRIMARY KEY(challenge_id, position, finding_digest),
    FOREIGN KEY(challenge_id, position) REFERENCES atomic_lab_target(challenge_id, position));
"""


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def submission_id(model_id, version_id, report_id, full_timestamp):
    # The canonical submitted_at field has only second resolution. Preserve
    # the exact original legacy UTC microseconds in a domain-separated ID.
    return digest(_encode(["arsnt.synthetic.legacy-submission.v1", "fluid",
                           model_id, version_id, report_id, full_timestamp]))


class AtomicChallengeDecisionFixture:
    """Shared test-only disposable fixture; no installed callers."""
    # Reuse the earlier actual legacy submission fixture, not its record path.
    _submit = prior.TestLinkedDecisionPersistenceRehearsal._submit

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "synthetic-workspace.sqlite"
        db.init_db(self.path)
        self.con = db.connect(self.path)
        self.addCleanup(self.con.close)
        self.con.executescript(SCHEMA)
        state = SyntheticChallengeLifecycle(**CONFIG)
        state.enroll_synthetic(SyntheticEnrollment(ACTOR, frozenset({("accept", "fluid")})))
        self.con.execute("INSERT INTO atomic_lab_state VALUES (1,?)", (_encode(_snapshot(state)),))
        old = self._submit("first")
        models.decide(self.con, "fluid", old.version_id, "approved", "historical fixture",
                      old.report_file_id, qc_ready_at=old.submitted_at)
        # Deterministic mock submission precedes challenge issuance and leaves
        # room for a microsecond resubmission in the same second.
        with patch.object(models, "_now", return_value=datetime(2026, 12, 30, 23, 59, 0, 123456)):
            self.a, self.b = self._submit("first"), self._submit("second")
        self.selections = tuple(self.selection(item) for item in (self.a, self.b))
        self.raw = self.make_request(self.selections)
        with db.transaction(self.con):
            state = self.load(self.con)
            self.challenge = state.issue_synthetic(self.raw, principal_id=ACTOR, now=NOW)
            self.save(self.con, state)

    def selection(self, item):
        h = models.header(self.con, "fluid", item.version_id)
        mid = h["fluid_model_id"]
        report = files.get_file(self.con, item.report_file_id)
        receipt = self.root / f"synthetic-receipt-{item.version_id}.txt"
        receipt.write_text("Synthetic evidence, not an engineering receipt")
        fid = files.register_file(self.con, receipt, "qc_report")
        scope = ScopeEvaluationBinding("fluid", "synthetic-catalog", 1, digest("catalog"),
                                      "synthetic-profile", 1, digest("profile"),
                                      digest(f"run-{mid}"), digest(f"snapshot-{mid}"))
        warning = WarningAcknowledgment(
            "fluid", "synthetic-rule", 1, item.proposed_warning_sha256,
            scope.evaluation_run_sha256, scope.snapshot_sha256,
            (EvidenceReference(f"synthetic-report-{item.version_id}", "report", report["sha256"]),),
            item.proposed_justification, True)
        return DecisionSelection(
            "fluid", mid, item.version_id, digest(f"synthetic-revision-{item.version_id}"),
            submission_id(mid, item.version_id, item.report_file_id, item.submitted_at),
            datetime.fromisoformat(item.submitted_at).strftime("%Y-%m-%dT%H:%M:%SZ"),
            item.report_file_id, report["sha256"], f"synthetic-review-{item.version_id}",
            fid, files.get_file(self.con, fid)["sha256"], digest("synthetic-inventory"),
            digest("synthetic-dependencies"), (scope,), (warning,))

    def make_request(self, selections):
        context = DecisionContext(CONFIG["workspace_id"], CONFIG["audience"], CONFIG["issuer"],
                                  "synthetic-request", NOW, EXPIRY, self.load(self.con).epoch)
        return serialize_canonical_request(PrototypeDecisionRequest(
            PROTOTYPE_DOMAIN, PROTOTYPE_SCHEMA_VERSION, "accept", context, selections))

    @staticmethod
    def load(con):
        return _restore(CONFIG, json.loads(con.execute(
            "SELECT snapshot FROM atomic_lab_state WHERE id=1").fetchone()[0]))

    @staticmethod
    def save(con, state):
        con.execute("UPDATE atomic_lab_state SET snapshot=? WHERE id=1", (_encode(_snapshot(state)),))

    def verify_fixture_assertion(self, con, state, raw, actor, now):
        """Unsigned rehearsal deliberately does not verify a proof."""
        return None

    def record_fixture_assertion(self, con, challenge_id, verified):
        """Unsigned rehearsal deliberately records no proof."""
        assert verified is None

    def apply(self, con, raw=None, actor=ACTOR, now=NOW):
        """Only this test's temporary Core DB; no arbitrary workspace path."""
        raw = self.raw if raw is None else raw
        # Record test clock observation separately: an expired or failed
        # attempt must not make the durable clock rewind. Only the mock clock
        # is committed here, never consumption or an approval.
        current = _check_utc_timestamp(now, "synthetic clock")
        with db.transaction(con):
            state = self.load(con)
            if state._last_time is not None and current < state._last_time:
                raise DecisionRequestError("synthetic clock moved backward")
            state._last_time = current
            self.save(con, state)
        # BEGIN IMMEDIATE: consume, exact legacy guard, real approvals,
        # synthetic linkage and warnings are committed/rolled back together.
        with db.transaction(con):
            state = self.load(con)
            assertion = self.verify_fixture_assertion(con, state, raw, actor, now)
            state.consume_synthetic(self.challenge.challenge_id, raw, principal_id=actor, now=now)
            request = parse_canonical_decision_request(raw)
            if request.purpose != "accept":
                raise DecisionRequestError("accept-only synthetic fixture")
            cid = self.challenge.challenge_id
            con.execute("INSERT INTO atomic_lab_batch VALUES (?,?,?,?,?)",
                        (cid, request.context.request_id, decision_request_digest(request), raw, actor))
            self.record_fixture_assertion(con, cid, assertion)
            for pos, s in enumerate(request.selections):
                h = models.header(con, "fluid", s.version_id)
                stamp = h["qc_ready_at"]
                if (s.component_kind != "fluid" or h["fluid_model_id"] != s.model_id
                        or not stamp or s.submitted_at != datetime.fromisoformat(stamp).strftime("%Y-%m-%dT%H:%M:%SZ")
                        or s.submission_id != submission_id(s.model_id, s.version_id, s.report_file_id, stamp)):
                    raise DecisionRequestError("exact legacy submission changed")
                for fid, expected in ((s.report_file_id, s.report_sha256),
                                      (s.receipt_file_id, s.receipt_file_sha256)):
                    record = files.get_file(con, fid)
                    if record["sha256"] != expected or files.sha256_of(Path(record["path"])) != expected:
                        raise DecisionRequestError("exact fixture evidence changed")
                prior_id = con.execute("SELECT coalesce(max(id),0) FROM approvals").fetchone()[0]
                models.decide(con, "fluid", s.version_id, "approved", actor, s.report_file_id,
                              comment=request.comment, qc_ready_at=stamp)
                approval = con.execute(
                    "SELECT id FROM approvals WHERE id>? AND model_kind='fluid' AND version_id=? "
                    "AND qc_report_file_id=? AND reviewer=? AND decision='approved'",
                    (prior_id, s.version_id, s.report_file_id, actor)).fetchall()
                if len(approval) != 1:
                    raise DecisionRequestError("legacy approval link not unique")
                con.execute("INSERT INTO atomic_lab_target VALUES (?,?,?,?,?)",
                            (cid, pos, approval[0][0], _encode(s.to_dict()), stamp))
                for w in s.warning_acknowledgments:
                    con.execute("INSERT INTO atomic_lab_warning VALUES (?,?,?,?)",
                                (cid, pos, w.finding_sha256, _encode(w.to_dict())))
            self.save(con, state)

    def counts(self, con=None):
        con = self.con if con is None else con
        return tuple(con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in
                     ("approvals", "atomic_lab_batch", "atomic_lab_target", "atomic_lab_warning"))

    def assert_clean(self):
        self.assertEqual(self.counts(), (1, 0, 0, 0))
        self.assertNotIn(self.challenge.challenge_id, self.load(self.con)._consumed)
        self.assertFalse(self.con.in_transaction)
        self.assertEqual(models.header(self.con, "fluid", self.a.version_id)["status"], "qc_ready")

    def assert_committed(self, con=None):
        con = self.con if con is None else con
        self.assertEqual(self.counts(con), (3, 1, 2, 2))
        self.assertIn(self.challenge.challenge_id, self.load(con)._consumed)
        self.assertEqual(con.execute("SELECT request_bytes FROM atomic_lab_batch").fetchone()[0], self.raw)
        self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(tuple(r[0] for r in con.execute("SELECT status FROM fluid_model_versions ORDER BY id")),
                         ("approved", "approved", "approved"))
        rows = con.execute("SELECT t.selection_bytes,t.full_submission,a.version_id,a.qc_report_file_id "
                           "FROM atomic_lab_target t JOIN approvals a ON a.id=t.approval_id ORDER BY position").fetchall()
        for row, s, source in zip(rows, self.selections, (self.a, self.b)):
            self.assertEqual(tuple(row), (_encode(s.to_dict()), source.submitted_at, s.version_id, s.report_file_id))
        warnings = con.execute("SELECT position,finding_digest,acknowledgment_bytes "
                               "FROM atomic_lab_warning ORDER BY position,finding_digest").fetchall()
        self.assertEqual(tuple(tuple(r) for r in warnings), tuple(
            (pos, w.finding_sha256, _encode(w.to_dict()))
            for pos, s in enumerate(self.selections) for w in s.warning_acknowledgments))
        self.assertEqual(con.execute("SELECT reviewer FROM approvals ORDER BY id").fetchone()[0], "historical fixture")
        self.assertEqual(con.execute("SELECT count(*) FROM decks").fetchone()[0], 0)


class TestAtomicChallengeDecisionRehearsal(AtomicChallengeDecisionFixture, unittest.TestCase):
    def test_atomic_linkage_restart_and_replay(self):
        self.apply(self.con)
        con = db.connect(self.path)
        try:
            self.assert_committed(con)
            with self.assertRaisesRegex(DecisionRequestError, "consumed"):
                self.apply(con)
            self.assert_committed(con)
        finally:
            con.close()

    def test_same_report_same_second_resubmission_refused(self):
        models.return_to_draft(self.con, "fluid", self.b.version_id)
        stamp = datetime.fromisoformat(self.b.submitted_at)
        # Force two distinct submissions in exactly the same second.
        with patch.object(models, "_now", return_value=stamp):
            current = models.submit_for_review(self.con, "fluid", self.b.version_id, self.b.report_file_id)
        self.assertNotEqual(current["qc_ready_at"], self.b.submitted_at)
        self.assertEqual(current["qc_ready_at"][:19], self.b.submitted_at[:19])
        with self.assertRaisesRegex(DecisionRequestError, "exact legacy submission changed"):
            self.apply(self.con)
        self.assert_clean()

    def test_report_bytes_drift_second_target_rolls_back(self):
        record = files.get_file(self.con, self.b.report_file_id)
        Path(record["path"]).write_text("Changed bytes")
        with self.assertRaisesRegex(DecisionRequestError, "evidence changed"):
            self.apply(self.con)
        self.assert_clean()

    def test_real_legacy_change_comment_guard_rolls_back_first_target(self):
        feedback = review.add_comment(self.con, "fluid", self.b.version_id,
                                      "Synthetic open change request", "fixture reviewer")
        with self.assertRaisesRegex(ToolError, "open change comment"):
            self.apply(self.con)
        self.assert_clean()
        self.assertIn(feedback["id"], models.open_change_comments(self.con, "fluid", self.b.version_id))

    def test_request_and_principal_substitution_refused(self):
        raw = serialize_canonical_request(replace(parse_canonical_decision_request(self.raw), comment="changed"))
        for candidate, actor in ((raw, ACTOR), (self.raw, "other-engineer")):
            with self.assertRaises(DecisionRequestError):
                self.apply(self.con, candidate, actor)
            self.assert_clean()

    def test_expiry_retains_clock_and_refuses_rewind(self):
        with self.assertRaisesRegex(DecisionRequestError, "not fresh"):
            self.apply(self.con, now=EXPIRY)
        self.assert_clean()
        with self.assertRaisesRegex(DecisionRequestError, "clock moved backward"):
            self.apply(self.con, now=NOW)
        self.assert_clean()

    def test_revocation_refuses(self):
        with db.transaction(self.con):
            state = self.load(self.con)
            state.revoke_synthetic(ACTOR)
            self.save(self.con, state)
        with self.assertRaises(DecisionRequestError):
            self.apply(self.con)
        self.assert_clean()

    def test_late_warning_failure_rolls_back_and_can_retry(self):
        self.con.execute("CREATE TRIGGER fail_late BEFORE INSERT ON atomic_lab_warning WHEN NEW.position=1 "
                         "BEGIN SELECT RAISE(ABORT,'injected warning failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.apply(self.con, now=LATER)
        self.assert_clean()
        with self.assertRaisesRegex(DecisionRequestError, "clock moved backward"):
            self.apply(self.con, now=NOW)
        self.con.execute("DROP TRIGGER fail_late")
        self.apply(self.con, now=LATER)
        self.assert_committed()

    def test_commit_failure_rolls_back_even_consumed_snapshot(self):
        self.con.executescript("""
            CREATE TABLE atomic_lab_deferred (
                challenge_id TEXT REFERENCES atomic_lab_batch(challenge_id) DEFERRABLE INITIALLY DEFERRED);
            CREATE TRIGGER fail_commit AFTER UPDATE ON atomic_lab_state
            WHEN EXISTS (SELECT 1 FROM atomic_lab_batch)
            BEGIN INSERT INTO atomic_lab_deferred VALUES ('missing'); END;
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.apply(self.con)
        self.assert_clean()
        self.assertEqual(self.con.execute("SELECT count(*) FROM atomic_lab_deferred").fetchone()[0], 0)
        self.con.execute("DROP TRIGGER fail_commit")
        self.apply(self.con)
        self.assert_committed()

    def test_concurrent_duplicate_only_one_decision_batch(self):
        barrier = Barrier(2)

        def worker():
            con = db.connect(self.path)
            try:
                barrier.wait(timeout=10)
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
            jobs = [pool.submit(worker) for _ in range(2)]
            self.assertCountEqual([j.result(timeout=20) for j in jobs], ["committed", "refused"])
        self.assert_committed()
