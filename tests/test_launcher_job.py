"""Fixed supervisor job contract, independently verified input and refusal paths."""
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from arsnt.core import db, models
from arsnt.core.artifact_admission import ArtifactAdmissionError, admit_artifact_bytes
from arsnt.core.draft_generation_binding import GenerationBindingError
from arsnt.core.launcher_job import (
    LauncherJobContext, create_launcher_job, decode_launcher_job, encode_launcher_job,
    prepare_launcher_job, submit_launcher_job,
)
from tests.test_atomic_fluid_draft import _HEADER, _tables


class NeverRead:
    def read(self, *args):
        raise AssertionError("worker output must not be consumed")


class JobEncodingTests(unittest.TestCase):
    job = LauncherJobContext("a"*64, "b"*32, "fixture model", "c"*64, 12)

    def test_roundtrip_and_strict_schema(self):
        raw = encode_launcher_job(self.job)
        self.assertEqual(decode_launcher_job(raw), self.job)
        data = json.loads(raw)
        for bad in (raw + b" ", b" " + raw, raw + raw, b"\xff", b"{" * 4096,
                    b"x" * 4097, raw.replace(b'"schema":', b'"schema":"duplicate","schema":'),
                    json.dumps({**data, "operation": "prepare"}).encode(),
                    json.dumps({**data, "path": "/tmp/db"}).encode(),
                    json.dumps({**data, "schema": "other"}).encode()):
            with self.subTest(bad=bad[:80]), self.assertRaises(GenerationBindingError):
                decode_launcher_job(bad)

    def test_invalid_field_types_and_values(self):
        for changes in ({"generation_id": "b"}, {"workspace_sha256": "A"*64},
                        {"input_sha256": None}, {"input_size_bytes": True},
                        {"input_size_bytes": 0}, {"input_size_bytes": 4194305},
                        {"model_name": []}, {"model_name": "\n"}, {"model_name": "\ud800"}):
            with self.subTest(changes=changes), self.assertRaises(GenerationBindingError):
                encode_launcher_job(replace(self.job, **changes))


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux artifact store")
class JobPersistenceTests(unittest.TestCase):
    workspace = "a"*64
    generation = "b"*32
    name = "fixture model"
    input_raw = b"trusted synthetic input"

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
        self.receipt = self.admit(self.input_raw)
        self.raw = create_launcher_job(self.fd, self.receipt, workspace_sha256=self.workspace,
                                       generation_id=self.generation, model_name=self.name)
        self.job = decode_launcher_job(self.raw)

    def admit(self, raw):
        return admit_artifact_bytes(self.fd, raw, claimed_sha256=hashlib.sha256(raw).hexdigest())

    def counts(self):
        return [self.con.execute("SELECT count(*) FROM " + table).fetchone()[0] for table in (
            "fluid_generation_preparations", "fluid_generation_outcomes", "fluid_model_versions", "approvals")]

    def prepare(self, raw=None, workspace=None):
        return prepare_launcher_job(self.con, self.fd, self.raw if raw is None else raw,
                                    installed_workspace_sha256=self.workspace if workspace is None else workspace)

    def submit(self, stream, raw=None, workspace=None):
        return submit_launcher_job(self.con, self.fd, self.raw if raw is None else raw, stream,
                                   installed_workspace_sha256=self.workspace if workspace is None else workspace)

    def output(self, changed=False):
        tables = _tables()
        if changed:
            tables["pvto"][0]["mu_o"] += 0.01
        return io.BytesIO(json.dumps({"schema": "arsnt.fluid-draft.v1", "header": _HEADER,
                                      "tables": tables}).encode())

    def test_create_prepare_submit_reopen_exact_retry(self):
        self.assertEqual((self.job.input_sha256, self.job.input_size_bytes),
                         (self.receipt.sha256, len(self.input_raw)))
        self.assertEqual(self.counts(), [0, 0, 0, 0])
        self.assertEqual(self.prepare(), self.input_raw)
        self.assertEqual(self.counts(), [1, 0, 0, 0])
        first = self.submit(self.output())
        self.assertFalse(first["replayed"])
        self.con.close()
        self.con = db.connect(self.path, upgrade=False)
        self.assertEqual(self.prepare(), self.input_raw)
        self.assertEqual(self.submit(self.output()), {**first, "replayed": True})
        self.assertEqual(self.counts(), [1, 1, 1, 0])

    def test_unprepared_and_wrong_workspace_never_read_output(self):
        with self.assertRaises(GenerationBindingError):
            self.submit(NeverRead())
        with self.assertRaises(GenerationBindingError):
            self.prepare(workspace="d"*64)
        self.assertEqual(self.counts(), [0, 0, 0, 0])
        self.prepare()
        with self.assertRaises(GenerationBindingError):
            self.submit(NeverRead(), workspace="d"*64)
        self.assertEqual(self.counts(), [1, 0, 0, 0])
        self.assertEqual(len(list(self.store.iterdir())), 1)

    def test_changed_independent_context_refused(self):
        self.prepare()
        alternate = self.admit(b"other trusted input")
        for altered in (replace(self.job, model_name="other"),
                        replace(self.job, input_sha256=alternate.sha256, input_size_bytes=alternate.size_bytes)):
            raw = encode_launcher_job(altered)
            with self.assertRaises(GenerationBindingError):
                self.prepare(raw)
            with self.assertRaises(GenerationBindingError):
                self.submit(NeverRead(), raw)
        self.assertEqual(self.counts(), [1, 0, 0, 0])

    def test_missing_input_and_wrong_size_refused(self):
        for altered in (replace(self.job, input_sha256="d"*64),
                        replace(self.job, input_size_bytes=self.job.input_size_bytes + 1)):
            with self.assertRaises(ArtifactAdmissionError):
                self.prepare(encode_launcher_job(altered))
        self.assertEqual(self.counts(), [0, 0, 0, 0])
        self.prepare()
        wrong_size = encode_launcher_job(replace(self.job, input_size_bytes=self.job.input_size_bytes + 1))
        with self.assertRaises(ArtifactAdmissionError):
            self.submit(NeverRead(), wrong_size)
        self.assertEqual(self.counts(), [1, 0, 0, 0])

    def test_corrupt_input_refused_before_prepare_and_submit(self):
        path = self.store / ("sha256-" + self.receipt.sha256)
        path.chmod(0o600)
        path.write_bytes(b"x" * len(self.input_raw))
        path.chmod(0o400)
        with self.assertRaises(ArtifactAdmissionError):
            self.prepare()
        self.assertEqual(self.counts(), [0, 0, 0, 0])
        path.chmod(0o600)
        path.write_bytes(self.input_raw)
        path.chmod(0o400)
        self.prepare()
        path.chmod(0o600)
        path.write_bytes(b"x" * len(self.input_raw))
        path.chmod(0o400)
        with self.assertRaises(ArtifactAdmissionError):
            self.submit(NeverRead())
        self.assertEqual(self.counts(), [1, 0, 0, 0])

    def test_missing_input_on_exact_retry_is_fail_closed(self):
        self.prepare()
        self.submit(self.output())
        (self.store / ("sha256-" + self.receipt.sha256)).unlink()
        with self.assertRaises(ArtifactAdmissionError):
            self.submit(NeverRead())
        self.assertEqual(self.counts(), [1, 1, 1, 0])

    def test_stale_snapshot_not_rebased(self):
        self.prepare()
        models.create_validated_fluid_draft(self.con, self.name, _HEADER, _tables(),
                                            expected_latest_version_id=None)
        self.prepare()
        with self.assertRaisesRegex(GenerationBindingError, "stale"):
            self.submit(self.output())
        self.assertEqual(self.counts(), [1, 0, 1, 0])
        self.assertEqual(len(list(self.store.iterdir())), 1)

    def test_changed_output_retry_does_not_publish(self):
        self.prepare()
        self.submit(self.output())
        with self.assertRaises(GenerationBindingError):
            self.submit(self.output(changed=True))
        self.assertEqual(self.counts(), [1, 1, 1, 0])
        self.assertEqual(len(list(self.store.iterdir())), 2)
