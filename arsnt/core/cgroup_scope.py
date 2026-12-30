"""Uninstalled Linux cgroup v2 worker-scope candidate.

Only an owner-reviewed bootstrap may select and provision a fresh exclusive
scope, prevent migration/escape, and place the stopped worker. This module
does not create cgroups, spawn, grant access or install. The internal
held-child handoff moves only the supervisor-owned unreaped child into the
independently provisioned scope before release.
"""
from __future__ import annotations

import math
import os
import re
import stat
import subprocess
import sys
import time

_MAX_CONTROL = 65536
_MAX_MOUNTINFO = 1024 * 1024
_DIGITS = re.compile(rb"[0-9]+")
_KEY = re.compile(rb"[a-zA-Z0-9_.-]+")
_FLAGS = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)


class CgroupScopeError(ValueError):
    """No confirmed scope operation; owner recovery may be required."""


def _deadline(deadline):
    now = time.monotonic()
    if (type(deadline) not in (float, int) or not now < deadline <= now + 10
            or not math.isfinite(deadline)):
        raise CgroupScopeError("cgroup control deadline exceeded")


def _bounded(raw, limit=_MAX_CONTROL):
    if type(raw) is not bytes or len(raw) > limit:
        raise CgroupScopeError("cgroup control byte bound")
    return raw


def parse_cgroup_population(raw: bytes) -> bool:
    """Strict bounded cgroup.events parser, including unknown numeric keys."""
    fields = {}
    for line in _bounded(raw).splitlines():
        parts = line.split()
        if (len(parts) != 2 or not _KEY.fullmatch(parts[0]) or not _DIGITS.fullmatch(parts[1])
                or parts[0] in fields):
            raise CgroupScopeError("invalid cgroup events")
        fields[parts[0]] = parts[1]
    if fields.get(b"populated") not in (b"0", b"1"):
        raise CgroupScopeError("cgroup population unconfirmed")
    return fields[b"populated"] == b"1"


def _members(raw):
    pids, seen = [], set()
    for line in _bounded(raw).splitlines():
        if not _DIGITS.fullmatch(line) or len(line) > 10:
            raise CgroupScopeError("invalid cgroup membership")
        pid = int(line)
        if not 0 < pid < 2**31 or pid in seen:
            raise CgroupScopeError("ambiguous cgroup membership")
        pids.append(pid)
        seen.add(pid)
    return pids


def _fd_mount_id(raw):
    values = [line.split()[1:] for line in _bounded(raw).splitlines()
              if line.startswith(b"mnt_id:")]
    if (len(values) != 1 or len(values[0]) != 1
            or not _DIGITS.fullmatch(values[0][0])):
        raise CgroupScopeError("cgroup descriptor mount unconfirmed")
    return values[0][0]


def _is_cgroup2_mount(raw, mount_id):
    found = []
    for line in _bounded(raw, _MAX_MOUNTINFO).splitlines():
        left, sep, right = line.partition(b" - ")
        fields = left.split()
        if fields and fields[0] == mount_id:
            if not sep or len(fields) < 6 or not right.split():
                raise CgroupScopeError("invalid cgroup mount record")
            found.append(right.split()[0])
    return found == [b"cgroup2"]


def _read_file(path, limit, deadline):
    _deadline(deadline)
    with open(path, "rb") as stream:
        raw = stream.read(limit + 1)
    _deadline(deadline)
    return _bounded(raw, limit)


def _mount_id(fd, deadline):
    return _fd_mount_id(_read_file("/proc/self/fdinfo/" + str(fd), _MAX_CONTROL, deadline))


def _directory_identity(fd, expected):
    st = os.fstat(fd)
    if (not stat.S_ISDIR(st.st_mode) or st.st_uid != 0 or stat.S_IMODE(st.st_mode) & 0o7022
            or (st.st_dev, st.st_ino) != expected):
        raise CgroupScopeError("scope descriptor is not the pinned owner-controlled directory")


class _ControlFiles:
    """Fixed control names relative to one verified/pinned directory FD."""

    def __init__(self, fd, expected, deadline):
        _deadline(deadline)
        if (not sys.platform.startswith("linux") or type(fd) is not int or fd < 0
                or type(expected) is not tuple or len(expected) != 2
                or any(type(v) is not int or v < 0 for v in expected) or not expected[1]):
            raise CgroupScopeError("invalid pinned Linux scope descriptor")
        self.fd = os.dup(fd)
        self.expected = expected
        try:
            _directory_identity(self.fd, expected)
            self.mount_id = _mount_id(self.fd, deadline)
            if not _is_cgroup2_mount(_read_file("/proc/self/mountinfo", _MAX_MOUNTINFO, deadline),
                                     self.mount_id):
                raise CgroupScopeError("scope is not on a verified cgroup v2 mount")
            _deadline(deadline)
        except BaseException:
            self.close()
            raise

    def check(self, deadline):
        _deadline(deadline)
        if self.fd is None:
            raise CgroupScopeError("scope descriptor closed")
        _directory_identity(self.fd, self.expected)
        if _mount_id(self.fd, deadline) != self.mount_id:
            raise CgroupScopeError("scope mount identity changed")

    def _open(self, name, mode, deadline):
        self.check(deadline)
        fd = os.open(name, mode | _FLAGS, dir_fd=self.fd)
        try:
            st = os.fstat(fd)
            if (not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or stat.S_IMODE(st.st_mode) & 0o7022
                    or st.st_dev != self.expected[0] or _mount_id(fd, deadline) != self.mount_id):
                raise CgroupScopeError("unsafe scope control identity")
            _deadline(deadline)
            return fd
        except BaseException:
            os.close(fd)
            raise

    def read(self, name, deadline):
        if name not in ("cgroup.type", "cgroup.events", "cgroup.procs"):
            raise CgroupScopeError("unsupported scope control")
        fd = self._open(name, os.O_RDONLY, deadline)
        try:
            data = bytearray()
            while len(data) <= _MAX_CONTROL:
                _deadline(deadline)
                chunk = os.read(fd, min(4096, _MAX_CONTROL + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            _deadline(deadline)
            return _bounded(bytes(data))
        finally:
            os.close(fd)

    def check_termination_control(self, deadline):
        # Opening is not a signal. Refuse missing/unwritable control before
        # the caller places a worker.
        fd = self._open("cgroup.kill", os.O_WRONLY, deadline)
        os.close(fd)

    def place(self, pid, deadline):
        # Only the trusted held-child handoff invokes this fixed control.
        fd = self._open("cgroup.procs", os.O_WRONLY, deadline)
        try:
            _deadline(deadline)
            raw = str(pid).encode("ascii")
            if os.write(fd, raw) != len(raw):
                raise CgroupScopeError("scope placement write unconfirmed")
            _deadline(deadline)
        finally:
            os.close(fd)

    def kill(self, deadline):
        fd = self._open("cgroup.kill", os.O_WRONLY, deadline)
        try:
            _deadline(deadline)
            if os.write(fd, b"1") != 1:
                raise CgroupScopeError("scope termination write unconfirmed")
            _deadline(deadline)
        finally:
            os.close(fd)

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class CgroupV2WorkerScope:
    """Structurally implements the worker-scope lifecycle contract (#718).

    Must be constructed before placement using an independently pinned FD
    from a trusted owner-controlled dedicated new domain cgroup. The owner
    must ensure exclusive use and no worker migration or delegation. No
    point-in-time control-file check proves those prerequisites.
    """

    def __init__(self, scope_fd: int, *, expected_identity: tuple[int, int], deadline: float):
        self._control = None
        self._pid = None
        self._claimed = False
        self._claim_attempted = False
        self._placement_attempted = False
        self._termination_attempted = False
        try:
            self._control = _ControlFiles(scope_fd, expected_identity, deadline)
            if self._control.read("cgroup.type", deadline) != b"domain\n":
                raise CgroupScopeError("scope must be a normal non-root domain cgroup")
            if self._read_population(deadline) or _members(self._control.read("cgroup.procs", deadline)):
                raise CgroupScopeError("new worker scope is not empty")
            self._control.check_termination_control(deadline)
        except BaseException:
            self.close()
            raise

    def _check(self, deadline):
        if self._control is None:
            raise CgroupScopeError("worker scope closed")
        self._control.check(deadline)

    def _read_population(self, deadline):
        return parse_cgroup_population(self._control.read("cgroup.events", deadline))

    def record_placed_worker(self, pid: int, *, deadline: float):
        """Record sole placed child while supervisor keeps execution blocked.

        Caller must provide the actual trusted unreaped child PID and enforce
        the pre-execution barrier. This does not move or stop a process.
        """
        self._check(deadline)
        if (self._placement_attempted or type(pid) is not int or not 0 < pid < 2**31
                or pid == os.getpid()):
            raise CgroupScopeError("invalid or repeated scope placement")
        self._placement_attempted = True
        if (self._control.read("cgroup.type", deadline) != b"domain\n"
                or _members(self._control.read("cgroup.procs", deadline)) != [pid]
                or not self._read_population(deadline)):
            raise CgroupScopeError("sole worker placement unconfirmed")
        self._pid = pid

    def place_held_worker_and_release(self, proc: subprocess.Popen, barrier_fd: int, *,
                                      deadline: float):
        """Internal trusted supervisor handoff, not a public spawn/dispatch API.

        The supervisor must exclusively own this fresh unreaped child, with
        a trusted fixed bootstrap already blocked on this fresh pipe's read
        end before any untrusted execution. No other waiter, descriptor user,
        or writer may race the handoff. The owner must independently ensure
        exclusive scope provisioning and nondelegation. The caller retains
        responsibility for closing the barrier FD and bounded child/scope
        recovery on any refusal; do not reuse the scope after an attempt.
        """
        self._check(deadline)
        if self._placement_attempted or self._claim_attempted:
            raise CgroupScopeError("scope handoff already attempted")
        # Poison the one-shot binding even on a failed placement or release.
        self._placement_attempted = True
        try:
            import fcntl

            if (type(proc) is not subprocess.Popen or type(proc.pid) is not int
                    or not 0 < proc.pid < 2**31 or proc.pid == os.getpid()
                    or proc.poll() is not None):
                raise CgroupScopeError("expected live supervisor-owned child")
            if (type(barrier_fd) is not int or barrier_fd < 3
                    or not stat.S_ISFIFO(os.fstat(barrier_fd).st_mode)
                    or fcntl.fcntl(barrier_fd, fcntl.F_GETFL) & os.O_ACCMODE != os.O_WRONLY):
                raise CgroupScopeError("expected supervisor-owned write pipe barrier")
            os.set_blocking(barrier_fd, False)
            if (self._control.read("cgroup.type", deadline) != b"domain\n"
                    or self._read_population(deadline)
                    or _members(self._control.read("cgroup.procs", deadline))):
                raise CgroupScopeError("scope no longer empty before placement")
            # Do not reap between checking child liveness and the migration:
            # even if it exits, its PID cannot be reused while unreaped.
            self._control.place(proc.pid, deadline)
            if (self._control.read("cgroup.type", deadline) != b"domain\n"
                    or _members(self._control.read("cgroup.procs", deadline)) != [proc.pid]
                    or not self._read_population(deadline)):
                raise CgroupScopeError("sole worker placement unconfirmed")
            _deadline(deadline)
            if os.write(barrier_fd, b"1") != 1:
                raise CgroupScopeError("worker release unconfirmed")
            _deadline(deadline)
            self._pid = proc.pid
        except OSError as exc:
            raise CgroupScopeError("worker placement or release unconfirmed") from exc

    def claim_bound_worker(self, pid: int, *, deadline: float) -> bool:
        self._check(deadline)
        if self._claim_attempted:
            return False
        self._claim_attempted = True
        if type(pid) is not int or self._pid is None or pid != self._pid:
            return False
        self._claimed = True
        return True

    def populated(self, *, deadline: float) -> bool:
        self._check(deadline)
        if not self._claimed:
            raise CgroupScopeError("scope not claimed")
        return self._read_population(deadline)

    def terminate_all(self, *, deadline: float):
        self._check(deadline)
        if not self._claimed or self._termination_attempted:
            raise CgroupScopeError("scope termination not authorized by a fresh claim")
        self._termination_attempted = True
        self._control.kill(deadline)

    def close(self):
        """Close descriptors only; never implicitly signal an unverified scope."""
        if self._control is not None:
            self._control.close()
            self._control = None

    def __enter__(self):
        if self._control is None:
            raise CgroupScopeError("worker scope closed")
        return self

    def __exit__(self, *exc):
        self.close()
