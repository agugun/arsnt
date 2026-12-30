"""Candidate parsing and lifecycle; never write to real cgroup controls."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from arsnt.core.cgroup_scope import (
    CgroupScopeError, CgroupV2WorkerScope, parse_cgroup_population,
    _ControlFiles, _fd_mount_id, _is_cgroup2_mount, _members, _directory_identity,
)


class CgroupParserTests(unittest.TestCase):
    def test_population_strict_and_forward_compatible(self):
        self.assertFalse(parse_cgroup_population(b"populated 0\nfrozen 0\n"))
        self.assertTrue(parse_cgroup_population(b"frozen 0\npopulated 1\nfuture 23\n"))
        for raw in (b"", b"frozen 0\n", b"populated 2\n", b"populated -1\n",
                    b"populated 0\npopulated 0\n", b"populated 1 extra\n",
                    b"populated \xff\n", b"x"*65537, b"populated 1\nunknown abc\n"):
            with self.subTest(raw=raw[:40]), self.assertRaises(CgroupScopeError):
                parse_cgroup_population(raw)

    def test_membership_rejects_ambiguous_or_invalid_pids(self):
        self.assertEqual(_members(b""), [])
        self.assertEqual(_members(b"123\n42\n"), [123, 42])
        for raw in (b"0\n", b"-1\n", b"123\n123\n", b"123 456\n",
                    b"2147483648\n", b"123\n\n", b"x"*65537):
            with self.subTest(raw=raw[:40]), self.assertRaises(CgroupScopeError):
                _members(raw)

    def test_mount_id_and_filesystem_are_independent(self):
        mount_id = _fd_mount_id(b"pos:\t0\nflags:\t02100000\nmnt_id:\t42\n")
        self.assertEqual(mount_id, b"42")
        actual = (b"41 30 0:1 / /tmp rw - tmpfs tmpfs rw\n"
                  b"42 30 0:2 / /sys/fs/cgroup rw - cgroup2 cgroup rw\n")
        self.assertTrue(_is_cgroup2_mount(actual, mount_id))
        self.assertFalse(_is_cgroup2_mount(actual, b"41"))
        self.assertFalse(_is_cgroup2_mount(actual, b"99"))
        self.assertFalse(_is_cgroup2_mount(actual + actual, b"42"))
        for raw in (b"", b"mnt_id: x\n", b"mnt_id: 1\nmnt_id: 2\n"):
            with self.assertRaises(CgroupScopeError):
                _fd_mount_id(raw)


class FakeControls:
    """In-memory kernel control simulation; no host signaling."""
    def __init__(self, *, population=False, members=b"", domain=b"domain\n", kill_access=True):
        self.population = population
        self.members = members
        self.domain = domain
        self.kill_access = kill_access
        self.kills = 0
        self.closed = False

    def check(self, deadline):
        if self.closed or time.monotonic() >= deadline:
            raise CgroupScopeError("closed or deadline")

    def read(self, name, deadline):
        self.check(deadline)
        return {"cgroup.type": self.domain, "cgroup.events": b"populated 1\n" if self.population else b"populated 0\n",
                "cgroup.procs": self.members}[name]

    def check_termination_control(self, deadline):
        self.check(deadline)
        if not self.kill_access:
            raise PermissionError("no control access")

    def kill(self, deadline):
        self.check(deadline)
        self.kills += 1
        self.population = False
        self.members = b""

    def close(self):
        self.closed = True


class CgroupLifecycleTests(unittest.TestCase):
    def deadline(self):
        return time.monotonic() + 2

    def scope(self, control):
        with patch("arsnt.core.cgroup_scope._ControlFiles", return_value=control) as factory:
            scope = CgroupV2WorkerScope(72, expected_identity=(3, 42), deadline=self.deadline())
            factory.assert_called_once()
            self.assertEqual(factory.call_args.args[:2], (72, (3, 42)))
        self.addCleanup(scope.close)
        return scope

    def test_empty_dedicated_domain_and_available_kill_required(self):
        for control in (FakeControls(population=True), FakeControls(members=b"45\n"),
                        FakeControls(domain=b"threaded\n"), FakeControls(kill_access=False)):
            with self.subTest(control=control), self.assertRaises((CgroupScopeError, PermissionError)):
                self.scope(control)
            self.assertTrue(control.closed)
            self.assertEqual(control.kills, 0)

    def test_record_and_one_shot_claim_then_scoped_termination(self):
        control = FakeControls()
        scope = self.scope(control)
        control.members = b"111\n"
        control.population = True
        scope.record_placed_worker(111, deadline=self.deadline())
        self.assertTrue(scope.claim_bound_worker(111, deadline=self.deadline()))
        self.assertFalse(scope.claim_bound_worker(111, deadline=self.deadline()))
        self.assertTrue(scope.populated(deadline=self.deadline()))
        scope.terminate_all(deadline=self.deadline())
        self.assertFalse(scope.populated(deadline=self.deadline()))
        self.assertEqual(control.kills, 1)
        with self.assertRaises(CgroupScopeError):
            scope.terminate_all(deadline=self.deadline())

    def test_wrong_binding_never_allows_scope_signaling(self):
        control = FakeControls()
        scope = self.scope(control)
        control.members, control.population = b"111\n", True
        scope.record_placed_worker(111, deadline=self.deadline())
        self.assertFalse(scope.claim_bound_worker(112, deadline=self.deadline()))
        self.assertFalse(scope.claim_bound_worker(111, deadline=self.deadline()))
        with self.assertRaises(CgroupScopeError):
            scope.terminate_all(deadline=self.deadline())
        self.assertEqual(control.kills, 0)

    def test_missing_or_nonexclusive_placement_refused(self):
        for pids, population in ((b"", False), (b"111\n112\n", True), (b"112\n", True),
                                 (b"111\n", False)):
            control = FakeControls()
            scope = self.scope(control)
            control.members, control.population = pids, population
            with self.assertRaises(CgroupScopeError):
                scope.record_placed_worker(111, deadline=self.deadline())
            self.assertFalse(scope.claim_bound_worker(111, deadline=self.deadline()))
            with self.assertRaises(CgroupScopeError):
                scope.terminate_all(deadline=self.deadline())
            self.assertEqual(control.kills, 0)

    def test_unclaimed_closed_and_expired_scope_refuse_without_signal(self):
        control = FakeControls()
        scope = self.scope(control)
        for method in (scope.populated, scope.terminate_all):
            with self.assertRaises(CgroupScopeError):
                method(deadline=self.deadline())
        with self.assertRaises(CgroupScopeError):
            scope.record_placed_worker(111, deadline=time.monotonic()-1)
        scope.close()
        self.assertTrue(control.closed)
        with self.assertRaises(CgroupScopeError):
            scope.claim_bound_worker(111, deadline=self.deadline())
        self.assertEqual(control.kills, 0)


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux descriptor checks")
class DescriptorRefusalTests(unittest.TestCase):
    def test_normal_filesystem_cannot_become_scope(self):
        with TemporaryDirectory() as tmp:
            # No real cgroup paths are opened. Fake directory owner check
            # only; the actual kernel mount record must reject tmp.
            fd = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY)
            try:
                st = os.fstat(fd)
                with patch("arsnt.core.cgroup_scope._directory_identity"):
                    with self.assertRaisesRegex(CgroupScopeError, "not on a verified cgroup v2"):
                        _ControlFiles(fd, (st.st_dev, st.st_ino), time.monotonic()+2)
                self.assertEqual(list(Path(tmp).iterdir()), [])
            finally:
                os.close(fd)

    def test_wrong_inode_is_refused(self):
        with TemporaryDirectory() as tmp:
            fd = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY)
            try:
                st = os.fstat(fd)
                with self.assertRaises(CgroupScopeError):
                    _directory_identity(fd, (st.st_dev, st.st_ino+1))
            finally:
                os.close(fd)
