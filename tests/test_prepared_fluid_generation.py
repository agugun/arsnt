"""Durable Core-owned generation context and one-time seal regression."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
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
from arsnt.core.bound_fluid_draft import persist_bound_fluid_draft
from arsnt.core.draft_generation_binding import (
    DraftGenerationContext, GenerationBindingError, bind_generation_artifact,
)
from arsnt.core.prepared_fluid_generation import (
    prepare_fluid_generation, seal_fluid_generation, load_sealed_fluid_generation,
    invoke_prepared_fluid_once, submit_prepared_fluid_once,
)
from tests.test_atomic_fluid_draft import _HEADER, _tables


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux artifact store")
class PreparedGenerationTests(unittest.TestCase):
    workspace = "a" * 64
    generation = "b" * 32
    input_digest = "c" * 64
    name = "fixture model"

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.path = root / "model.db"
        db.init_db(self.path)
        self.con = db.connect(self.path, upgrade=False)
        self.addCleanup(lambda: self.con.close())
        self.store = root / "store"
        self.store.mkdir(mode=0o700)
        self.fd = os.open(self.store, os.O_DIRECTORY | os.O_RDONLY)
        self.addCleanup(os.close, self.fd)

    def prepare(self, **overrides):
        args = dict(workspace_sha256=self.workspace, generation_id=self.generation,
                    model_name=self.name, input_sha256=self.input_digest)
        return prepare_fluid_generation(self.con, **{**args, **overrides})

    def output(self, changed=False):
        tables = _tables()
        if changed:
            tables["pvto"][0]["mu_o"] += 0.01
        raw = json.dumps({"schema": "arsnt.fluid-draft.v1", "header": _HEADER, "tables": tables}).encode()
        receipt = admit_artifact_bytes(self.fd, raw, claimed_sha256=hashlib.sha256(raw).hexdigest())
        return raw, receipt

    def seal(self, receipt, con=None, **overrides):
        return seal_fluid_generation(self.con if con is None else con, self.fd, receipt,
                                     **{"workspace_sha256": self.workspace,
                                        "generation_id": self.generation, **overrides})

    def load(self, **overrides):
        return load_sealed_fluid_generation(self.con, self.fd,
                                           **{"workspace_sha256": self.workspace,
                                              "generation_id": self.generation, **overrides})

    def invoke(self, raw, **overrides):
        return invoke_prepared_fluid_once(self.con, self.fd, io.BytesIO(raw),
                                          **{"workspace_sha256": self.workspace,
                                             "generation_id": self.generation, **overrides})

    def counts(self):
        return [self.con.execute("SELECT count(*) FROM " + table).fetchone()[0] for table in (
            "fluid_generation_preparations", "fluid_generation_outcomes", "fluid_model_versions", "approvals")]

    def test_preparation_precedes_output_and_reopen_exact_replay(self):
        ctx = self.prepare()
        self.assertEqual(self.counts(), [1, 0, 0, 0])
        self.assertIsNone(ctx.expected_latest_version_id)
        self.con.close()
        self.con = db.connect(self.path, upgrade=False)
        self.assertEqual(self.prepare(), ctx)
        raw, receipt = self.output()
        expected = self.seal(receipt)
        self.assertEqual(expected.context, ctx)
        self.con.close()
        self.con = db.connect(self.path, upgrade=False)
        self.assertEqual(self.load(), expected)
        first = self.invoke(raw)
        self.assertFalse(first["replayed"])
        self.assertEqual(self.counts(), [1, 1, 1, 0])
        self.con.close()
        self.con = db.connect(self.path, upgrade=False)
        self.assertEqual(self.prepare(), ctx)
        self.assertEqual(self.seal(receipt), expected)
        self.assertEqual(self.invoke(raw), {**first, "replayed": True})
        self.assertEqual(self.counts(), [1, 1, 1, 0])

    def test_no_unprepared_or_unsealed_invocation(self):
        raw, receipt = self.output()
        with self.assertRaises(GenerationBindingError):
            self.seal(receipt)
        with self.assertRaises(GenerationBindingError):
            self.invoke(raw)
        self.prepare()
        with self.assertRaises(GenerationBindingError):
            self.load()
        with self.assertRaises(GenerationBindingError):
            self.invoke(raw)
        self.assertEqual(self.counts(), [1, 0, 0, 0])

    def test_exact_context_conflict(self):
        ctx = self.prepare()
        for changes in ({"workspace_sha256": "e"*64}, {"model_name": "other"},
                        {"input_sha256": "e"*64}):
            with self.subTest(changes=changes), self.assertRaises(GenerationBindingError):
                self.prepare(**changes)
        self.assertEqual(self.prepare(), ctx)
        self.assertEqual(self.counts(), [1, 0, 0, 0])

    def test_existing_unprepared_generation_outcome_cannot_be_reserved(self):
        raw, receipt = self.output()
        ctx = DraftGenerationContext(self.workspace, self.generation, self.name,
                                     self.input_digest, None, None)
        persist_bound_fluid_draft(self.con, self.fd, bind_generation_artifact(ctx, raw),
                                  workspace_sha256=self.workspace)
        with self.assertRaisesRegex(GenerationBindingError, "unprepared outcome"):
            self.prepare()
        self.assertEqual(self.counts(), [0, 1, 1, 0])

    def test_same_version_snapshot_stale_before_seal(self):
        vid = models.create_validated_fluid_draft(
            self.con, self.name, _HEADER, _tables(), expected_latest_version_id=None)["version_id"]
        ctx = self.prepare()
        self.assertEqual(ctx.expected_latest_version_id, vid)
        self.con.execute("UPDATE pvto SET mu_o=mu_o+0.01 WHERE version_id=?", (vid,))
        self.assertEqual(self.prepare(), ctx)  # never re-base on retry
        _, receipt = self.output()
        with self.assertRaisesRegex(GenerationBindingError, "stale"):
            self.seal(receipt)
        self.assertEqual(self.counts(), [1, 0, 1, 0])

    def test_stale_after_seal_still_refused_at_persistence(self):
        self.prepare()
        raw, receipt = self.output()
        self.seal(receipt)
        models.create_validated_fluid_draft(self.con, self.name, _HEADER, _tables(),
                                            expected_latest_version_id=None)
        with self.assertRaisesRegex(GenerationBindingError, "stale"):
            self.invoke(raw)
        self.assertEqual(self.counts(), [1, 0, 1, 0])

    def test_changed_artifact_and_wrong_workspace_refused(self):
        self.prepare()
        raw, a = self.output()
        different, b = self.output(changed=True)
        with self.assertRaises(GenerationBindingError):
            self.seal(a, workspace_sha256="e"*64)
        expected = self.seal(a)
        with self.assertRaises(GenerationBindingError):
            self.seal(b)
        with self.assertRaises(GenerationBindingError):
            self.invoke(different)
        with self.assertRaises(GenerationBindingError):
            self.load(workspace_sha256="e"*64)
        self.assertEqual(self.load(), expected)
        self.assertEqual(self.counts(), [1, 0, 0, 0])
        self.assertFalse(self.invoke(raw)["replayed"])

    def test_tampered_admitted_object_refused(self):
        self.prepare()
        raw, receipt = self.output()
        self.seal(receipt)
        p = self.store / ("sha256-" + receipt.sha256)
        p.chmod(0o600)
        p.write_bytes(b"x"*len(raw))
        p.chmod(0o400)
        with self.assertRaises(ArtifactAdmissionError):
            self.invoke(raw)
        self.assertEqual(self.counts(), [1, 0, 0, 0])

    def test_concurrent_different_seals_one_winner(self):
        self.prepare()
        _, a = self.output()
        _, b = self.output(changed=True)
        barrier = Barrier(2)
        def worker(receipt):
            con = db.connect(self.path, upgrade=False)
            try:
                barrier.wait(timeout=5)
                try:
                    return self.seal(receipt, con)
                except GenerationBindingError:
                    return None
            finally:
                con.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            x, y = pool.submit(worker, a), pool.submit(worker, b)
            results = [x.result(timeout=15), y.result(timeout=15)]
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertIn(self.load(), results)
        self.assertEqual(self.counts(), [1, 0, 0, 0])

    def test_failed_seal_commit_remains_unsealed(self):
        self.prepare()
        _, receipt = self.output()
        self.con.executescript("""
            CREATE TABLE seal_commit_failure(id INTEGER REFERENCES fluid_model_versions(id)
                DEFERRABLE INITIALLY DEFERRED);
            CREATE TRIGGER fail_seal AFTER UPDATE ON fluid_generation_preparations
            BEGIN INSERT INTO seal_commit_failure VALUES(-1); END;
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.seal(receipt)
        self.assertFalse(self.con.in_transaction)
        with self.assertRaises(GenerationBindingError):
            self.load()
        self.con.execute("DROP TRIGGER fail_seal")
        self.assertEqual(self.seal(receipt), self.load())

    def test_context_and_seal_immutable_ordinary_sql(self):
        self.prepare()
        for stmt in ("UPDATE fluid_generation_preparations SET model_name='other'",
                     "DELETE FROM fluid_generation_preparations"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.con.execute(stmt)
        _, receipt = self.output()
        self.seal(receipt)
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("UPDATE fluid_generation_preparations SET binding_sha256='other'")

    def test_submit_stale_preparation_refuses_before_artifact_publication(self):
        self.prepare()
        models.create_validated_fluid_draft(self.con, self.name, _HEADER, _tables(),
                                            expected_latest_version_id=None)
        raw = json.dumps({"schema": "arsnt.fluid-draft.v1", "header": _HEADER, "tables": _tables()}).encode()
        with self.assertRaisesRegex(GenerationBindingError, "stale"):
            submit_prepared_fluid_once(self.con, self.fd, io.BytesIO(raw),
                                       workspace_sha256=self.workspace, generation_id=self.generation)
        self.assertEqual(list(self.store.iterdir()), [])
        self.assertEqual(self.counts(), [1, 0, 1, 0])

    def test_submit_recovers_exactly_after_seal_and_final_commit_failure(self):
        self.prepare()
        raw = json.dumps({"schema": "arsnt.fluid-draft.v1", "header": _HEADER, "tables": _tables()}).encode()
        self.con.executescript("""
            CREATE TABLE final_commit_failure(id INTEGER REFERENCES fluid_model_versions(id)
                DEFERRABLE INITIALLY DEFERRED);
            CREATE TRIGGER fail_outcome_commit AFTER INSERT ON fluid_generation_outcomes
            BEGIN INSERT INTO final_commit_failure VALUES(-1); END;
        """)
        def submit(data):
            return submit_prepared_fluid_once(self.con, self.fd, io.BytesIO(data),
                                              workspace_sha256=self.workspace, generation_id=self.generation)
        with self.assertRaises(sqlite3.IntegrityError):
            submit(raw)
        self.assertEqual(self.counts(), [1, 0, 0, 0])
        self.assertEqual(self.load().artifact_sha256, hashlib.sha256(raw).hexdigest())
        with self.assertRaises(GenerationBindingError):
            submit(raw + b" ")
        self.con.execute("DROP TRIGGER fail_outcome_commit")
        self.assertFalse(submit(raw)["replayed"])
        self.assertTrue(submit(raw)["replayed"])
        self.assertEqual(self.counts(), [1, 1, 1, 0])

    def test_upgrade_from_actual_schema_28(self):
        path = self.path.parent / "previous.db"
        with db.connect(path, create=True, upgrade=False) as con:
            con.executescript(db.schema_sql())
            for name, sql in db.MIGRATIONS[:28]:
                if not con.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone():
                    for stmt in db._statements(sql):
                        con.execute(stmt)
            con.execute("PRAGMA user_version=28")
            self.assertEqual(db.pending(con), ["fluid_generation_preparations"])
            self.assertEqual(db.migrate(con), ["fluid_generation_preparations"])
            self.assertEqual(db.pending(con), [])
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], db.schema_version())
            self.assertEqual(con.execute("SELECT count(*) FROM fluid_generation_preparations").fetchone()[0], 0)
        con.close()


if __name__ == "__main__":
    unittest.main()
