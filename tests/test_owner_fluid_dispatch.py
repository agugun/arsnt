"""Owner authorization contract and refusal tests, no privilege changes."""
from contextlib import contextmanager
import hashlib
import json
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from arsnt.core.deployment_layout import DeploymentLayoutError
from arsnt.core.enrolled_core import EnrolledCoreSettings
from arsnt.core.launcher_job import LauncherJobContext, encode_launcher_job
from arsnt.core.owner_fluid_dispatch import (
    OwnerDispatchError, dispatch_owner_authorized_fluid_job, parse_owner_authorization,
)
from arsnt.core.supervisor_retention import SupervisorRetention


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class OwnerFluidDispatchTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.retention = tmp.name
        self.job = encode_launcher_job(LauncherJobContext("a"*64, "b"*32, "fluid", "c"*64, 10))
        self.auth = {"schema": "arsnt.owner-fluid-dispatch.v1", "operation": "run",
                     "manifest_sha256": "d"*64, "workspace_sha256": "a"*64,
                     "retention_path": self.retention, "generation_id": "b"*32,
                     "job_sha256": sha(self.job)}
        self.settings = EnrolledCoreSettings("d"*64, "/bundle", "/python", "/private", 1001, 1001, 1002)
        self.core = Mock()
        self.core.submit.return_value = {"result": "recorded_draft", "version_id": 1,
                                         "replayed": True, "acceptance_enabled": False}
        self.worker = Mock()
        self.enterContext(patch("arsnt.core.owner_fluid_dispatch._require_owner_supervisor"))
        self.measure = self.enterContext(patch("arsnt.core.owner_fluid_dispatch._measure", side_effect=self.measure_record))
        self.audit = self.enterContext(patch("arsnt.core.owner_fluid_dispatch.audit_owner_enrolled_workspace",
                  return_value={"manifest_sha256": "d"*64, "workspace_sha256": "a"*64, "acceptance_enabled": False}))
        self.enterContext(patch("arsnt.core.owner_fluid_dispatch._root_directory", self.open_directory))
        self.run = self.enterContext(patch("arsnt.core.owner_fluid_dispatch.run_retained_enrolled_fluid_job",
                                           side_effect=self.simulated_run))

    def measure_record(self, *args, **kwargs):
        raw = canonical(self.auth)
        return {"sha256": sha(raw), "size_bytes": len(raw)}, raw

    @contextmanager
    def open_directory(self, parts, *, core_identity=None):
        if core_identity is not None:
            self.assertEqual(core_identity, (0, 0))
            self.assertEqual("/" + "/".join(parts), self.retention)
        fd = os.open(self.retention, os.O_RDONLY | os.O_DIRECTORY)
        try:
            yield fd
        finally:
            os.close(fd)

    def simulated_run(self, job, *, journal, **kwargs):
        self.assertEqual(job, self.job)
        self.assertIs(kwargs["core"], self.core)
        self.assertIs(kwargs["held_worker"], self.worker)
        journal.reserve(job)
        journal.retain_completed(job, b"completed")
        return {"result": "recorded_draft", "version_id": 1, "replayed": False,
                "acceptance_enabled": False}

    def dispatch(self, *, pin=None, run=True, **kwargs):
        inputs = {"trusted_job": self.job, "held_worker": self.worker,
                  "limits": object(), "timeout_seconds": 10} if run else {}
        inputs.update(kwargs)
        return dispatch_owner_authorized_fluid_job(
            settings=self.settings, authorization_path="/owner/authorization.json",
            expected_authorization_sha256=sha(canonical(self.auth)) if pin is None else pin,
            core=self.core, **inputs)

    def assert_no_dispatch(self):
        self.run.assert_not_called()
        self.core.assert_not_called()
        self.core.prepare.assert_not_called()
        self.core.submit.assert_not_called()
        self.worker.assert_not_called()
        self.assertEqual(os.listdir(self.retention), [])

    def test_canonical_exact_fields_and_types(self):
        self.assertEqual(parse_owner_authorization(canonical(self.auth)), self.auth)
        raw = canonical(self.auth)
        for bad in (raw + b" ", b'{"operation":"run",' + raw[1:], b"x"*4097,
                    canonical({**self.auth, "operation": "accept"}),
                    canonical({**self.auth, "extra": True}),
                    canonical({**self.auth, "generation_id": "x"*32}),
                    canonical({**self.auth, "retention_path": "/a/../b"})):
            with self.subTest(bad=bad[:50]), self.assertRaises(ValueError):
                parse_owner_authorization(bad)

    def test_run_then_exact_reconcile_no_new_compute(self):
        result = self.dispatch()
        self.assertFalse(result["acceptance_enabled"])
        self.assertFalse(result["replayed"])
        self.auth["operation"] = "reconcile"
        receipt = self.dispatch(run=False)
        self.assertTrue(receipt["replayed"])
        self.run.assert_called_once()
        self.core.submit.assert_called_once_with(self.job, b"completed")
        self.core.prepare.assert_not_called()
        self.worker.assert_not_called()

    def test_wrong_pin_operation_job_manifest_and_workspace_refuse(self):
        with self.assertRaises(OwnerDispatchError):
            self.dispatch(pin="0"*64)
        with self.assertRaises(OwnerDispatchError):
            self.dispatch(pin="")
        with self.assertRaises(OwnerDispatchError):
            self.dispatch(trusted_job=encode_launcher_job(LauncherJobContext("a"*64, "b"*32, "other", "c"*64, 10)))
        original = self.auth.copy()
        for changes in ({"manifest_sha256": "0"*64}, {"generation_id": "0"*32},
                        {"job_sha256": "0"*64}, {"workspace_sha256": "0"*64},
                        {"operation": "reconcile"}, {"retention_path": "/private/store"}):
            self.auth = {**original, **changes}
            with self.subTest(changes=changes), self.assertRaises(OwnerDispatchError):
                self.dispatch()
        self.auth = original
        self.audit.return_value["workspace_sha256"] = "0"*64
        with self.assertRaises(OwnerDispatchError):
            self.dispatch()
        self.assert_no_dispatch()

    def test_reconcile_unready_or_wrong_exact_hash_never_submits(self):
        self.auth["operation"] = "reconcile"
        with self.assertRaises(ValueError):
            self.dispatch(run=False)
        fd = os.open(self.retention, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with SupervisorRetention(fd, workspace_sha256="a"*64) as journal:
                journal.reserve(self.job)
                journal.retain_completed(self.job, b"completed")
        finally:
            os.close(fd)
        self.auth["job_sha256"] = "0"*64
        with self.assertRaises(OwnerDispatchError):
            self.dispatch(run=False)
        self.run.assert_not_called()
        self.core.submit.assert_not_called()

    def test_actual_nonowner_gate_before_any_record_measurement(self):
        # Restore the actual gate while simulating a distinct unprivileged
        # process identity; the native lab verifies actual UID and DAC.
        from arsnt.core.deployment_layout import _require_owner_supervisor
        with patch("arsnt.core.owner_fluid_dispatch._require_owner_supervisor", _require_owner_supervisor), \
             patch("arsnt.core.deployment_layout.os.getresuid", return_value=(1002,)*3):
            with self.assertRaises(DeploymentLayoutError):
                self.dispatch()
        self.measure.assert_not_called()
        self.audit.assert_not_called()
        self.assert_no_dispatch()


if __name__ == "__main__":
    unittest.main()
