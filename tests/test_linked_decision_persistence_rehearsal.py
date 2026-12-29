"""Test-only rehearsal: link synthetic batch evidence to real legacy triggers.

No production schema, authority, or decision route. The test class owns a
new temporary Core database; none of the test helpers accepts a user path.
"""
from dataclasses import asdict, dataclass, replace
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from arsnt.core import db, files, models
from arsnt.core.errors import ToolError


@dataclass(frozen=True)
class SyntheticSelection:
    version_id: int
    report_file_id: int
    submitted_at: str
    proposed_warning_sha256: str
    proposed_justification: str


_SCHEMA = """
CREATE TABLE rehearsal_batch (
    request_id TEXT PRIMARY KEY,
    request_sha256 TEXT NOT NULL,
    request_bytes BLOB NOT NULL
);
CREATE TABLE rehearsal_target (
    request_id TEXT NOT NULL REFERENCES rehearsal_batch(request_id),
    position INTEGER NOT NULL,
    approval_id INTEGER NOT NULL UNIQUE REFERENCES approvals(id),
    version_id INTEGER NOT NULL,
    PRIMARY KEY(request_id, position),
    UNIQUE(request_id, version_id)
);
CREATE TABLE rehearsal_warning (
    request_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    finding_sha256 TEXT NOT NULL,
    justification TEXT NOT NULL CHECK(length(trim(justification)) > 0),
    PRIMARY KEY(request_id, position, finding_sha256),
    FOREIGN KEY(request_id, position) REFERENCES rehearsal_target(request_id, position)
);
CREATE TABLE rehearsal_consumption (
    request_id TEXT PRIMARY KEY REFERENCES rehearsal_batch(request_id),
    request_sha256 TEXT NOT NULL
);
"""

# Synthetic finite black-oil table values used only for existing legacy
# submission/transaction regression. Not a policy-qualified field model.
_PVTO = (
    (20, 50, 1.10, 1.20, 1), (20, 150, 1.09, 1.30, 0),
    (60, 120, 1.20, 0.90, 1), (60, 250, 1.18, 1.00, 0),
    (100, 200, 1.30, 0.70, 1), (100, 300, 1.28, 0.75, 0),
    (100, 400, 1.26, 0.80, 0),
)
_PVDG = ((50, 0.025, 0.013), (150, 0.008, 0.016), (300, 0.0045, 0.022), (400, 0.0038, 0.025))


class RehearsalRefusal(ValueError):
    pass


class TestLinkedDecisionPersistenceRehearsal(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        path = self.root / "synthetic-workspace.sqlite"
        db.init_db(path)
        self.con = db.connect(path)
        self.addCleanup(self.con.close)
        # Test-only tables, never installed by Core's schema or migrations.
        self.con.executescript(_SCHEMA)
        self.old = self._submit("first")
        models.decide(self.con, "fluid", self.old.version_id, "approved", "legacy synthetic reviewer",
                      self.old.report_file_id, qc_ready_at=self.old.submitted_at)
        self.historical = tuple(self.con.execute("SELECT * FROM approvals").fetchone())
        self.a = self._submit("first")
        self.b = self._submit("second")
        self.selections = (self.a, self.b)

    def _submit(self, name):
        vid = models.create_version(
            self.con, "fluid", name, {"unit_system": "METRIC", "phases": "OIL,WATER,GAS",
                                     "has_disgas": 1, "has_vapoil": 0})["version_id"]
        tables = {
            "pvto": [dict(rs=r, pressure=p, bo=b, mu_o=m, is_saturated=s) for r, p, b, m, s in _PVTO],
            "pvdg": [dict(pressure=p, bg=b, mu_g=m) for p, b, m in _PVDG],
            "pvtw": [dict(p_ref=200, bw=1.02, cw=4.5e-5, mu_w=0.4)],
            "density": [dict(oil=850, water=1020, gas=0.9)],
        }
        for table, rows in tables.items():
            models.write_tables(self.con, "fluid", vid, table, rows)
        report = self.root / f"synthetic-qc-{vid}.html"
        report.write_text("Synthetic temporary legacy QC report")
        fid = files.register_file(self.con, report, "qc_report")
        submission = models.submit_for_review(self.con, "fluid", vid, fid)
        return SyntheticSelection(vid, fid, submission["qc_ready_at"],
                                  hashlib.sha256(f"synthetic-finding-{vid}".encode()).hexdigest(),
                                  f"Synthetic justification for {vid}")

    def _record(self, request_id, selections):
        """Test fixture only: no verified engineer, challenge or policy.

        Exercise existing legacy decide inside a future-shaped transaction.
        The extra request/intent rows are synthetic and never authoritative.
        """
        raw = json.dumps([asdict(s) for s in selections], sort_keys=True,
                         separators=(",", ":"), ensure_ascii=True).encode("ascii")
        digest = hashlib.sha256(raw).hexdigest()
        con = self.con
        try:
            with db.transaction(con):
                previous = con.execute(
                    "SELECT request_sha256,request_bytes FROM rehearsal_batch WHERE request_id=?",
                    (request_id,)).fetchone()
                if previous is not None:
                    if tuple(previous) != (digest, raw):
                        raise RehearsalRefusal("same request ID with different targets or intents")
                else:
                    con.execute("INSERT INTO rehearsal_batch VALUES (?,?,?)", (request_id, digest, raw))
                    for pos, s in enumerate(selections):
                        prior = con.execute("SELECT coalesce(max(id),0) FROM approvals").fetchone()[0]
                        models.decide(con, "fluid", s.version_id, "approved", "synthetic test reviewer",
                                      s.report_file_id, qc_ready_at=s.submitted_at)
                        now = con.execute(
                            "SELECT id FROM approvals WHERE id>? AND model_kind='fluid' AND version_id=? "
                            "AND decision='approved' AND qc_report_file_id=?",
                            (prior, s.version_id, s.report_file_id)).fetchall()
                        if len(now) != 1:
                            raise RehearsalRefusal("legacy approval link not unique")
                        con.execute("INSERT INTO rehearsal_target VALUES (?,?,?,?)",
                                    (request_id, pos, now[0][0], s.version_id))
                        con.execute("INSERT INTO rehearsal_warning VALUES (?,?,?,?)",
                                    (request_id, pos, s.proposed_warning_sha256, s.proposed_justification))
                    con.execute("INSERT INTO rehearsal_consumption VALUES (?,?)", (request_id, digest))
                # Retry must read the exact complete linked rows, not just
                # a consumed flag or existing request ID.
                used = con.execute("SELECT request_sha256 FROM rehearsal_consumption WHERE request_id=?",
                                   (request_id,)).fetchone()
                rows = tuple(tuple(r) for r in con.execute(
                    "SELECT t.position,t.approval_id,t.version_id,a.model_kind,a.version_id,"
                    "a.qc_report_file_id,a.decision,w.finding_sha256,w.justification "
                    "FROM rehearsal_target t JOIN approvals a ON a.id=t.approval_id "
                    "JOIN rehearsal_warning w ON w.request_id=t.request_id AND w.position=t.position "
                    "WHERE t.request_id=? ORDER BY t.position", (request_id,)))
                if used is None or used[0] != digest or len(rows) != len(selections):
                    raise RehearsalRefusal("incomplete linked receipt")
                for pos, (row, selection) in enumerate(zip(rows, selections)):
                    if (row[0] != pos or row[2:] != (
                            selection.version_id, "fluid", selection.version_id,
                            selection.report_file_id, "approved", selection.proposed_warning_sha256,
                            selection.proposed_justification)):
                        raise RehearsalRefusal("inconsistent linked receipt")
                return rows
        except BaseException:
            # db.transaction currently rolls back body exceptions, but a
            # failure raised by COMMIT can leave the connection in a
            # transaction. The test harness must clean it up explicitly.
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise

    def _state(self):
        return tuple(tuple(r) for r in self.con.execute(
            "SELECT id,status,decided_at FROM fluid_model_versions ORDER BY id"))

    def _history(self):
        return tuple(tuple(r) for r in self.con.execute("SELECT * FROM approvals ORDER BY id"))

    def _counts(self):
        return tuple(self.con.execute("SELECT count(*) FROM rehearsal_" + t).fetchone()[0]
                     for t in ("batch", "target", "warning", "consumption"))

    def _assert_rollback(self, before):
        self.assertFalse(self.con.in_transaction)
        self.assertEqual(self._state(), before)
        self.assertEqual(self._history(), (self.historical,))
        self.assertEqual(self._counts(), (0, 0, 0, 0))
        self.assertEqual(self.con.execute("SELECT count(*) FROM decks").fetchone()[0], 0)

    def test_linked_commit_uses_actual_legacy_approval_ids_and_idempotent_retry(self):
        rows = self._record("batch-1", self.selections)
        self.assertEqual(len(rows), 2)
        self.assertEqual(self._counts(), (1, 2, 2, 1))
        self.assertEqual(self._history()[0], self.historical)
        self.assertEqual(len(self._history()), 3)
        self.assertEqual([r[1] for r in self._state()], ["approved", "approved", "approved"])
        self.assertNotEqual(rows[0][1], rows[1][1])
        reopened = db.connect(self.root / "synthetic-workspace.sqlite")
        try:
            self.assertEqual(reopened.execute("SELECT count(*) FROM approvals").fetchone()[0], 3)
            self.assertEqual(reopened.execute("SELECT count(*) FROM rehearsal_target").fetchone()[0], 2)
            self.assertEqual(reopened.execute("PRAGMA foreign_key_check").fetchall(), [])
        finally:
            reopened.close()
        self.assertEqual(self.con.execute("SELECT count(*) FROM decks").fetchone()[0], 0)
        self.assertEqual(self._record("batch-1", self.selections), rows)
        self.assertEqual(len(self._history()), 3)
        self.assertEqual(self._counts(), (1, 2, 2, 1))
        with self.assertRaisesRegex(RehearsalRefusal, "different targets or intents"):
            self._record("batch-1", (replace(self.a, proposed_justification="changed"), self.b))
        self.assertEqual(len(self._history()), 3)

    def test_stale_second_submission_rolls_back_first_approval_and_trigger(self):
        # A genuine same-report resubmission changes the submission identity.
        models.return_to_draft(self.con, "fluid", self.b.version_id)
        fresh = models.submit_for_review(self.con, "fluid", self.b.version_id, self.b.report_file_id)
        self.assertNotEqual(fresh["qc_ready_at"], self.b.submitted_at)
        before = self._state()
        with self.assertRaises(ToolError):
            self._record("batch-1", self.selections)
        self._assert_rollback(before)
        updated = replace(self.b, submitted_at=fresh["qc_ready_at"])
        self._record("batch-2", (self.a, updated))
        self.assertEqual(self._counts(), (1, 2, 2, 1))

    def test_later_warning_insert_failure_rolls_back_legacy_approvals(self):
        before = self._state()
        self.con.execute("CREATE TRIGGER rehearsal_fail BEFORE INSERT ON rehearsal_warning "
                         "WHEN NEW.position=1 BEGIN SELECT RAISE(ABORT,'test warning failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self._record("batch-1", self.selections)
        self._assert_rollback(before)
        self.con.execute("DROP TRIGGER rehearsal_fail")
        self._record("batch-1", self.selections)
        self.assertEqual(self._counts(), (1, 2, 2, 1))

    def test_later_target_link_failure_rolls_back_legacy_approvals(self):
        before = self._state()
        self.con.execute("CREATE TRIGGER rehearsal_fail BEFORE INSERT ON rehearsal_target "
                         "WHEN NEW.position=1 BEGIN SELECT RAISE(ABORT,'test link failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self._record("batch-1", self.selections)
        self._assert_rollback(before)

    def test_commit_failure_rolls_back_link_and_state_triggers(self):
        before = self._state()
        self.con.executescript("""
            CREATE TABLE rehearsal_deferred_failure (
                request_id TEXT REFERENCES rehearsal_batch(request_id) DEFERRABLE INITIALLY DEFERRED
            );
            CREATE TRIGGER rehearsal_fail_commit AFTER INSERT ON rehearsal_consumption
            BEGIN INSERT INTO rehearsal_deferred_failure VALUES ('nonexistent'); END;
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            self._record("batch-1", self.selections)
        self._assert_rollback(before)
        self.assertEqual(self.con.execute("SELECT count(*) FROM rehearsal_deferred_failure").fetchone()[0], 0)
        self.con.execute("DROP TRIGGER rehearsal_fail_commit")
        self._record("batch-1", self.selections)
        self.assertEqual(self._counts(), (1, 2, 2, 1))

    def test_corrupt_link_refuses_retry_without_applying_more_approvals(self):
        self._record("batch-1", self.selections)
        history, state = self._history(), self._state()
        self.con.execute("DELETE FROM rehearsal_warning WHERE position=1")
        with self.assertRaisesRegex(RehearsalRefusal, "incomplete linked receipt"):
            self._record("batch-1", self.selections)
        self.assertEqual(self._history(), history)
        self.assertEqual(self._state(), state)


if __name__ == "__main__":
    unittest.main()
