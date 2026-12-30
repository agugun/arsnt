"""Unprivileged Linux journal durability/refusal tests; no installed authority."""
from contextlib import contextmanager
from dataclasses import replace
import hashlib
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Thread
import unittest
from unittest.mock import patch

from arsnt.core.launcher_job import LauncherJobContext, encode_launcher_job
from arsnt.core.supervisor_retention import SupervisorRetention, SupervisorRetentionError
from arsnt.core.artifact_admission import MAX_ARTIFACT_BYTES

_WORKSPACE = "a" * 64
_GENERATION = "b" * 32
_JOB = LauncherJobContext(_WORKSPACE, _GENERATION, "model", "c" * 64, 20)
_RAW = encode_launcher_job(_JOB)
_OUTPUT = b'{"exact": "not a Core validation test"}\n'


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux owner journal")
class SupervisorRetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.root.chmod(0o700)

    @contextmanager
    def journal(self, workspace=_WORKSPACE):
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            retained = SupervisorRetention(fd, workspace_sha256=workspace)
        finally:
            os.close(fd)
        # The independently duplicated FD survives caller closure.
        with retained:
            yield retained

    def path(self, kind):
        return self.root / (kind + "-" + _WORKSPACE + "-" + _GENERATION)

    def artifact(self):
        return self.root / ("sha256-" + hashlib.sha256(_OUTPUT).hexdigest())

    def ready(self):
        with self.journal() as journal:
            journal.reserve(_RAW)
            journal.retain_completed(_RAW, _OUTPUT)

    def test_reserve_once_and_exact_ready_reopen(self):
        with self.journal() as journal:
            journal.reserve(_RAW)
            with self.assertRaisesRegex(SupervisorRetentionError, "already retained"):
                journal.reserve(_RAW)
            with self.assertRaises(SupervisorRetentionError):
                journal.reserve(encode_launcher_job(replace(_JOB, model_name="different")))
            with self.assertRaises(SupervisorRetentionError):
                journal.load_ready(_GENERATION)
            with self.assertRaises(SupervisorRetentionError):
                journal.retain_completed(encode_launcher_job(replace(_JOB, model_name="different")), _OUTPUT)
            journal.retain_completed(_RAW, _OUTPUT)
            with self.assertRaisesRegex(SupervisorRetentionError, "already retained"):
                journal.retain_completed(_RAW, b"changed")
        with self.journal() as journal:
            self.assertEqual(journal.load_ready(_GENERATION), (_RAW, _OUTPUT))
        for path in (self.path("job"), self.path("ready"), self.artifact()):
            self.assertEqual(path.stat().st_mode & 0o777, 0o400)

    def test_job_and_ready_are_bound_to_owner_selection(self):
        self.ready()
        with self.journal("d" * 64) as journal:
            with self.assertRaises(SupervisorRetentionError):
                journal.reserve(_RAW)
            with self.assertRaises(SupervisorRetentionError):
                journal.load_ready(_GENERATION)
        with self.journal() as journal:
            for gen in ("a"*32, "../path", None):
                with self.subTest(gen=gen), self.assertRaises(SupervisorRetentionError):
                    journal.load_ready(gen)

    def test_corrupt_or_unsafe_records_refuse(self):
        self.ready()
        for path in (self.path("job"), self.path("ready"), self.artifact()):
            original = path.read_bytes()
            with self.subTest(path=path.name), self.journal() as journal:
                path.chmod(0o600)
                with self.assertRaises(SupervisorRetentionError):
                    journal.load_ready(_GENERATION)
                path.write_bytes(b"x" * len(original))
                path.chmod(0o400)
                with self.assertRaises(SupervisorRetentionError):
                    journal.load_ready(_GENERATION)
                path.chmod(0o600)
                path.write_bytes(original)
                path.chmod(0o400)
                alias = self.root / "alias"
                os.link(path, alias)
                try:
                    with self.assertRaises(SupervisorRetentionError):
                        journal.load_ready(_GENERATION)
                finally:
                    alias.unlink()
        self.path("ready").unlink()
        self.path("ready").symlink_to(self.artifact())
        with self.journal() as journal, self.assertRaises(SupervisorRetentionError):
            journal.load_ready(_GENERATION)

    def test_boundaries_and_private_directory(self):
        self.root.chmod(0o755)
        with self.assertRaises(SupervisorRetentionError), self.journal():
            self.fail("unsafe directory accepted")
        self.root.chmod(0o700)
        with self.journal() as journal:
            with self.assertRaises(SupervisorRetentionError):
                journal.retain_completed(_RAW, _OUTPUT)
            journal.reserve(_RAW)
            for raw in (b"", bytearray(b"x"), b"x" * (MAX_ARTIFACT_BYTES + 1)):
                with self.assertRaises(SupervisorRetentionError):
                    journal.retain_completed(_RAW, raw)
            self.assertFalse(self.path("ready").exists())

    def test_sync_failure_refuses_and_explicit_readback_recovers_only_if_ready_exists(self):
        real = os.fsync
        with self.journal() as journal:
            journal.reserve(_RAW)

            def fail_ready_directory(fd):
                if self.path("ready").exists() and os.fstat(fd).st_ino == self.root.stat().st_ino:
                    raise OSError("simulated lost ready-directory sync")
                return real(fd)

            with patch("arsnt.core.supervisor_retention.os.fsync", side_effect=fail_ready_directory):
                with self.assertRaisesRegex(SupervisorRetentionError, "publication unconfirmed"):
                    journal.retain_completed(_RAW, _OUTPUT)
                with self.assertRaises(SupervisorRetentionError):
                    journal.load_ready(_GENERATION)
            self.assertEqual(journal.load_ready(_GENERATION), (_RAW, _OUTPUT))

    def test_concurrent_reservation_has_exactly_one_winner(self):
        gate = Barrier(2)
        results = []

        def reserve():
            with self.journal() as journal:
                gate.wait()
                try:
                    journal.reserve(_RAW)
                except SupervisorRetentionError:
                    results.append("refused")
                else:
                    results.append("won")

        threads = [Thread(target=reserve) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)
            self.assertFalse(t.is_alive())
        self.assertCountEqual(results, ["won", "refused"])

    def test_abrupt_process_exit_after_ready_then_fresh_reopen(self):
        # Real process exit without Python cleanup, not a power-loss claim.
        code = """
import os,sys
sys.path.insert(0,sys.argv[1])
from arsnt.core.supervisor_retention import SupervisorRetention
fd=os.open(sys.argv[2],os.O_RDONLY|os.O_DIRECTORY)
journal=SupervisorRetention(fd,workspace_sha256=sys.argv[3])
journal.reserve(bytes.fromhex(sys.argv[4]))
journal.retain_completed(bytes.fromhex(sys.argv[4]),bytes.fromhex(sys.argv[5]))
os._exit(23)
"""
        result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", code,
                                 str(Path(__file__).resolve().parents[1]), str(self.root),
                                 _WORKSPACE, _RAW.hex(), _OUTPUT.hex()],
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 23, result.stderr)
        with self.journal() as journal:
            self.assertEqual(journal.load_ready(_GENERATION), (_RAW, _OUTPUT))
            with self.assertRaises(SupervisorRetentionError):
                journal.reserve(_RAW)
