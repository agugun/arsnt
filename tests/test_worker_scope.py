"""Gate mechanics with synthetic children and simulated trusted scope adapter.

These tests never provision, signal, or claim actual host process scopes.
"""
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from arsnt.core.worker_io import WorkerIOError
from arsnt.core.worker_scope import (
    WorkerScopeError, WorkerScopeUnconfirmed, collect_scoped_worker_output,
)


class FakeScope:
    def __init__(self, pid, states=(False,), *, claim=True, terminate_error=False):
        self.pid = pid
        self.states = list(states)
        self.claim = claim
        self.terminate_error = terminate_error
        self.claimed = False
        self.terminations = 0
        self.calls = []

    def claim_bound_worker(self, pid, *, deadline):
        self.calls.append(("claim", deadline))
        if isinstance(self.claim, Exception):
            raise self.claim
        if self.claim is not True or pid != self.pid or self.claimed:
            return False
        self.claimed = True
        return True

    def populated(self, *, deadline):
        self.calls.append(("populated", deadline))
        value = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        if isinstance(value, Exception):
            raise value
        return value

    def terminate_all(self, *, deadline):
        self.calls.append(("terminate", deadline))
        self.terminations += 1
        if self.terminate_error:
            raise OSError("scope termination unavailable")


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux worker pipes")
class WorkerScopeTests(unittest.TestCase):
    echo = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"

    def child(self, source=None):
        proc = subprocess.Popen([sys.executable, "-I", "-S", "-B", "-c", source or self.echo],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, close_fds=True)
        self.addCleanup(self.cleanup, proc)
        return proc

    def cleanup(self, proc):
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=3)
        for pipe in (proc.stdin, proc.stdout):
            pipe.close()

    def assert_reaped(self, proc):
        self.assertIsNotNone(proc.poll())
        self.assertTrue(proc.stdin.closed and proc.stdout.closed)

    def test_success_requires_claim_and_empty_scope(self):
        proc = self.child()
        scope = FakeScope(proc.pid)
        self.assertEqual(collect_scoped_worker_output(proc, b"data", scope=scope), b"data")
        self.assertEqual([name for name, _ in scope.calls], ["claim", "populated"])
        self.assertEqual(scope.terminations, 0)
        self.assert_reaped(proc)

    def test_successful_direct_child_with_descendants_refuses_output(self):
        proc = self.child()
        scope = FakeScope(proc.pid, (True, True, False))
        with self.assertRaisesRegex(WorkerScopeError, "descendants remain"):
            collect_scoped_worker_output(proc, b"data", scope=scope)
        self.assertEqual(scope.terminations, 1)
        self.assert_reaped(proc)

    def test_wrong_or_unconfirmed_binding_never_signals_scope(self):
        for claim in (False, OSError("no scope"), 1):
            with self.subTest(claim=claim):
                proc = self.child("import time; time.sleep(10)")
                scope = FakeScope(proc.pid, claim=claim)
                with self.assertRaisesRegex(WorkerScopeUnconfirmed, "binding unconfirmed"):
                    collect_scoped_worker_output(proc, b"data", scope=scope)
                self.assertEqual(scope.terminations, 0)
                self.assertEqual([name for name, _ in scope.calls], ["claim"])
                self.assert_reaped(proc)

    def test_claim_is_one_shot(self):
        proc = self.child()
        scope = FakeScope(proc.pid)
        collect_scoped_worker_output(proc, b"data", scope=scope)
        another = self.child()
        scope.pid = another.pid  # even changing PID cannot reuse claimed scope
        with self.assertRaises(WorkerScopeUnconfirmed):
            collect_scoped_worker_output(another, b"data", scope=scope)
        self.assertEqual(scope.terminations, 0)
        self.assert_reaped(another)

    def test_failed_worker_terminates_populated_scope(self):
        proc = self.child("import sys; sys.stdin.buffer.read(); print('valid'); sys.exit(3)")
        scope = FakeScope(proc.pid, (True, False))
        with self.assertRaisesRegex(WorkerIOError, "worker failed"):
            collect_scoped_worker_output(proc, b"data", scope=scope)
        self.assertEqual(scope.terminations, 1)
        self.assert_reaped(proc)

    def test_worker_timeout_terminates_populated_scope(self):
        proc = self.child("import time; time.sleep(10)")
        scope = FakeScope(proc.pid, (True, False))
        with self.assertRaisesRegex(WorkerIOError, "deadline"):
            collect_scoped_worker_output(proc, b"data", scope=scope, timeout_seconds=0.2)
        self.assertEqual(scope.terminations, 1)
        self.assert_reaped(proc)

    def test_unknown_population_never_releases_output(self):
        proc = self.child()
        scope = FakeScope(proc.pid, (None, OSError("read unavailable"), False))
        with self.assertRaisesRegex(WorkerScopeError, "population unconfirmed"):
            collect_scoped_worker_output(proc, b"data", scope=scope)
        self.assertEqual(scope.terminations, 1)
        self.assert_reaped(proc)

    def test_population_read_error_never_releases_output(self):
        proc = self.child()
        scope = FakeScope(proc.pid, (OSError("probe unavailable"), False))
        with self.assertRaisesRegex(WorkerScopeError, "population unconfirmed"):
            collect_scoped_worker_output(proc, b"data", scope=scope)
        self.assertEqual(scope.terminations, 0)
        self.assert_reaped(proc)

    def test_termination_failure_requires_recovery(self):
        proc = self.child()
        scope = FakeScope(proc.pid, (True,), terminate_error=True)
        with self.assertRaisesRegex(WorkerScopeUnconfirmed, "cleanup unconfirmed"):
            collect_scoped_worker_output(proc, b"data", scope=scope)
        self.assertEqual(scope.terminations, 1)
        self.assert_reaped(proc)

    def test_scope_cleanup_deadline_requires_recovery(self):
        proc = self.child()
        scope = FakeScope(proc.pid, (True,))
        start = time.monotonic()
        with patch("arsnt.core.worker_scope._SCOPE_SECONDS", 0.15):
            with self.assertRaisesRegex(WorkerScopeUnconfirmed, "cleanup unconfirmed"):
                collect_scoped_worker_output(proc, b"data", scope=scope)
        self.assertLess(time.monotonic() - start, 2)
        self.assertEqual(scope.terminations, 1)
        self.assert_reaped(proc)
