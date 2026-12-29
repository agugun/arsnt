"""Disposable real-Core DB and store tests for bound draft creation."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from arsnt.core import db, models
from arsnt.core.artifact_admission import ArtifactAdmissionError, admit_artifact_bytes
from arsnt.core.bound_fluid_draft import capture_latest_snapshot, persist_bound_fluid_draft
from arsnt.core.draft_generation_binding import (
    DraftGenerationContext, GenerationBindingError, bind_generation_artifact,
)
from arsnt.core.errors import ToolError
from tests.test_atomic_fluid_draft import _HEADER, _tables


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux admission candidate")
class BoundDraftTests(unittest.TestCase):
    workspace = "a" * 64

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.path = root / "drafts.db"
        db.init_db(self.path)
        self.con = db.connect(self.path)
        self.addCleanup(lambda: self.con.close())
        self.store = root / "store"
        self.store.mkdir(mode=0o700)
        self.fd = os.open(self.store, os.O_DIRECTORY | os.O_RDONLY)
        self.addCleanup(os.close, self.fd)

    def prepare(self, generation="b"*32, raw=None, tables=None, model="fluid fixture"):
        current, snapshot = capture_latest_snapshot(self.con, model)
        ctx = DraftGenerationContext(self.workspace, generation, model, "c"*64, current, snapshot)
        if raw is None:
            raw = json.dumps({"schema": "arsnt.fluid-draft.v1", "header": _HEADER,
                              "tables": _tables() if tables is None else tables}).encode()
        receipt = admit_artifact_bytes(self.fd, raw, claimed_sha256=hashlib.sha256(raw).hexdigest())
        return bind_generation_artifact(ctx, raw), receipt

    def submit(self, binding, con=None, workspace=None):
        return persist_bound_fluid_draft(self.con if con is None else con, self.fd, binding,
                                         workspace_sha256=self.workspace if workspace is None else workspace)

    def count(self, table):
        return self.con.execute("SELECT count(*) FROM " + table).fetchone()[0]

    def assert_counts(self, n):
        self.assertEqual(self.count("fluid_model_versions"), n)
        self.assertEqual(self.count("fluid_generation_outcomes"), n)
        self.assertEqual(self.count("approvals"), 0)
        self.assertFalse(self.con.in_transaction)

    def test_commit_and_exact_retry_after_reopen_and_change(self):
        binding, _ = self.prepare()
        first = self.submit(binding)
        self.assertFalse(first["replayed"])
        vid = first["recorded_draft"]["version_id"]
        self.assertEqual(first["recorded_draft"]["status"], "draft")
        self.assertTrue(first["recorded_draft"]["validator"]["passed"])
        self.con.close()
        self.con = db.connect(self.path)
        models.update_draft(self.con, "fluid", vid, {"user_description": "later edit"})
        replay = self.submit(binding)
        self.assertTrue(replay["replayed"])
        self.assertEqual(first["recorded_draft"], replay["recorded_draft"])
        self.assert_counts(1)
        self.assertEqual(self.count("pvto"), len(_tables()["pvto"]))

    def test_reuse_id_different_binding_refused(self):
        binding, _ = self.prepare()
        self.submit(binding)
        changed, _ = self.prepare()
        with self.assertRaisesRegex(GenerationBindingError, "already used"):
            self.submit(changed)
        self.assert_counts(1)

    def test_cross_workspace_and_tampered_binding(self):
        binding, _ = self.prepare()
        with self.assertRaises(GenerationBindingError):
            self.submit(binding, workspace="d"*64)
        with self.assertRaises(GenerationBindingError):
            self.submit(replace(binding, binding_sha256="d"*64))
        self.assert_counts(0)

    def test_same_version_mutation_refused(self):
        first, _ = self.prepare()
        vid = self.submit(first)["recorded_draft"]["version_id"]
        pending, _ = self.prepare("d"*32)
        self.con.execute("UPDATE pvto SET mu_o=mu_o+0.01 WHERE version_id=?", (vid,))
        now, digest = capture_latest_snapshot(self.con, "fluid fixture")
        self.assertEqual(now, pending.context.expected_latest_version_id)
        self.assertNotEqual(digest, pending.context.expected_latest_snapshot_sha256)
        with self.assertRaisesRegex(GenerationBindingError, "stale"):
            self.submit(pending)
        self.assert_counts(1)

    def test_new_generation_after_refresh_creates_distinct_draft(self):
        original, _ = self.prepare()
        old = self.submit(original)["recorded_draft"]["version_id"]
        pending, _ = self.prepare("d"*32)
        self.assertEqual(pending.context.expected_latest_version_id, old)
        new = self.submit(pending)["recorded_draft"]["version_id"]
        self.assertNotEqual(new, old)
        self.assert_counts(2)
        self.assertTrue(self.submit(original)["replayed"])
        self.assertEqual(self.count("pvto"), 2*len(_tables()["pvto"]))

    def test_new_revision_stale_guard(self):
        a, _ = self.prepare()
        b, _ = self.prepare("d"*32)
        self.submit(a)
        with self.assertRaises(GenerationBindingError):
            self.submit(b)
        self.assert_counts(1)

    def test_corrupt_artifact_refusal_even_on_retry(self):
        binding, receipt = self.prepare()
        self.submit(binding)
        file = self.store / ("sha256-" + receipt.sha256)
        file.chmod(0o600)
        file.write_bytes(b"x"*receipt.size_bytes)
        file.chmod(0o400)
        with self.assertRaises(ArtifactAdmissionError):
            self.submit(binding)
        self.assert_counts(1)

    def test_duplicate_unknown_and_malformed_json(self):
        for raw in (b'{"schema":"arsnt.fluid-draft.v1","header":{},"header":{},"tables":{}}',
                    b'{"schema":"arsnt.fluid-draft.v1","header":{},"tables":{},"model_name":"evil"}',
                    b'{"schema":"arsnt.fluid-draft.v1","header":{"x":NaN},"tables":{}}',
                    b'\xff', b'['*1500+b']'*1500):
            with self.subTest(raw=raw[:80]):
                binding, _ = self.prepare(raw=raw)
                with self.assertRaises(GenerationBindingError):
                    self.submit(binding)
                self.assert_counts(0)

    def test_legacy_validation_rollback(self):
        tables = _tables()
        tables["pvto"][1]["bo"] = 1.50
        binding, _ = self.prepare(tables=tables)
        with self.assertRaises(ToolError):
            self.submit(binding)
        self.assert_counts(0)
        self.assertEqual(self.count("pvto"), 0)

    def test_late_receipt_failure_and_retry(self):
        binding, _ = self.prepare()
        self.con.execute("CREATE TRIGGER fail_outcome BEFORE INSERT ON fluid_generation_outcomes "
                         "BEGIN SELECT RAISE(ABORT,'injected receipt failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.submit(binding)
        self.assert_counts(0)
        self.assertEqual(self.count("pvto"), 0)
        self.con.execute("DROP TRIGGER fail_outcome")
        self.submit(binding)
        self.assert_counts(1)

    def test_deferred_commit_failure(self):
        binding, _ = self.prepare()
        self.con.executescript("""
            CREATE TABLE commit_fail(id INTEGER REFERENCES fluid_model_versions(id)
                DEFERRABLE INITIALLY DEFERRED);
            CREATE TRIGGER fail_commit AFTER INSERT ON fluid_generation_outcomes
            BEGIN INSERT INTO commit_fail VALUES(-1); END;
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.submit(binding)
        self.assert_counts(0)
        self.assertEqual(self.count("commit_fail"), 0)
        self.con.execute("DROP TRIGGER fail_commit")
        self.submit(binding)
        self.assert_counts(1)

    def test_exact_concurrent_requests_return_one_creation(self):
        binding, _ = self.prepare()
        barrier = Barrier(2)
        def work():
            con = db.connect(self.path, upgrade=False)
            try:
                barrier.wait(timeout=5)
                return self.submit(binding, con)
            finally:
                con.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.submit(work), pool.submit(work)
            results = [a.result(timeout=15), b.result(timeout=15)]
        self.assertEqual(sorted(r["replayed"] for r in results), [False, True])
        self.assertEqual(results[0]["recorded_draft"], results[1]["recorded_draft"])
        self.assert_counts(1)

    def test_migration_and_append_only(self):
        self.con.execute("DROP TABLE fluid_generation_outcomes")
        self.con.execute(f"PRAGMA user_version={db.schema_version()-1}")
        self.assertEqual(db.migrate(self.con), ["fluid_generation_outcomes"])
        self.assertEqual(db.migrate(self.con), [])
        binding, _ = self.prepare()
        self.submit(binding)
        for stmt in ("UPDATE fluid_generation_outcomes SET result_json='{}'",
                     "DELETE FROM fluid_generation_outcomes"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.con.execute(stmt)
        self.assert_counts(1)


if __name__ == "__main__":
    unittest.main()
