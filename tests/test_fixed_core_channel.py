"""Fixed channel contract tests; no UID transitions in default test suite."""
import hashlib
import io
import json
import subprocess
import unittest
from unittest.mock import patch

from arsnt.core.artifact_admission import MAX_ARTIFACT_BYTES
from arsnt.core.deployment_layout import DeploymentLayoutError
from arsnt.core.enrolled_core import EnrolledCoreSettings
from arsnt.core.fixed_core_channel import FixedCoreChannelError, FixedEnrolledCoreChannel, _canonical
from arsnt.core.fixed_core_entry import _run
from arsnt.core.launcher_job import LauncherJobContext, encode_launcher_job


class FixedCoreChannelTests(unittest.TestCase):
    def setUp(self):
        self.input = b"verified input"
        self.job = encode_launcher_job(LauncherJobContext(
            "a"*64, "b"*32, "fixture", hashlib.sha256(self.input).hexdigest(), len(self.input)))
        self.pin = hashlib.sha256(self.job).hexdigest()
        self.settings = EnrolledCoreSettings("c"*64, "/bundle", "/interpreter", "/private", 1001, 1001, 1002)
        self.root = self.enterContext(patch("arsnt.core.fixed_core_channel._require_owner_supervisor"))
        self.audit = self.enterContext(patch("arsnt.core.fixed_core_channel.audit_owner_enrolled_workspace",
            return_value={"manifest_sha256": "c"*64, "workspace_sha256": "a"*64, "acceptance_enabled": False}))
        self.spawn = self.enterContext(patch("arsnt.core.fixed_core_channel.subprocess.Popen"))
        self.collect = self.enterContext(patch("arsnt.core.fixed_core_channel.collect_worker_output"))
        self.channel = FixedEnrolledCoreChannel(self.settings, self.pin, 15)
        self.receipt = {"result": "recorded_draft", "version_id": 1,
                        "replayed": False, "acceptance_enabled": False}

    def test_exact_fixed_spawn_and_prepare(self):
        self.collect.return_value = self.input
        self.assertEqual(self.channel.prepare(self.job), self.input)
        args, kwargs = self.spawn.call_args
        self.assertEqual(args[0][:5], ["/interpreter", "-I", "-S", "-B", "/bundle/arsnt/core/fixed_core_entry.py"])
        self.assertEqual(args[0][6:], ["prepare", self.job.decode("ascii")])
        self.assertEqual(json.loads(args[0][5])["expected_manifest_sha256"], "c"*64)
        self.assertEqual(kwargs, {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE,
                                 "stderr": subprocess.DEVNULL, "cwd": "/", "close_fds": True,
                                 "env": {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
                                 "user": 1001, "group": 1001, "extra_groups": [], "umask": 0o077})
        self.collect.assert_called_once_with(self.spawn.return_value, b"P", timeout_seconds=15)
        self.audit.assert_called_once()

    def test_submit_payload_and_locked_response(self):
        self.collect.return_value = _canonical(self.receipt)
        self.assertEqual(self.channel.submit(self.job, b"artifact"), self.receipt)
        self.assertEqual(self.spawn.call_args.args[0][6], "submit")
        self.collect.assert_called_once_with(self.spawn.return_value, b"artifact", timeout_seconds=15)
        for bad in (b"{}", b"x"*1025, _canonical({**self.receipt, "acceptance_enabled": True}),
                    _canonical({**self.receipt, "version_id": True}), _canonical(self.receipt)+b" "):
            self.collect.return_value = bad
            with self.subTest(bad=bad[:30]), self.assertRaises(FixedCoreChannelError):
                self.channel.submit(self.job, b"artifact")

    def test_refusal_before_spawn(self):
        other = encode_launcher_job(LauncherJobContext("a"*64, "b"*32, "other", "d"*64, 1))
        for call in (lambda: self.channel.prepare(other),
                     lambda: self.channel.submit(self.job, b""),
                     lambda: self.channel.submit(self.job, b"x"*(MAX_ARTIFACT_BYTES+1)),
                     lambda: self.channel._call("accept", self.job, b"x")):
            with self.assertRaises(FixedCoreChannelError):
                call()
        self.audit.return_value["workspace_sha256"] = "d"*64
        with self.assertRaises(FixedCoreChannelError):
            self.channel.prepare(self.job)
        self.root.side_effect = DeploymentLayoutError("wrong owner identity")
        with self.assertRaises(DeploymentLayoutError):
            self.channel.prepare(self.job)
        self.spawn.assert_not_called()

    def test_prepare_substitution_and_deadline_refused(self):
        self.collect.return_value = b"x"*len(self.input)
        with self.assertRaises(FixedCoreChannelError):
            self.channel.prepare(self.job)
        for deadline in (0, 121, float("nan"), True):
            with self.assertRaises(FixedCoreChannelError):
                FixedEnrolledCoreChannel(self.settings, self.pin, deadline)

    def test_fixed_entry_only_two_operations(self):
        from dataclasses import asdict
        args = [_canonical(asdict(self.settings)).decode(), "prepare", self.job.decode()]
        with patch("arsnt.core.enrolled_core.prepare_enrolled_job", return_value=self.input) as prepare, \
             patch("arsnt.core.enrolled_core.submit_enrolled_job", return_value=self.receipt) as submit:
            sink = io.BytesIO()
            _run(args, io.BytesIO(b"P"), sink)
            self.assertEqual(sink.getvalue(), self.input)
            prepare.assert_called_once_with(self.settings, self.job)
            for payload in (b"", b"PX"):
                with self.assertRaises(ValueError):
                    _run(args, io.BytesIO(payload), io.BytesIO())
            with self.assertRaises(ValueError):
                _run([args[0], "accept", args[2]], io.BytesIO(b"P"), io.BytesIO())
            submit.assert_not_called()
            sink = io.BytesIO()
            payload = io.BytesIO(b"artifact")
            _run([args[0], "submit", args[2]], payload, sink)
            submit.assert_called_once_with(self.settings, self.job, payload)
            self.assertEqual(sink.getvalue(), _canonical(self.receipt))
