"""Atomic validated fluid draft regression (#689); no production dispatch."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from arsnt.core import db, files, models
from arsnt.core.errors import ToolError, VALIDATION_FAILED


_HEADER = {"unit_system": "METRIC", "phases": "OIL,WATER,GAS",
           "model_type": "black_oil", "has_disgas": 1, "has_vapoil": 0}


def _tables():
    return {
        "pvto": [dict(rs=r, pressure=p, bo=b, mu_o=m, is_saturated=s)
                 for r, p, b, m, s in ((20, 50, 1.10, 1.20, 1), (20, 150, 1.09, 1.30, 0),
                                       (60, 120, 1.20, .90, 1), (60, 250, 1.18, 1.00, 0),
                                       (100, 200, 1.30, .70, 1), (100, 300, 1.28, .80, 0),
                                       (100, 400, 1.26, .90, 0))],
        "pvdg": [dict(pressure=p, bg=b, mu_g=m) for p, b, m in
                 ((50, .025, .013), (150, .008, .016), (300, .0045, .022), (400, .0038, .025))],
        "pvtw": [dict(p_ref=200, bw=1.02, cw=4.5e-5, mu_w=.4)],
        "density": [dict(oil=850, water=1020, gas=.9)],
    }


class TestAtomicFluidDraft(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "drafts.sqlite"
        db.init_db(self.path)
        self.con = db.connect(self.path)
        self.addCleanup(self.con.close)

    def _create(self, expected=None, tables=None, header=None):
        return models.create_validated_fluid_draft(
            self.con, "fluid fixture", _HEADER if header is None else header,
            _tables() if tables is None else tables, expected_latest_version_id=expected)

    def _count(self, table):
        return self.con.execute("SELECT count(*) FROM " + table).fetchone()[0]

    def _assert_empty(self):
        self.assertFalse(self.con.in_transaction)
        for table in ("fluid_models", "fluid_model_versions", "pvto", "pvdg", "pvtw", "density",
                      "approvals", "decks", "init_reviews", "studies", "fluid_version_sources"):
            self.assertEqual(self._count(table), 0, table)

    def test_success_persists_whole_draft_and_refuses_blind_retry(self):
        result = self._create()
        vid = result["version_id"]
        self.assertEqual(result["status"], "draft")
        self.assertTrue(result["validator"]["passed"])
        other = db.connect(self.path, upgrade=False)
        try:
            self.assertEqual(models.header(other, "fluid", vid)["status"], "draft")
            for table, rows in _tables().items():
                self.assertEqual(other.execute("SELECT count(*) FROM " + table +
                                               " WHERE version_id=?", (vid,)).fetchone()[0], len(rows))
            self.assertEqual(other.execute("PRAGMA foreign_key_check").fetchall(), [])
        finally:
            other.close()
        with self.assertRaisesRegex(ToolError, "latest fluid revision changed"):
            self._create()
        self.assertEqual(self._count("fluid_model_versions"), 1)
        self.assertEqual(self._count("approvals"), 0)

    def test_validation_failure_removes_model_and_all_rows(self):
        t = _tables()
        t["pvto"][1]["bo"] = 1.50
        with self.assertRaises(ToolError) as err:
            self._create(tables=t)
        self.assertEqual(err.exception.code, VALIDATION_FAILED)
        self._assert_empty()
        self._create()

    def test_late_table_failure_rolls_back_model_and_prior_rows(self):
        self.con.execute("CREATE TRIGGER fail_density BEFORE INSERT ON density "
                         "BEGIN SELECT RAISE(ABORT,'injected late write'); END")
        with self.assertRaises(ToolError):
            self._create()
        self._assert_empty()
        self.con.execute("DROP TRIGGER fail_density")
        self._create()

    def test_deferred_commit_failure_rolls_back_everything(self):
        self.con.executescript("""
            CREATE TABLE draft_commit_failure(
                id INTEGER REFERENCES fluid_model_versions(id) DEFERRABLE INITIALLY DEFERRED);
            CREATE TRIGGER fail_commit AFTER INSERT ON density
            BEGIN INSERT INTO draft_commit_failure VALUES (-1); END;
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            self._create()
        self._assert_empty()
        self.assertEqual(self._count("draft_commit_failure"), 0)
        self.con.execute("DROP TRIGGER fail_commit")
        self._create()

    def test_untrusted_source_and_status_fields_and_bad_rows_refused(self):
        for key in ("status", "created_by", "source_deck_file_id", "spec_json", "origin"):
            with self.subTest(key=key):
                with self.assertRaises(ToolError):
                    self._create(header={**_HEADER, key: "untrusted"})
                self._assert_empty()
        for column, value in (("bo", float("inf")), ("bo", "1.5"), ("version_id", 123),
                              ("unexpected", 1), ("bo", True), ("pvtnum", 1.5), ("is_saturated", 1.0)):
            with self.subTest(column=column, value=value):
                rows = _tables()
                rows["pvto"][0][column] = value
                with self.assertRaises(ToolError):
                    self._create(tables=rows)
                self._assert_empty()
        for table in ("approvals", "pvdo", "pvtg"):
            with self.subTest(table=table):
                with self.assertRaises(ToolError):
                    self._create(tables={**_tables(), table: []})
                self._assert_empty()
        for value in (True, -1, "1"):
            with self.subTest(expected=value):
                with self.assertRaises(ToolError):
                    self._create(expected=value)
                self._assert_empty()

    def test_missing_required_table_is_validation_failure(self):
        t = _tables()
        del t["density"]
        with self.assertRaises(ToolError) as err:
            self._create(tables=t)
        self.assertEqual(err.exception.code, VALIDATION_FAILED)
        self._assert_empty()

    def test_old_approved_revision_and_new_draft_remain_distinct(self):
        old = self._create()["version_id"]
        report = self.root / "synthetic.html"
        report.write_text("synthetic legacy QC fixture")
        fid = files.register_file(self.con, report, "qc_report")
        submitted = models.submit_for_review(self.con, "fluid", old, fid)
        models.decide(self.con, "fluid", old, "approved", "synthetic reviewer", fid,
                      qc_ready_at=submitted["qc_ready_at"])
        snapshot = models.get_model(self.con, "fluid", old)
        history = [tuple(r) for r in self.con.execute("SELECT * FROM approvals")]
        new = self._create(expected=old)["version_id"]
        self.assertNotEqual(old, new)
        self.assertEqual(models.header(self.con, "fluid", new)["status"], "draft")
        with self.assertRaisesRegex(ToolError, "latest fluid revision changed"):
            self._create(expected=old)
        self.assertEqual(models.get_model(self.con, "fluid", old), snapshot)
        self.assertEqual([tuple(r) for r in self.con.execute("SELECT * FROM approvals")], history)
        self.assertEqual(self._count("fluid_model_versions"), 2)
        for table in ("decks", "init_reviews", "studies"):
            self.assertEqual(self._count(table), 0)

    def test_concurrent_same_expected_revision_creates_once(self):
        barrier = Barrier(2)
        def submit():
            con = db.connect(self.path, upgrade=False)
            try:
                barrier.wait(timeout=5)
                try:
                    return models.create_validated_fluid_draft(
                        con, "fluid fixture", _HEADER, _tables(), expected_latest_version_id=None)
                except ToolError as error:
                    return error
            finally:
                con.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.submit(submit), pool.submit(submit)
            results = (a.result(timeout=15), b.result(timeout=15))
        self.assertEqual(sum(isinstance(r, dict) for r in results), 1)
        failures = [r for r in results if isinstance(r, ToolError)]
        self.assertEqual(len(failures), 1)
        self.assertIn("latest fluid revision changed", str(failures[0]))
        self.assertEqual(self._count("fluid_model_versions"), 1)
        self.assertEqual(self._count("approvals"), 0)

    def test_legacy_nested_begin_is_still_refused_and_caller_owns_transaction(self):
        with db.transaction(self.con):
            with self.assertRaises(sqlite3.OperationalError):
                models.create_version(self.con, "fluid", "legacy", _HEADER)
            with self.assertRaises(sqlite3.OperationalError):
                self._create()
            self.assertTrue(self.con.in_transaction)
        self._assert_empty()


if __name__ == "__main__":
    unittest.main()
