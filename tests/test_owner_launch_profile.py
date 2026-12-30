"""Default contract tests with actual private records/locks, mocked root audit."""
from contextlib import contextmanager
from dataclasses import asdict, replace
import fcntl
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from arsnt.core.artifact_admission import ArtifactReceipt
from arsnt.core.cgroup_resources import WorkerResourceLimits
from arsnt.core.deployment_layout import DeploymentLayoutError
from arsnt.core.enrolled_core import EnrolledCoreSettings
from arsnt.core.launcher_job import LauncherJobContext, encode_launcher_job
from arsnt.core.owner_launch_profile import (
    AdmittedProfileJob, OwnerLaunchProfileError, _canonical, admit_profile_fluid_job,
    parse_launch_profile, run_profile_fluid_job,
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
        self.settings = EnrolledCoreSettings("c"*64, "/bundle", "/runtime/bin/python3", "/private", 1001, 1001, 1002)
        self.input_bytes = b"x"
        self.receipt = ArtifactReceipt(hashlib.sha256(self.input_bytes).hexdigest(), 1)
        self.job = encode_launcher_job(LauncherJobContext("a"*64, "b"*32, "fixture", self.receipt.sha256, 1))
        self.limits = WorkerResourceLimits(64*1024*1024, 0, 8, 25000, 100000)
        self.policy = {"schema": "arsnt.owner-launch-profile.v2", "profile_id": "e"*64,
                       "settings": asdict(self.settings), "workspace_sha256": "a"*64,
                       "runtime_path": "/runtime", "runtime_manifest_sha256": "d"*64,
                       "retention_path": str(self.retention), "operations": ["reconcile", "run"],
                       "limits": asdict(self.limits), "worker_timeout_seconds": 10,
                       "core_timeout_seconds": 15}
        self.pin = self.publish_profile()
        self.worker = Mock()
        self.identity = self.enterContext(patch("arsnt.core.owner_launch_profile._require_owner_supervisor"))
        self.enterContext(patch("arsnt.core.owner_launch_profile._root_directory", self.open_directory))
        self.enterContext(patch("arsnt.core.owner_launch_profile._measure", self.measure))
        self.runtime = self.enterContext(patch("arsnt.core.owner_launch_profile.audit_owner_managed_runtime",
            return_value={"manifest_sha256": "d"*64, "interpreter_path": self.settings.interpreter_path,
                          "acceptance_enabled": False}))
        self.audit = self.enterContext(patch("arsnt.core.owner_launch_profile.audit_owner_enrolled_workspace",
            return_value={"manifest_sha256": "c"*64, "workspace_sha256": "a"*64,
                          "acceptance_enabled": False}))
        self.dispatch = self.enterContext(patch("arsnt.core.owner_launch_profile.dispatch_fixed_owner_fluid_job",
                                                return_value={"acceptance_enabled": False}))
        with patch("arsnt.core.owner_launch_profile.secrets.token_hex", return_value="b"*32):
            self.admission = self.admit()
        self.audit.reset_mock()
        self.runtime.reset_mock()

    def admit(self, **overrides):
        args = {"profile_directory": str(self.directory), "expected_profile_sha256": self.pin,
                "model_name": "fixture", "input_receipt": self.receipt, "input_bytes": self.input_bytes}
        return admit_profile_fluid_job(**{**args, **overrides})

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

    def run_job(self, pin=None, admission=None):
        return run_profile_fluid_job(profile_directory=str(self.directory),
                    expected_profile_sha256=self.pin if pin is None else pin,
                    admitted_job=self.admission if admission is None else admission, held_worker=self.worker)

    def reconcile(self):
        return reconcile_profile_fluid_job(profile_directory=str(self.directory),
                    expected_profile_sha256=self.pin, generation_id="b"*32)

    def revoke(self):
        revoke_launch_profile(profile_directory=str(self.directory), expected_profile_sha256=self.pin)

    def test_profile_issues_exact_record_and_fixed_limits(self):
        self.assertEqual(self.run_job(), {"acceptance_enabled": False})
        self.runtime.assert_called_once_with(runtime_path="/runtime", expected_manifest_sha256="d"*64,
                                            interpreter_path="/runtime/bin/python3")
        kwargs = self.dispatch.call_args.kwargs
        path = Path(kwargs["authorization_path"])
        raw = path.read_bytes()
        self.assertEqual(kwargs["expected_authorization_sha256"], hashlib.sha256(raw).hexdigest())
        auth = json.loads(raw)
        self.assertEqual(auth["job_sha256"], hashlib.sha256(self.job).hexdigest())
        self.assertEqual(kwargs["trusted_job"], self.job)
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
            with self.assertRaisesRegex(OwnerLaunchProfileError, "busy"):
                self.admit()
        finally:
            os.close(fd)
        self.revoke()
        self.revoke()
        self.assertTrue((self.directory / "revoked").exists())
        with self.assertRaisesRegex(OwnerLaunchProfileError, "revoked"):
            self.run_job()
        with self.assertRaisesRegex(OwnerLaunchProfileError, "revoked"):
            self.reconcile()
        with self.assertRaisesRegex(OwnerLaunchProfileError, "revoked"):
            self.admit()
        self.dispatch.assert_not_called()

    def test_pin_scope_and_operation_refusal(self):
        with self.assertRaises(OwnerLaunchProfileError):
            self.run_job(pin="0"*64)
        with self.assertRaises(OwnerLaunchProfileError):
            self.run_job(admission=replace(self.admission, record_sha256="f"*64))
        self.audit.return_value["workspace_sha256"] = "0"*64
        with self.assertRaises(OwnerLaunchProfileError):
            self.run_job()
        self.policy["operations"] = ["reconcile"]
        self.pin = self.publish_profile()
        with self.assertRaisesRegex(OwnerLaunchProfileError, "not enabled"):
            self.run_job()
        with self.assertRaisesRegex(OwnerLaunchProfileError, "not enabled"):
            self.admit()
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
        with self.assertRaisesRegex(OwnerLaunchProfileError, "existing launch record differs"):
            self.run_job()
        self.assertEqual(path.read_bytes(), b"conflicting")
        self.dispatch.assert_not_called()

    def test_admission_publishes_exact_profile_bound_job_before_dispatch(self):
        self.dispatch.assert_not_called()
        path = self.directory / ("admission-" + self.admission.generation_id)
        raw = path.read_bytes()
        self.assertEqual(self.admission.record_sha256, hashlib.sha256(raw).hexdigest())
        self.assertEqual(path.stat().st_mode & 0o777, 0o400)
        record = json.loads(raw)
        self.assertEqual(record["profile_sha256"], self.pin)
        self.assertEqual(_canonical(record["job"]), self.job)
        second = self.admit()
        self.assertNotEqual(second.generation_id, self.admission.generation_id)
        self.assertNotEqual(second.record_sha256, self.admission.record_sha256)
        self.dispatch.assert_not_called()

    def test_admission_refuses_input_mismatch_and_collision(self):
        before = set(self.directory.iterdir())
        for args in ({"input_bytes": b"y"}, {"input_bytes": b""},
                     {"input_receipt": ArtifactReceipt(self.receipt.sha256, True)},
                     {"input_receipt": ArtifactReceipt(self.receipt.sha256, 2)},
                     {"input_bytes": bytearray(self.input_bytes)},
                     {"model_name": "\n"}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.admit(**args)
        with patch("arsnt.core.owner_launch_profile.secrets.token_hex", return_value=self.admission.generation_id):
            with self.assertRaisesRegex(OwnerLaunchProfileError, "already admitted"):
                self.admit()
        self.assertEqual(set(self.directory.iterdir()), before)
        self.dispatch.assert_not_called()

    def test_missing_wrong_record_and_cross_profile_refuse(self):
        with self.assertRaisesRegex(OwnerLaunchProfileError, "unavailable"):
            self.run_job(admission=AdmittedProfileJob("f"*32, self.admission.record_sha256))
        with self.assertRaisesRegex(OwnerLaunchProfileError, "invalid independent"):
            self.run_job(admission=self.job)
        self.policy["profile_id"] = "f"*64
        self.pin = self.publish_profile()
        with self.assertRaisesRegex(OwnerLaunchProfileError, "selected profile"):
            self.run_job()
        self.dispatch.assert_not_called()

    def test_admission_record_substitution_refuses_before_dispatch(self):
        path = self.directory / ("admission-" + self.admission.generation_id)
        record = json.loads(path.read_bytes())
        record["job"]["model_name"] = "changed"
        path.chmod(0o600)
        with self.assertRaisesRegex(OwnerLaunchProfileError, "read-only"):
            self.run_job()
        path.write_bytes(_canonical(record))
        path.chmod(0o400)
        with self.assertRaisesRegex(OwnerLaunchProfileError, "independent record pin"):
            self.run_job()
        self.dispatch.assert_not_called()

    def test_admission_nonowner_or_wrong_enrollment_refused(self):
        before = set(self.directory.iterdir())
        self.audit.return_value["acceptance_enabled"] = True
        with self.assertRaisesRegex(OwnerLaunchProfileError, "measured enrollment"):
            self.admit()
        self.identity.side_effect = DeploymentLayoutError("wrong owner identity")
        with self.assertRaises(DeploymentLayoutError):
            self.admit()
        self.assertEqual(set(self.directory.iterdir()), before)
        self.dispatch.assert_not_called()

    def test_admission_sync_uncertainty_leaves_record_and_refuses_reuse(self):
        generation = "c"*32
        real_sync = os.fsync
        def fail_directory_sync(fd):
            if os.fstat(fd).st_mode & 0o170000 == 0o040000:
                raise OSError("unconfirmed directory sync")
            real_sync(fd)
        with patch("arsnt.core.owner_launch_profile.secrets.token_hex", return_value=generation):
            with patch("arsnt.core.owner_launch_profile.os.fsync", side_effect=fail_directory_sync):
                with self.assertRaisesRegex(OwnerLaunchProfileError, "publication unconfirmed"):
                    self.admit()
            path = self.directory / ("admission-" + generation)
            raw = path.read_bytes()
            with self.assertRaisesRegex(OwnerLaunchProfileError, "already admitted"):
                self.admit()
            self.assertEqual(path.read_bytes(), raw)
        self.dispatch.assert_not_called()

    def test_admission_enforces_embedded_generation_even_with_matching_record_pin(self):
        path = self.directory / ("admission-" + self.admission.generation_id)
        record = json.loads(path.read_bytes())
        for field, wrong in (("generation_id", "f"*32), ("workspace_sha256", "f"*64)):
            changed = _canonical({**record, "job": {**record["job"], field: wrong}})
            path.chmod(0o600)
            path.write_bytes(changed)
            path.chmod(0o400)
            with self.assertRaisesRegex(OwnerLaunchProfileError, "selected generation/workspace"):
                self.run_job(admission=replace(self.admission, record_sha256=hashlib.sha256(changed).hexdigest()))
        self.dispatch.assert_not_called()

    def test_runtime_refusal_blocks_admission_run_recovery_but_not_revocation(self):
        before = set(self.directory.iterdir())
        self.runtime.side_effect = ValueError("runtime refused")
        for op in (self.admit, self.run_job, self.reconcile):
            with self.assertRaisesRegex(ValueError, "runtime refused"):
                op()
        self.dispatch.assert_not_called()
        self.assertEqual(set(self.directory.iterdir()), before)
        self.revoke()
        self.assertTrue((self.directory / "revoked").exists())

    def test_legacy_profile_and_runtime_path_or_pin_refused(self):
        for update in ({"schema": "arsnt.owner-launch-profile.v1"},
                       {"runtime_manifest_sha256": "not-a-pin"},
                       {"runtime_path": "/somewhere"},
                       {"settings": {**self.policy["settings"], "interpreter_path": "/runtime/other"}}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                parse_launch_profile(_canonical({**self.policy, **update}))
        self.policy["runtime_path"] = "/bundle"
        self.policy["settings"]["interpreter_path"] = "/bundle/bin/python3"
        self.pin = self.publish_profile()
        with self.assertRaisesRegex(OwnerLaunchProfileError, "runtime overlaps"):
            self.admit()
        self.dispatch.assert_not_called()
