"""Resource policy regression with ordinary temporary files and fake controls."""
from dataclasses import replace
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from arsnt.core.cgroup_scope import CgroupScopeError
from arsnt.core.cgroup_resources import (
    WorkerResourceLimits, configure_empty_scope_limits, verify_empty_scope_limits,
    _read_limit, _write_limit,
)
from tests.test_cgroup_scope import FakeControls


class ResourceControls(FakeControls):
    """Fake scope backed by local regular files; never a real cgroup mount."""
    initial = {
        "pids.max": b"max\n",
        "memory.max": b"max\n",
        "memory.swap.max": b"max\n",
        "cpu.max.burst": b"0\n",
        "cpu.max": b"max 100000\n",
    }

    def __init__(self, path):
        super().__init__()
        self.path = Path(path)
        self.writes = []
        self.fds = []
        self.names = {}
        self.denied = None
        self.bad_readback = None
        self.late_population = False
        self.fail_write = None
        for name, raw in self.initial.items():
            (self.path / name).write_bytes(raw)

    def _open(self, name, mode, deadline):
        self.check(deadline)
        if name == self.denied and mode == os.O_WRONLY:
            raise PermissionError("simulated denied controller")
        fd = os.open(self.path / name, mode)
        self.fds.append(fd)
        self.names[fd] = name
        return fd

    def reset(self):
        self.closed = False

    def kernel_write(self, control, fd, value, deadline):
        assert control is self
        name = self.names[fd]
        self.writes.append((name, value))
        if name == self.fail_write:
            raise OSError("simulated partial configuration")
        _write_limit(control, fd, value, deadline)
        # Emulate cgroup readback (kernel parses and normalizes the write).
        raw = b"max\n" if name == self.bad_readback else value + b"\n"
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, raw)
        if self.late_population:
            self.population = True


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux resource configuration")
class CgroupResourceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.control = ResourceControls(tmp.name)
        self.page = os.sysconf("SC_PAGE_SIZE")
        self.limits = WorkerResourceLimits(self.page * 1024, 0, 8, 25000, 100000)

    def deadline(self):
        return time.monotonic() + 2

    def configure(self, limits=None):
        self.control.reset()
        with patch("arsnt.core.cgroup_resources._ControlFiles", return_value=self.control), \
                patch("arsnt.core.cgroup_resources._write_limit", side_effect=self.control.kernel_write):
            configure_empty_scope_limits(72, expected_identity=(3, 42),
                                         limits=limits or self.limits, deadline=self.deadline())

    def verify(self):
        self.control.reset()
        with patch("arsnt.core.cgroup_resources._ControlFiles", return_value=self.control):
            verify_empty_scope_limits(72, expected_identity=(3, 42), limits=self.limits,
                                      deadline=self.deadline())

    def test_exact_finite_configuration_and_read_only_recheck(self):
        self.configure()
        expected = {
            "pids.max": b"8",
            "memory.max": str(self.page * 1024).encode(),
            "memory.swap.max": b"0",
            "cpu.max.burst": b"0",
            "cpu.max": b"25000 100000",
        }
        self.assertEqual(dict(self.control.writes), expected)
        self.assertEqual(len(self.control.writes), len(expected))
        for name, value in expected.items():
            self.assertEqual((self.control.path / name).read_bytes(), value + b"\n")
        self.verify()
        self.assertEqual(len(self.control.writes), len(expected))
        self.assertTrue(self.control.closed)
        for fd in self.control.fds:
            with self.assertRaises(OSError):
                os.fstat(fd)

    def test_explicit_positive_swap_allowed(self):
        self.configure(replace(self.limits, swap_bytes=self.page * 2))
        self.assertEqual((self.control.path / "memory.swap.max").read_bytes(),
                         str(self.page * 2).encode() + b"\n")

    def test_invalid_limits_refused_before_scope_access(self):
        for change in (
            {"memory_bytes": 0}, {"memory_bytes": self.page + 1},
            {"memory_bytes": "max"}, {"memory_bytes": 2**63},
            {"swap_bytes": -1}, {"swap_bytes": 1},
            {"max_tasks": True}, {"max_tasks": 0}, {"max_tasks": 2**31},
            {"cpu_quota_us": 999}, {"cpu_quota_us": 1.5},
            {"cpu_period_us": 999}, {"cpu_period_us": 1000001},
        ):
            with self.subTest(change=change), patch("arsnt.core.cgroup_resources._ControlFiles") as opener:
                with self.assertRaises(CgroupScopeError):
                    configure_empty_scope_limits(72, expected_identity=(3, 42),
                        limits=replace(self.limits, **change), deadline=self.deadline())
                opener.assert_not_called()

    def test_missing_or_denied_controller_no_partial_configuration(self):
        # Last control missing/denied: preceding controls must not be written.
        self.control.denied = "cpu.max"
        with self.assertRaises(CgroupScopeError):
            self.configure()
        self.assertEqual(self.control.writes, [])
        self.assertTrue(self.control.closed)
        self.control.denied = None
        (self.control.path / "cpu.max").unlink()
        with self.assertRaises(CgroupScopeError):
            self.configure()
        self.assertEqual(self.control.writes, [])
        self.assertTrue(self.control.closed)

    def test_populated_or_nondomain_scope_refused_before_write(self):
        for domain, population, members in (
            (b"domain\n", True, b""),
            (b"threaded\n", False, b""),
            (b"domain\n", False, b"111\n"),
        ):
            self.control.domain, self.control.population, self.control.members = domain, population, members
            with self.subTest(domain=domain, population=population, members=members):
                with self.assertRaises(CgroupScopeError):
                    self.configure()
                self.assertEqual(self.control.writes, [])
        self.assertTrue(self.control.closed)

    def test_population_during_configuration_stops_remaining_writes(self):
        self.control.late_population = True
        with self.assertRaisesRegex(CgroupScopeError, "empty"):
            self.configure()
        self.assertEqual(self.control.writes, [("pids.max", b"8")])

    def test_partial_write_and_mismatch_are_not_success(self):
        self.control.fail_write = "memory.max"
        with self.assertRaisesRegex(CgroupScopeError, "configuration unconfirmed"):
            self.configure()
        self.assertEqual([name for name, _ in self.control.writes], ["pids.max", "memory.max"])
        self.control.fail_write = None
        self.control.bad_readback = "cpu.max"
        with self.assertRaisesRegex(CgroupScopeError, "readback mismatch: cpu.max"):
            self.configure()
        self.assertTrue(self.control.closed)

    def test_changed_or_unbounded_readback_refused_without_writes(self):
        self.configure()
        before = list(self.control.writes)
        for raw in (b"max\n", b"25001 100000\n", b"25000 100000 extra\n"):
            (self.control.path / "cpu.max").write_bytes(raw)
            with self.subTest(raw=raw), self.assertRaisesRegex(CgroupScopeError, "readback mismatch"):
                self.verify()
            self.assertEqual(self.control.writes, before)

    def test_oversize_readback_and_short_write_refuse(self):
        (self.control.path / "memory.max").write_bytes(b"x" * 129)
        with self.assertRaisesRegex(CgroupScopeError, "byte bound"):
            _read_limit(self.control, "memory.max", self.deadline())
        fd = os.open(self.control.path / "pids.max", os.O_WRONLY)
        try:
            with patch("arsnt.core.cgroup_resources.os.write", return_value=0):
                with self.assertRaisesRegex(CgroupScopeError, "write unconfirmed"):
                    _write_limit(self.control, fd, b"8", self.deadline())
        finally:
            os.close(fd)

    def test_actual_ordinary_filesystem_not_a_cgroup(self):
        fd = os.open(self.control.path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            st = os.fstat(fd)
            # Ignore DAC solely for this test; actual mount check must fail.
            with patch("arsnt.core.cgroup_scope._directory_identity"), \
                    self.assertRaisesRegex(CgroupScopeError, "not on a verified cgroup v2"):
                configure_empty_scope_limits(fd, expected_identity=(st.st_dev, st.st_ino),
                                             limits=self.limits, deadline=self.deadline())
            self.assertEqual({name: (self.control.path / name).read_bytes()
                              for name in self.control.initial}, self.control.initial)
        finally:
            os.close(fd)
