"""Join the real adapter lifecycle and completion gate with fake controls.

Native cgroups are exercised only in the separate manual qualification lab.
"""
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from arsnt.core.cgroup_scope import CgroupV2WorkerScope
from arsnt.core.worker_scope import WorkerScopeError, collect_scoped_worker_output
from tests.test_cgroup_scope import FakeControls


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux worker pipes")
class CgroupScopeIntegrationTests(unittest.TestCase):
    def exchange(self, *, leftover):
        control = FakeControls()
        with patch("arsnt.core.cgroup_scope._ControlFiles", return_value=control):
            scope = CgroupV2WorkerScope(72, expected_identity=(3, 42),
                                        deadline=time.monotonic()+2)
        with scope:
            proc = subprocess.Popen([sys.executable, "-I", "-S", "-B", "-c",
                                     "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, close_fds=True)
            try:
                # Simulated placement and population; no real OS scope proof.
                control.members, control.population = (str(proc.pid)+"\n").encode(), True
                scope.record_placed_worker(proc.pid, deadline=time.monotonic()+2)
                control.population = leftover
                if leftover:
                    with self.assertRaisesRegex(WorkerScopeError, "descendants remain"):
                        collect_scoped_worker_output(proc, b"fixture", scope=scope)
                    self.assertEqual(control.kills, 1)
                else:
                    self.assertEqual(collect_scoped_worker_output(proc, b"fixture", scope=scope), b"fixture")
                    self.assertEqual(control.kills, 0)
                self.assertIsNotNone(proc.poll())
                self.assertFalse(control.population)
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=3)
                proc.stdin.close()
                proc.stdout.close()

    def test_success_with_empty_scope(self):
        self.exchange(leftover=False)

    def test_successful_child_with_populated_scope_refuses(self):
        self.exchange(leftover=True)
