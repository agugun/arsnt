"""Real disposable Core draft writes and held pipes; simulated cgroup controls.

No privileged operations, actual enrollment/UID claim, or solver validation.
"""
from contextlib import contextmanager, closing
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arsnt.core import db
from arsnt.core.artifact_admission import admit_artifact_bytes
from arsnt.core.cgroup_resources import WorkerResourceLimits
from arsnt.core.cgroup_scope import CgroupScopeError
from arsnt.core.enrolled_core import EnrolledCoreSettings, prepare_enrolled_job, submit_enrolled_job
from arsnt.core.enrolled_worker_sequence import (
    EnrolledWorkerError, EnrolledSubmitUnconfirmed, HeldWorker, run_enrolled_fluid_job,
    run_retained_enrolled_fluid_job, reconcile_retained_fluid_job,
)
from arsnt.core.launcher_job import create_launcher_job
from arsnt.core.supervisor_retention import SupervisorRetention, SupervisorRetentionError
from arsnt.core.worker_io import WorkerIOError
from arsnt.core.worker_scope import WorkerScopeError
from tests.test_atomic_fluid_draft import _HEADER, _tables
from tests.test_held_worker_start import PlacementControls


_CHILD = """
import json, os, sys
if os.read(int(sys.argv[1]), 1) != b"1":
    sys.exit(3)
os.close(int(sys.argv[1]))
request = json.loads(sys.stdin.buffer.read())
if sys.argv[2] == "fail":
    sys.exit(4)
for row in request["tables"]["pvto"]:
    row["mu_o"] *= request["scale"]
sys.stdout.write(json.dumps({"schema":"arsnt.fluid-draft.v1",
                             "header":request["header"], "tables":request["tables"]}))
"""


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux held pipe fixture")
class EnrolledWorkerSequenceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "model.db"
        db.init_db(self.db)
        self.db.chmod(0o600)
        store = self.root / "store"
        store.mkdir(mode=0o700)
        self.input = json.dumps({"header": _HEADER, "tables": _tables(), "scale": 1.01}).encode()
        fd = os.open(store, os.O_RDONLY | os.O_DIRECTORY)
        try:
            receipt = admit_artifact_bytes(fd, self.input, claimed_sha256=hashlib.sha256(self.input).hexdigest())
            self.job = create_launcher_job(fd, receipt, workspace_sha256="a"*64,
                                           generation_id="c"*32, model_name="enrolled worker fixture")
        finally:
            os.close(fd)
        journal_tmp = TemporaryDirectory()
        self.addCleanup(journal_tmp.cleanup)
        self.journal_path = Path(journal_tmp.name)
        self.journal_path.chmod(0o700)
        self.settings = EnrolledCoreSettings("b"*64, "/bundle", "/interpreter", str(self.root),
                                             os.geteuid(), os.getegid(), 65534)
        self.audit = self.enterContext(patch("arsnt.core.enrolled_core.audit_enrolled_workspace",
                                             return_value={"workspace_sha256": "a"*64}))
        self.enterContext(patch("arsnt.core.enrolled_core._root_directory", self.open_root))
        self.events = []
        self.submissions = []
        self.mode = "normal"
        self.refusal = None
        self.last_output = None
        self.limits = WorkerResourceLimits(64*1024*1024, 0, 8, 25000, 100000)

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
        with closing(sqlite3.connect(self.db)) as con:
            return [con.execute("SELECT count(*) FROM " + t).fetchone()[0] for t in (
                "fluid_generation_preparations", "fluid_generation_outcomes",
                "fluid_model_versions", "approvals")]

    def prepare(self, job):
        self.events.append("prepare")
        self.assertEqual(job, self.job)
        value = prepare_enrolled_job(self.settings, job)
        if self.refusal == "input":
            return b"x" * len(value)
        return value

    def submit(self, job, output):
        self.events.append("submit")
        self.assertEqual(job, self.job)
        self.submissions.append(output)
        self.last_output = output
        result = submit_enrolled_job(self.settings, job, io.BytesIO(output))
        if self.refusal == "lost_receipt":
            raise OSError("synthetic transport failure after commit")
        if self.refusal == "invalid_receipt":
            return {**result, "acceptance_enabled": True}
        return result

    @contextmanager
    def worker(self):
        self.events.append("spawn")
        self.assertEqual(self.counts(), [1, 0, 0, 0])
        with TemporaryDirectory() as tmp:
            fd = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY)
            st = os.fstat(fd)
            r, w = os.pipe()
            proc = None
            try:
                proc = subprocess.Popen([sys.executable, "-I", "-S", "-B", "-c", _CHILD,
                                         str(r), self.mode],
                                        pass_fds=(r,), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, close_fds=True)
                os.close(r)
                r = None
                control = PlacementControls("ambiguous" if self.refusal == "placement" else "normal")
                self.control = control
                read = control.read

                def read_control(name, deadline):
                    # Synthetic population tracks the reaped process unless
                    # the fixture deliberately simulates leftover descendants.
                    if name == "cgroup.events" and proc.returncode is not None and self.mode != "descendant":
                        control.population = False
                    return read(name, deadline)

                def configure(*args, **kwargs):
                    self.events.append("configure")
                    if self.refusal == "configure":
                        raise CgroupScopeError("simulated resource configuration refusal")

                def verify(*args, **kwargs):
                    self.events.append("verify")
                    if self.refusal == "verify":
                        raise CgroupScopeError("simulated readback refusal")

                with patch("arsnt.core.cgroup_scope._ControlFiles", return_value=control), \
                        patch.object(control, "read", side_effect=read_control), \
                        patch("arsnt.core.native_worker_start.configure_empty_scope_limits", side_effect=configure), \
                        patch("arsnt.core.native_worker_start.verify_empty_scope_limits", side_effect=verify):
                    yield HeldWorker(proc, w, fd, (st.st_dev, st.st_ino))
                self.assertEqual(self.counts(), [1, 0, 0, 0])
            finally:
                for pipe in (r, w, fd):
                    if pipe is not None:
                        os.close(pipe)
                if proc is not None:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait(timeout=3)
                    proc.stdin.close()
                    proc.stdout.close()
                self.events.append("owner cleanup")
                if self.refusal == "cleanup":
                    raise EnrolledWorkerError("synthetic unconfirmed owner recovery")

    def run_job(self, job=None, **kwargs):
        return run_enrolled_fluid_job(self.job if job is None else job, core=self,
                                      held_worker=self.worker, limits=self.limits,
                                      timeout_seconds=kwargs.get("timeout_seconds", 5))

    @contextmanager
    def journal(self):
        fd = os.open(self.journal_path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with SupervisorRetention(fd, workspace_sha256="a"*64) as journal:
                yield journal
        finally:
            os.close(fd)

    def run_retained(self, journal):
        return run_retained_enrolled_fluid_job(
            self.job, journal=journal, core=self, held_worker=self.worker,
            limits=self.limits, timeout_seconds=5)

    def assert_no_submission(self):
        self.assertEqual(self.submissions, [])
        self.assertEqual(self.counts()[1:], [0, 0, 0])

    def test_success_and_explicit_exact_replay(self):
        result = self.run_job()
        self.assertEqual(self.events, ["prepare", "spawn", "configure", "verify", "owner cleanup", "submit"])
        self.assertEqual(result["result"], "recorded_draft")
        self.assertFalse(result["replayed"])
        self.assertFalse(result["acceptance_enabled"])
        self.assertEqual(self.counts(), [1, 1, 1, 0])
        with closing(sqlite3.connect(self.db)) as con:
            self.assertAlmostEqual(con.execute("SELECT mu_o FROM pvto ORDER BY rs,pressure LIMIT 1").fetchone()[0],
                                   _tables()["pvto"][0]["mu_o"]*1.01)
        # Explicit submit reconciliation with exact retained bytes; no re-compute.
        replay = self.submit(self.job, self.last_output)
        self.assertEqual(replay, {**result, "replayed": True})
        self.assertEqual(self.counts(), [1, 1, 1, 0])

    def test_input_mismatch_refuses_before_spawn(self):
        self.refusal = "input"
        with self.assertRaisesRegex(EnrolledWorkerError, "differs"):
            self.run_job()
        self.assertEqual(self.events, ["prepare"])
        self.assert_no_submission()

    def test_prepare_refusal_precedes_spawn(self):
        self.audit.side_effect = CgroupScopeError("synthetic enrollment refusal")
        with self.assertRaisesRegex(CgroupScopeError, "enrollment refusal"):
            self.run_job()
        self.assertEqual(self.events, ["prepare"])
        self.assertEqual(self.counts(), [0, 0, 0, 0])

    def test_configure_and_readback_refuse_without_placement_or_submission(self):
        for refusal in ("configure", "verify"):
            self.refusal = refusal
            with self.subTest(refusal=refusal), self.assertRaises(CgroupScopeError):
                self.run_job()
            self.assertEqual(self.control.placements, [])
            self.assert_no_submission()

    def test_ambiguous_placement_never_submits_or_signals_scope(self):
        self.refusal = "placement"
        with self.assertRaisesRegex(CgroupScopeError, "sole worker placement"):
            self.run_job()
        self.assertEqual(len(self.control.placements), 1)
        self.assertEqual(self.control.kills, 0)
        self.assert_no_submission()

    def test_worker_exit_failure_refuses(self):
        self.mode = "fail"
        with self.assertRaisesRegex(WorkerIOError, "worker failed"):
            self.run_job()
        self.assert_no_submission()

    def test_simulated_leftover_descendant_refuses(self):
        self.mode = "descendant"
        with self.assertRaisesRegex(WorkerScopeError, "descendants remain"):
            self.run_job()
        self.assertEqual(self.control.kills, 1)
        self.assert_no_submission()

    def test_owner_cleanup_refuses_even_after_successful_collection(self):
        self.refusal = "cleanup"
        with self.assertRaisesRegex(EnrolledWorkerError, "owner recovery"):
            self.run_job()
        self.assert_no_submission()

    def test_lost_receipt_is_not_retried(self):
        self.refusal = "lost_receipt"
        with self.assertRaises(EnrolledSubmitUnconfirmed) as error:
            self.run_job()
        self.assertEqual(error.exception.trusted_job, self.job)
        self.assertEqual(error.exception.output, self.last_output)
        self.assertEqual(len(self.submissions), 1)
        self.assertEqual(self.counts(), [1, 1, 1, 0])
        self.refusal = None
        self.assertTrue(self.submit(error.exception.trusted_job, error.exception.output)["replayed"])
        self.assertEqual(self.counts(), [1, 1, 1, 0])

    def test_unlocked_receipt_is_unconfirmed_not_success(self):
        self.refusal = "invalid_receipt"
        with self.assertRaises(EnrolledSubmitUnconfirmed) as error:
            self.run_job()
        self.assertEqual(error.exception.output, self.last_output)
        self.assertEqual(len(self.submissions), 1)
        self.assertEqual(self.counts(), [1, 1, 1, 0])

    def test_invalid_timeout_precedes_prepare(self):
        with self.assertRaisesRegex(EnrolledWorkerError, "deadline"):
            self.run_job(timeout_seconds=0)
        self.assertEqual(self.events, [])
        self.assertEqual(self.counts(), [0, 0, 0, 0])


    def test_retained_lost_response_recovers_after_reopen_without_new_compute(self):
        self.refusal = "lost_receipt"
        with self.journal() as journal:
            with self.assertRaises(EnrolledSubmitUnconfirmed):
                self.run_retained(journal)
        self.assertEqual(self.counts(), [1, 1, 1, 0])
        self.assertEqual(self.events, ["prepare", "spawn", "configure", "verify", "owner cleanup", "submit"])
        self.refusal = None
        with self.journal() as journal:
            with self.assertRaisesRegex(SupervisorRetentionError, "already retained"):
                self.run_retained(journal)
            replay = reconcile_retained_fluid_job("c"*32, journal=journal, core=self)
        self.assertTrue(replay["replayed"])
        self.assertFalse(replay["acceptance_enabled"])
        self.assertEqual(self.events[-2:], ["submit", "submit"])
        self.assertEqual(self.submissions[0], self.submissions[1])
        self.assertEqual(self.counts(), [1, 1, 1, 0])

    def test_retained_loss_before_core_commit_recovers_exactly_once(self):
        def before_commit(job, output):
            self.assertEqual(job, self.job)
            self.assertEqual(self.counts(), [1, 0, 0, 0])
            self.last_output = output
            raise OSError("lost transport before Core")

        with self.journal() as journal, patch.object(self, "submit", side_effect=before_commit):
            with self.assertRaises(EnrolledSubmitUnconfirmed):
                self.run_retained(journal)
        self.assertEqual(self.counts(), [1, 0, 0, 0])
        original = self.last_output
        with self.journal() as journal:
            result = reconcile_retained_fluid_job("c"*32, journal=journal, core=self)
        self.assertFalse(result["replayed"])
        self.assertEqual(self.submissions, [original])
        self.assertEqual(self.counts(), [1, 1, 1, 0])

    def test_retention_precedes_submit_and_recovery_rejects_corruption(self):
        submit = self.submit
        def check_ready(job, output):
            with self.journal() as reopened:
                self.assertEqual(reopened.load_ready("c"*32), (job, output))
            return submit(job, output)

        with self.journal() as journal, patch.object(self, "submit", side_effect=check_ready):
            self.run_retained(journal)
        artifact = self.journal_path / ("sha256-" + hashlib.sha256(self.submissions[0]).hexdigest())
        artifact.chmod(0o600)
        artifact.write_bytes(b"damaged")
        artifact.chmod(0o400)
        with self.journal() as journal, self.assertRaises(SupervisorRetentionError):
            reconcile_retained_fluid_job("c"*32, journal=journal, core=self)
        self.assertEqual(len(self.submissions), 1)
        self.assertEqual(self.counts(), [1, 1, 1, 0])

    def test_retention_failure_never_submits_and_no_new_compute(self):
        with self.journal() as journal, patch.object(journal, "retain_completed",
                                                    side_effect=SupervisorRetentionError("disk unavailable")):
            with self.assertRaisesRegex(SupervisorRetentionError, "disk unavailable"):
                self.run_retained(journal)
        self.assert_no_submission()
        self.assertEqual(self.counts(), [1, 0, 0, 0])
        with self.journal() as journal:
            with self.assertRaises(SupervisorRetentionError):
                reconcile_retained_fluid_job("c"*32, journal=journal, core=self)
            with self.assertRaisesRegex(SupervisorRetentionError, "already retained"):
                self.run_retained(journal)
        self.assertEqual(self.events, ["prepare", "spawn", "configure", "verify", "owner cleanup"])

    def test_retained_cleanup_failure_never_marks_ready(self):
        self.refusal = "cleanup"
        with self.journal() as journal:
            with self.assertRaisesRegex(EnrolledWorkerError, "owner recovery"):
                self.run_retained(journal)
        with self.journal() as journal, self.assertRaises(SupervisorRetentionError):
            reconcile_retained_fluid_job("c"*32, journal=journal, core=self)
        self.assert_no_submission()
        self.assertEqual(self.counts(), [1, 0, 0, 0])

    def test_reserve_sync_failure_precedes_prepare(self):
        with self.journal() as journal, patch("arsnt.core.supervisor_retention.os.fsync",
                                               side_effect=OSError("sync failed")):
            with self.assertRaises(SupervisorRetentionError):
                self.run_retained(journal)
        self.assertEqual(self.events, [])
        self.assertEqual(self.counts(), [0, 0, 0, 0])
