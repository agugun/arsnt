"""Simulated control writes with actual ordinary held-child pipes. No cgroups."""
import os
import select
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from arsnt.core.cgroup_scope import CgroupScopeError, CgroupV2WorkerScope
from tests.test_cgroup_scope import FakeControls


class PlacementControls(FakeControls):
    def __init__(self, outcome="normal"):
        super().__init__()
        self.outcome = outcome
        self.placements = []

    def place(self, pid, deadline):
        self.check(deadline)
        self.placements.append(pid)
        if self.outcome == "failed":
            raise OSError("simulated control failure")
        self.members = (str(pid) + "\n").encode()
        self.population = True
        if self.outcome == "ambiguous":
            self.members += b"44\n"


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux worker handoff")
class HeldWorkerStartTests(unittest.TestCase):
    def deadline(self):
        return time.monotonic() + 2

    def child(self):
        r, w = os.pipe()
        self.addCleanup(os.close, w)
        try:
            proc = subprocess.Popen(
                [sys.executable, "-I", "-S", "-B", "-c",
                 "import os,sys; sys.exit(3) if os.read(int(sys.argv[1]),1)!=b'1' "
                 "else sys.stdout.write('released')", str(r)],
                pass_fds=(r,), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, close_fds=True)
        finally:
            os.close(r)

        def cleanup():
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=3)
            proc.stdout.close()
        self.addCleanup(cleanup)
        return proc, w

    def scope(self, control):
        with patch("arsnt.core.cgroup_scope._ControlFiles", return_value=control):
            scope = CgroupV2WorkerScope(72, expected_identity=(3, 42), deadline=self.deadline())
        self.addCleanup(scope.close)
        return scope

    def assert_held(self, proc):
        self.assertEqual(select.select([proc.stdout], [], [], 0.05)[0], [])
        self.assertIsNone(proc.poll())

    def test_placement_verified_before_release_and_claim(self):
        proc, barrier = self.child()
        control = PlacementControls()
        scope = self.scope(control)
        original = control.place

        def checked_place(pid, deadline):
            self.assert_held(proc)
            original(pid, deadline)

        with patch.object(control, "place", side_effect=checked_place):
            scope.place_held_worker_and_release(proc, barrier, deadline=self.deadline())
        self.assertEqual(proc.communicate(timeout=3)[0], b"released")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(control.placements, [proc.pid])
        with self.assertRaises(CgroupScopeError):
            scope.place_held_worker_and_release(proc, barrier, deadline=self.deadline())
        self.assertTrue(scope.claim_bound_worker(proc.pid, deadline=self.deadline()))

    def test_nonempty_scope_refuses_before_write_and_poisoned(self):
        proc, barrier = self.child()
        control = PlacementControls()
        scope = self.scope(control)
        control.population = True
        with self.assertRaisesRegex(CgroupScopeError, "no longer empty"):
            scope.place_held_worker_and_release(proc, barrier, deadline=self.deadline())
        self.assertEqual(control.placements, [])
        self.assert_held(proc)
        control.population = False
        with self.assertRaises(CgroupScopeError):
            scope.place_held_worker_and_release(proc, barrier, deadline=self.deadline())
        self.assertFalse(scope.claim_bound_worker(proc.pid, deadline=self.deadline()))

    def test_ambiguous_membership_or_write_error_never_releases(self):
        for outcome in ("ambiguous", "failed"):
            with self.subTest(outcome=outcome):
                proc, barrier = self.child()
                control = PlacementControls(outcome)
                scope = self.scope(control)
                with self.assertRaises(CgroupScopeError):
                    scope.place_held_worker_and_release(proc, barrier, deadline=self.deadline())
                self.assert_held(proc)
                self.assertEqual(control.placements, [proc.pid])
                self.assertFalse(scope.claim_bound_worker(proc.pid, deadline=self.deadline()))
                with self.assertRaises(CgroupScopeError):
                    scope.terminate_all(deadline=self.deadline())
                self.assertEqual(control.kills, 0)

    def test_wrong_barrier_or_raw_pid_refuses_before_placement(self):
        proc, barrier = self.child()
        for child, fd in ((proc.pid, barrier), (proc, proc.stdout.fileno())):
            with self.subTest(child=child, fd=fd):
                control = PlacementControls()
                scope = self.scope(control)
                with self.assertRaises(CgroupScopeError):
                    scope.place_held_worker_and_release(child, fd, deadline=self.deadline())
                self.assertEqual(control.placements, [])
                self.assert_held(proc)
                self.assertFalse(scope.claim_bound_worker(proc.pid, deadline=self.deadline()))

    def test_release_error_cannot_claim_or_reuse(self):
        proc, barrier = self.child()
        control = PlacementControls()
        scope = self.scope(control)
        r, w = os.pipe()
        os.close(r)
        try:
            with self.assertRaises(CgroupScopeError):
                scope.place_held_worker_and_release(proc, w, deadline=self.deadline())
        finally:
            os.close(w)
        self.assertEqual(control.placements, [proc.pid])
        self.assert_held(proc)
        with self.assertRaises(CgroupScopeError):
            scope.place_held_worker_and_release(proc, barrier, deadline=self.deadline())
        self.assertFalse(scope.claim_bound_worker(proc.pid, deadline=self.deadline()))

    def test_exited_child_refused_without_write(self):
        proc, barrier = self.child()
        proc.kill()
        proc.wait(timeout=3)
        control = PlacementControls()
        scope = self.scope(control)
        with self.assertRaisesRegex(CgroupScopeError, "live supervisor-owned child"):
            scope.place_held_worker_and_release(proc, barrier, deadline=self.deadline())
        self.assertEqual(control.placements, [])
