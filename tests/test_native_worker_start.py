"""Unprivileged integrated handoff: actual ordinary pipe, simulated controls."""
import os
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from arsnt.core.cgroup_resources import WorkerResourceLimits
from arsnt.core.cgroup_scope import CgroupScopeError, CgroupV2WorkerScope
from arsnt.core.native_worker_start import start_resource_limited_held_worker
from tests.test_held_worker_start import PlacementControls


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux native candidate")
class ResourceLimitedStartTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fd = os.open(tmp.name, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.fd)
        st = os.fstat(self.fd)
        self.identity = (st.st_dev, st.st_ino)
        self.limits = WorkerResourceLimits(4096 * 1024, 0, 8, 25000, 100000)

    def child(self):
        r, w = os.pipe()
        self.addCleanup(os.close, w)
        try:
            proc = subprocess.Popen(
                [sys.executable, "-I", "-S", "-B", "-c",
                 "import os,sys; sys.exit(3) if os.read(int(sys.argv[1]),1)!=b'1' "
                 "else sys.stdout.write('released')", str(r)],
                pass_fds=(r,), stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, close_fds=True,
            )
        finally:
            os.close(r)

        def cleanup():
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=3)
            proc.stdout.close()
        self.addCleanup(cleanup)
        return proc, w

    def assert_held(self, proc):
        self.assertEqual(select.select([proc.stdout], [], [], 0.02)[0], [])
        self.assertIsNone(proc.poll())

    def run_start(self, proc, barrier, *, refusal=None):
        controls = PlacementControls("ambiguous" if refusal == "placement" else "normal")
        self.controls = controls
        order = self.order = []
        pin = self.pin = []
        closed_pins = self.closed_pins = []
        deadline = time.monotonic() + 2

        def make_scope(fd, **kwargs):
            self.assertNotEqual(fd, self.fd)
            st = os.fstat(fd)
            self.assertEqual((st.st_dev, st.st_ino), self.identity)
            self.assertEqual(kwargs, {"expected_identity": self.identity, "deadline": deadline})
            pin.append(fd)
            order.append("scope")
            with patch("arsnt.core.cgroup_scope._ControlFiles", return_value=controls):
                return CgroupV2WorkerScope(fd, **kwargs)

        def phase(name):
            def operation(fd, **kwargs):
                self.assertEqual(fd, pin[0])
                st = os.fstat(fd)
                self.assertEqual((st.st_dev, st.st_ino), self.identity)
                self.assertEqual(kwargs, {"expected_identity": self.identity,
                                          "limits": self.limits, "deadline": deadline})
                self.assert_held(proc)
                order.append(name)
                if refusal == name:
                    raise CgroupScopeError("synthetic " + name + " refusal")
            return operation

        original = controls.place

        def place(pid, ends_at):
            self.assertEqual(ends_at, deadline)
            self.assertEqual(pid, proc.pid)
            self.assert_held(proc)
            order.append("place")
            original(pid, ends_at)

        def close_pin(fd):
            # Observe a successful real close while this module still owns
            # the duplicate, rather than inspecting a potentially reused fd
            # number after the function returns.
            self.assertEqual(fd, pin[0])
            self.assertNotEqual(fd, self.fd)
            st = os.fstat(fd)
            self.assertEqual((st.st_dev, st.st_ino), self.identity)
            os.close(fd)
            closed_pins.append(fd)

        # Patch only the startup module's os reference, not the shared os
        # module used by other threads, subprocess helpers or the test.
        with patch("arsnt.core.native_worker_start.os", wraps=os) as native_os, \
                patch("arsnt.core.native_worker_start.CgroupV2WorkerScope", side_effect=make_scope), \
                patch("arsnt.core.native_worker_start.configure_empty_scope_limits",
                      side_effect=phase("configure")), \
                patch("arsnt.core.native_worker_start.verify_empty_scope_limits",
                      side_effect=phase("verify")), \
                patch.object(controls, "place", side_effect=place):
            self.native_os = native_os
            native_os.close.side_effect = close_pin
            return start_resource_limited_held_worker(
                self.fd, expected_identity=self.identity, limits=self.limits,
                proc=proc, barrier_fd=barrier, deadline=deadline)

    def assert_pin_closed(self):
        self.native_os.dup.assert_called_once_with(self.fd)
        self.native_os.close.assert_called_once_with(self.pin[0])
        self.assertEqual(self.closed_pins, self.pin)
        # Only the duplicate was closed; fixture's original remains owned.
        st = os.fstat(self.fd)
        self.assertEqual((st.st_dev, st.st_ino), self.identity)

    def test_verified_limits_precede_placement_and_release(self):
        proc, barrier = self.child()
        with self.run_start(proc, barrier) as scope:
            self.assertEqual(self.order, ["scope", "configure", "verify", "place"])
            self.assert_pin_closed()
            self.assertEqual(proc.communicate(timeout=3)[0], b"released")
            self.assertTrue(scope.claim_bound_worker(proc.pid, deadline=time.monotonic()+2))
        self.assertTrue(self.controls.closed)

    def test_configuration_refusal_never_places_or_releases(self):
        proc, barrier = self.child()
        with self.assertRaisesRegex(CgroupScopeError, "configure refusal"):
            self.run_start(proc, barrier, refusal="configure")
        self.assertEqual(self.order, ["scope", "configure"])
        self.assert_held(proc)
        self.assertTrue(self.controls.closed)
        self.assertEqual(self.controls.placements, [])
        self.assertEqual(self.controls.kills, 0)
        self.assert_pin_closed()

    def test_readback_refusal_never_places_or_releases(self):
        proc, barrier = self.child()
        with self.assertRaisesRegex(CgroupScopeError, "verify refusal"):
            self.run_start(proc, barrier, refusal="verify")
        self.assertEqual(self.order, ["scope", "configure", "verify"])
        self.assert_held(proc)
        self.assertTrue(self.controls.closed)
        self.assertEqual(self.controls.placements, [])
        self.assertEqual(self.controls.kills, 0)
        self.assert_pin_closed()

    def test_ambiguous_placement_refuses_release_and_does_not_signal_scope(self):
        proc, barrier = self.child()
        with self.assertRaisesRegex(CgroupScopeError, "sole worker placement"):
            self.run_start(proc, barrier, refusal="placement")
        self.assertEqual(self.order, ["scope", "configure", "verify", "place"])
        self.assert_held(proc)
        self.assertTrue(self.controls.closed)
        self.assertEqual(self.controls.kills, 0)
        self.assert_pin_closed()
