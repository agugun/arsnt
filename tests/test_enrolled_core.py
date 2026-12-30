"""Local resource/operation regressions; actual DAC checked in Ubuntu lab."""
from contextlib import contextmanager
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arsnt.core import db
from arsnt.core.artifact_admission import ArtifactAdmissionError, admit_artifact_bytes
from arsnt.core.deployment_layout import DeploymentLayoutError
from arsnt.core.draft_generation_binding import GenerationBindingError
from arsnt.core.enrolled_core import EnrolledCoreSettings, prepare_enrolled_job, submit_enrolled_job
from arsnt.core.launcher_job import create_launcher_job, decode_launcher_job, encode_launcher_job
from tests.test_atomic_fluid_draft import _HEADER, _tables


class NeverRead:
    def read(self, *args):
        raise AssertionError("must not consume worker output")


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux private store")
class EnrolledCoreTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "model.db"
        db.init_db(self.path)
        self.path.chmod(0o600)
        self.store = self.root / "store"
        self.store.mkdir(mode=0o700)
        self.fd = os.open(self.store, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.fd)
        self.input = b"independent fixture input"
        receipt = admit_artifact_bytes(self.fd, self.input,
                                       claimed_sha256=hashlib.sha256(self.input).hexdigest())
        self.workspace = "a"*64
        self.settings = EnrolledCoreSettings("b"*64, "/bundle", "/interpreter", str(self.root),
                                             os.geteuid(), os.getegid(), 65534)
        self.job = create_launcher_job(self.fd, receipt, workspace_sha256=self.workspace,
                                       generation_id="c"*32, model_name="fixture model")
        self.audit = self.enterContext(patch("arsnt.core.enrolled_core.audit_enrolled_workspace",
                                             return_value={"workspace_sha256": self.workspace}))
        # Unit fixture does not claim root-owned ancestors or actual
        # non-admin identity. The opted-in Ubuntu fixture verifies those.
        self.enterContext(patch("arsnt.core.enrolled_core._root_directory", self.open_root))

    @contextmanager
    def open_root(self, parts, *, core_identity):
        self.assertEqual("/" + "/".join(parts), str(self.root))
        self.assertEqual(core_identity, (os.geteuid(), os.getegid()))
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            yield fd
        finally:
            os.close(fd)

    def counts(self):
        con = sqlite3.connect(self.path)
        try:
            return [con.execute("SELECT count(*) FROM " + table).fetchone()[0] for table in (
                "fluid_generation_preparations", "fluid_generation_outcomes",
                "fluid_model_versions", "approvals")]
        finally:
            con.close()

    def output(self):
        return io.BytesIO(json.dumps({"schema": "arsnt.fluid-draft.v1", "header": _HEADER,
                                      "tables": _tables()}).encode())

    def test_fixed_prepare_submit_reaudit_and_replay(self):
        self.assertEqual(prepare_enrolled_job(self.settings, self.job), self.input)
        self.assertEqual(self.counts(), [1, 0, 0, 0])
        first = submit_enrolled_job(self.settings, self.job, self.output())
        self.assertEqual(submit_enrolled_job(self.settings, self.job, self.output()),
                         {**first, "replayed": True})
        self.assertEqual(self.counts(), [1, 1, 1, 0])
        self.assertEqual(self.audit.call_count, 3)
        self.assertEqual(self.audit.call_args.kwargs["expected_manifest_sha256"],
                         self.settings.expected_manifest_sha256)

    def test_audit_or_workspace_refusal_precedes_resource_open(self):
        with patch("arsnt.core.enrolled_core._open_fixed_resources") as opened:
            bad_job = encode_launcher_job(replace(decode_launcher_job(self.job),
                                                   workspace_sha256="e"*64))
            with self.assertRaises(GenerationBindingError):
                prepare_enrolled_job(self.settings, bad_job)
            with self.assertRaises(GenerationBindingError):
                submit_enrolled_job(self.settings, bad_job, NeverRead())
            self.audit.side_effect = DeploymentLayoutError("wrong manifest")
            with self.assertRaises(DeploymentLayoutError):
                submit_enrolled_job(self.settings, self.job, NeverRead())
            opened.assert_not_called()
        self.assertEqual(self.counts(), [0, 0, 0, 0])

    def test_missing_db_is_not_created(self):
        self.path.unlink()
        with self.assertRaises(DeploymentLayoutError):
            prepare_enrolled_job(self.settings, self.job)
        self.assertFalse(self.path.exists())

    def test_wrong_schema_refuses_without_migration(self):
        con = sqlite3.connect(self.path)
        try:
            con.execute("PRAGMA user_version = 1")
        finally:
            con.close()
        with self.assertRaisesRegex(DeploymentLayoutError, "current schema"):
            prepare_enrolled_job(self.settings, self.job)
        con = sqlite3.connect(self.path)
        try:
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 1)
        finally:
            con.close()
        self.assertEqual(self.counts(), [0, 0, 0, 0])

    def test_missing_input_after_prepare_never_reads_output(self):
        prepare_enrolled_job(self.settings, self.job)
        (self.store / ("sha256-" + decode_launcher_job(self.job).input_sha256)).unlink()
        with self.assertRaises(ArtifactAdmissionError):
            submit_enrolled_job(self.settings, self.job, NeverRead())
        self.assertEqual(self.counts(), [1, 0, 0, 0])
