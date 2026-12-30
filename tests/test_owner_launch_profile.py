"""Default contract tests with actual private records/locks, mocked root audit."""
from contextlib import contextmanager
from dataclasses import asdict
import fcntl
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from arsnt.core.cgroup_resources import WorkerResourceLimits
from arsnt.core.deployment_layout import DeploymentLayoutError
from arsnt.core.enrolled_core import EnrolledCoreSettings
from arsnt.core.launcher_job import LauncherJobContext, encode_launcher_job
from arsnt.core.owner_launch_profile import (
    OwnerLaunchProfileError, _canonical, parse_launch_profile, run_profile_fluid_job,
    reconcile_profile_fluid_job, revoke_launch_profile,
)
from arsnt.core.supervisor_retention import SupervisorRetention


class OwnerLaunchProfileTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.directory = base / "profile"
        self.retention = base / "journal"
        for path in (self.directory, self.retention):
            path.mkdir(mode=0o700)
        self.settings = EnrolledCoreSettings("c"*64, "/bundle", "/interpreter", "/private", 1001, 1001, 1002)
        self.job = encode_launcher_job(LauncherJobContext("a"*64, "b"*32, "fixture", "d"*64, 1))
        self.limits = WorkerResourceLimits(64*1024*1024, 0, 8, 25000, 100000)
        self.policy = {"schema": "arsnt.owner-launch-profile.v1", "profile_id": "e"*64,
                       "settings": asdict(self.settings), "workspace_sha256": "a"*64,
                       "retention_path": str(self.retention), "operations": ["reconcile", "run"],
                       "limits": asdict(self.limits), "worker_timeout_seconds": 10,
                       "core_timeout_seconds": 15}
        self.pin = self.publish_profile()
        self.worker = Mock()
        self.identity = self.enterContext(patch("arsnt.core.owner_launch_profile._require_owner_supervisor"))
        self.enterContext(patch("arsnt.core.owner_launch_profile._root_directory", self.open_directory))
        self.enterContext(patch("arsnt.core.owner_launch_profile._measure", self.measure))
        self.audit = self.enterContext(patch("arsnt.core.owner_launch_profile.audit_owner_enrolled_workspace",
            return_value={"manifest_sha256": "c"*64, "workspace_sha256": "a"*64,
                          "acceptance_enabled": False}))
        self.dispatch = self.enterContext(patch("arsnt.core.owner_launch_profile.dispatch_fixed_owner_fluid_job",
                                                return_value={"acceptance_enabled": False}))

    def publish_profile(self):
        raw = _canonical(self.policy)
        (self.directory / "profile.json").write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    @contextmanager
    def open_directory(self, parts, *, core_identity):
        self.assertEqual(core_identity, (0, 0))
        path = Path("/" + "/".join(parts))
        self.assertIn(path, (self.directory, self.retention))
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            yield fd
        finally:
            os.close(fd)

    @staticmethod
    def measure(fd, name, limit, *, collect):
        child = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
        try:
            raw = os.read(child, limit+1)
        finally:
            os.close(child)
        if len(raw) > limit:
            raise ValueError("too large")
        return {"sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": len(raw)}, raw

    def run_job(self, pin=None, job=None):
        return run_profile_fluid_job(profile_directory=str(self.directory),
                    expected_profile_sha256=self.pin if pin is None else pin,
                    trusted_job=self.job if job is None else job, held_worker=self.worker)

    def reconcile(self):
        return reconcile_profile_fluid_job(profile_directory=str(self.directory),
                    expected_profile_sha256=self.pin, generation_id="b"*32)

    def revoke(self):
        revoke_launch_profile(profile_directory=str(self.directory), expected_profile_sha256=self.pin)

    def test_profile_issues_exact_record_and_fixed_limits(self):
        self.assertEqual(self.run_job(), {"acceptance_enabled": False})
        kwargs = self.dispatch.call_args.kwargs
        path = Path(kwargs["authorization_path"])
        raw = path.read_bytes()
        self.assertEqual(kwargs["expected_authorization_sha256"], hashlib.sha256(raw).hexdigest())
        auth = json.loads(raw)
        self.assertEqual(auth["job_sha256"], hashlib.sha256(self.job).hexdigest())
        self.assertEqual(auth["operation"], "run")
        self.assertEqual(auth["retention_path"], str(self.retention))
        self.assertEqual(kwargs["settings"], self.settings)
        self.assertEqual(kwargs["limits"], self.limits)
        self.assertEqual((kwargs["timeout_seconds"], kwargs["core_timeout_seconds"]), (10, 15))
        self.assertEqual(path.stat().st_mode & 0o777, 0o400)
        inode = path.stat().st_ino
        self.run_job()
        self.assertEqual(path.stat().st_ino, inode)
        self.assertEqual(path.read_bytes(), raw)

    def test_reconcile_only_from_ready_record(self):
        with self.assertRaises(ValueError):
            self.reconcile()
        self.dispatch.assert_not_called()
        fd = os.open(self.retention, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with SupervisorRetention(fd, workspace_sha256="a"*64) as journal:
                journal.reserve(self.job)
                journal.retain_completed(self.job, b"artifact")
        finally:
            os.close(fd)
        self.reconcile()
        kwargs = self.dispatch.call_args.kwargs
        self.assertFalse({"trusted_job", "held_worker", "limits", "timeout_seconds"} & kwargs.keys())
        auth = json.loads(Path(kwargs["authorization_path"]).read_bytes())
        self.assertEqual(auth["operation"], "reconcile")
        self.assertEqual(auth["job_sha256"], hashlib.sha256(self.job).hexdigest())

    def test_revocation_and_busy_profile(self):
        fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(OwnerLaunchProfileError, "busy"):
                self.run_job()
            with self.assertRaisesRegex(OwnerLaunchProfileError, "busy"):
                self.revoke()
        finally:
            os.close(fd)
        self.revoke()
        self.revoke()
        self.assertTrue((self.directory / "revoked").exists())
        with self.assertRaisesRegex(OwnerLaunchProfileError, "revoked"):
            self.run_job()
        with self.assertRaisesRegex(OwnerLaunchProfileError, "revoked"):
            self.reconcile()
        self.dispatch.assert_not_called()

    def test_pin_scope_and_operation_refusal(self):
        with self.assertRaises(OwnerLaunchProfileError):
            self.run_job(pin="0"*64)
        other = encode_launcher_job(LauncherJobContext("f"*64, "b"*32, "other", "d"*64, 1))
        with self.assertRaises(OwnerLaunchProfileError):
            self.run_job(job=other)
        self.audit.return_value["workspace_sha256"] = "0"*64
        with self.assertRaises(OwnerLaunchProfileError):
            self.run_job()
        self.policy["operations"] = ["reconcile"]
        self.pin = self.publish_profile()
        with self.assertRaisesRegex(OwnerLaunchProfileError, "not enabled"):
            self.run_job()
        self.dispatch.assert_not_called()

    def test_canonical_bounds_and_nonowner(self):
        raw = _canonical(self.policy)
        self.assertEqual(parse_launch_profile(raw), self.policy)
        for value in (raw+b" ", b"x"*16385,
                      _canonical({**self.policy, "operations": ["accept"]}),
                      _canonical({**self.policy, "core_timeout_seconds": True}),
                      _canonical({**self.policy, "worker_timeout_seconds": 121}),
                      _canonical({**self.policy, "retention_path": "/a/../b"}),
                      _canonical({**self.policy, "limits": {**self.policy["limits"], "max_tasks": 0}})):
            with self.subTest(value=value[:35]), self.assertRaises(ValueError):
                parse_launch_profile(value)
        self.identity.side_effect = DeploymentLayoutError("wrong owner identity")
        with self.assertRaises(DeploymentLayoutError):
            self.run_job()
        self.dispatch.assert_not_called()

    def test_conflicting_record_not_replaced(self):
        self.run_job()
        path = Path(self.dispatch.call_args.kwargs["authorization_path"])
        self.dispatch.reset_mock()
        path.chmod(0o600)
        path.write_bytes(b"conflicting")
        path.chmod(0o400)
        with self.assertRaisesRegex(OwnerLaunchProfileError, "existing authorization differs"):
            self.run_job()
        self.assertEqual(path.read_bytes(), b"conflicting")
        self.dispatch.assert_not_called()
