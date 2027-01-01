"""#832: actual SQLite serialization and refusal of an out-of-date adoption.

The fixture seeds approved model identities via the schema triggers in a disposable database. These are synthetic
test approvals, not model QA/QC, a person's acceptance, or simulation results.
"""
import hashlib
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from arsnt.core import db, studies
from arsnt.core.errors import ToolError


class TestAdoptionGuard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.path = root / "opm.db"
        db.init_db(self.path)
        self.con = db.connect(self.path)
        self.addCleanup(self.con.close)
        self.study = "Guard"
        s = studies.init_study(self.con, root / "studies", self.study, "Synthetic adoption fixture")["study"]
        self.sid = s["id"]
        model = s["spec"]["models"]["fluid"]
        self.mid = self.con.execute("INSERT INTO fluid_models(name) VALUES (?)", (model,)).lastrowid
        report = root / "synthetic.html"
        raw = b"<html>Test-only QC fixture</html>"
        report.write_bytes(raw)
        self.fid = self.con.execute("INSERT INTO files(path,sha256,kind) VALUES (?,?,'qc_report')",
                                    (str(report), hashlib.sha256(raw).hexdigest())).lastrowid
        self.v1, self.v2, self.v3 = [self.version() for _ in range(3)]
        self.task("data", "done")
        self.task("fluid", "done", {"version_id": self.v1, "model": model, "version": 1})
        self.task("deck", "done", {"deck_id": 7, "deck": self.study})
        self.task("run", "done", {"run_id": 3, "out_dir": "runs/3"})

    def version(self, approved=True):
        vid = self.con.execute("INSERT INTO fluid_model_versions(fluid_model_id,unit_system,phases) "
                               "VALUES (?,'METRIC','OIL,WATER,GAS')", (self.mid,)).lastrowid
        if approved:
            self.con.execute("UPDATE fluid_model_versions SET qc_json='{}',qc_report_file_id=?,status='qc_ready' "
                             "WHERE id=?", (self.fid, vid))
            self.con.execute("INSERT INTO approvals(model_kind,version_id,decision,reviewer,qc_report_file_id) "
                             "VALUES ('fluid',?,'approved','test-only-fixture',?)", (vid, self.fid))
        return vid

    def task(self, kind, status, result=None):
        self.con.execute("UPDATE study_tasks SET status=?, result_json=COALESCE(?,result_json) "
                         "WHERE study_id=? AND task=?",
                         (status, json.dumps(result) if result else None, self.sid, kind))

    def guard(self, **changes):
        return {"expected_study_id": self.sid, "expected_adopted_version": self.v1,
                "expected_task_status": "done", **changes}

    def adopt(self, target, **guard):
        return studies.adopt(self.con, self.study, "fluid", target, actor="test-only", **guard)

    def snapshot(self):
        return tuple(self.con.iterdump())

    def assert_refused_without_change(self, regex, target, **guard):
        before = self.snapshot()
        with self.assertRaisesRegex(ToolError, regex):
            self.adopt(target, **guard)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.con.in_transaction)

    def test_guarded_replacement_preserves_historical_results(self):
        before_approvals = list(self.con.execute("SELECT * FROM approvals ORDER BY id"))
        result = self.adopt(self.v2, **self.guard())
        self.assertEqual(result["adopted"]["version_id"], self.v2)
        self.assertEqual(result["waiting_again"], ["deck", "run"])
        case = studies.adopted(self.con, self.study)
        self.assertEqual((case["deck"]["deck_id"], case["run"]["run_id"]), (7, 3))
        self.assertFalse(case["deck"]["current"])
        self.assertFalse(case["run"]["current"])
        self.assertEqual(list(self.con.execute("SELECT * FROM approvals ORDER BY id")), before_approvals)

    def test_competing_replacement_from_old_baseline_refuses(self):
        self.adopt(self.v3, **self.guard())
        self.assert_refused_without_change("baseline changed.*refresh", self.v2, **self.guard())
        self.assertEqual(studies.adopted(self.con, self.study)["fluid"]["version_id"], self.v3)

    def test_wrong_study_refuses(self):
        self.assert_refused_without_change("study Guard changed.*refresh", self.v2,
                                           **self.guard(expected_study_id=self.sid + 1))

    def test_reopened_status_conflict_then_current_reopened_adopts(self):
        studies.reopen_task(self.con, self.study, "fluid", actor="test-only")
        self.assert_refused_without_change("baseline changed.*refresh", self.v2, **self.guard())
        out = self.adopt(self.v2, **self.guard(expected_task_status="ready"))
        self.assertEqual(out["adopted"]["version_id"], self.v2)
        self.assertTrue(studies.adopted(self.con, self.study)["fluid"]["current"])

    def test_partial_invalid_and_missing_baseline_refuse(self):
        for invalid in ({"expected_study_id": self.sid},
                        self.guard(expected_adopted_version=0), self.guard(expected_study_id=True),
                        self.guard(expected_task_status="waiting")):
            with self.subTest(invalid=invalid):
                self.assert_refused_without_change("all three expected", self.v2, **invalid)
        self.con.execute("UPDATE study_tasks SET result_json=NULL WHERE study_id=? AND task='fluid'", (self.sid,))
        self.assert_refused_without_change("baseline changed.*refresh", self.v2, **self.guard())

    def test_draft_remains_ineligible(self):
        draft = self.version(approved=False)
        self.assert_refused_without_change("draft", draft, **self.guard())

    def test_legacy_unguarded_call_remains_compatible(self):
        self.adopt(self.v2, **self.guard())
        out = self.adopt(self.v3)
        self.assertEqual(out["adopted"]["version_id"], self.v3)

    def test_two_serialized_writers_only_one_can_replace_same_baseline(self):
        barrier = threading.Barrier(2, timeout=10)
        expected = self.guard()
        def attempt(vid):
            with closing(db.connect(self.path)) as con:
                barrier.wait()
                try:
                    studies.adopt(con, self.study, "fluid", vid, actor="test-only", **expected)
                    return vid, "adopted"
                except ToolError as exc:
                    return vid, exc.message
        approvals = list(self.con.execute("SELECT * FROM approvals ORDER BY id"))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, (self.v2, self.v3)))
        winners = [vid for vid, msg in results if msg == "adopted"]
        self.assertEqual(len(winners), 1)
        loser, = [msg for _, msg in results if msg != "adopted"]
        self.assertIn("baseline changed", loser)
        self.assertEqual(studies.adopted(self.con, self.study)["fluid"]["version_id"], winners[0])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM study_events WHERE study_id=? AND event='adopted'",
                                          (self.sid,)).fetchone()[0], 1)
        self.assertEqual(list(self.con.execute("SELECT * FROM approvals ORDER BY id")), approvals)


if __name__ == "__main__":
    unittest.main()
