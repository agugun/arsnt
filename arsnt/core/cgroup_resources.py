"""Uninstalled resource-control candidate for an independently owned cgroup.

Only a trusted owner supervisor may use this on a fresh exclusive empty
domain before releasing a held worker. No cgroup creation, process movement,
account changes, policy defaults, or public operation selection. Missing
controllers, partial configuration, or unverifiable readback require the
owner to abandon/recover the scope without dispatch; never fall back to
unbounded execution. The owner must prevent worker delegation/migration.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import os
import sys

from .cgroup_scope import (
    CgroupScopeError, _ControlFiles, _deadline, _members, parse_cgroup_population,
)

_MAX_READBACK = 128
_MAX_INTEGER = 2**63 - 1
_CONTROLS = frozenset({
    "pids.max", "memory.max", "memory.swap.max", "cpu.max.burst", "cpu.max",
})


@dataclass(frozen=True, slots=True)
class WorkerResourceLimits:
    """Exact owner-selected ceilings, no engineering sizing recommendations.

    Memory and swap are separately bounded in bytes, tasks includes threads,
    and CPU is a quota in microseconds per period (rate, not total CPU time).
    These are not limits on disk, network, GPU, or total job duration.
    """

    memory_bytes: int
    swap_bytes: int
    max_tasks: int
    cpu_quota_us: int
    cpu_period_us: int


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise CgroupScopeError("invalid finite worker resource limit")
    return value


def _values(limits):
    if not sys.platform.startswith("linux") or type(limits) is not WorkerResourceLimits:
        raise CgroupScopeError("expected owner-selected Linux resource limits")
    page = os.sysconf("SC_PAGE_SIZE")
    if type(page) is not int or page <= 0:
        raise CgroupScopeError("unconfirmed memory page size")
    memory = _integer(limits.memory_bytes, page, _MAX_INTEGER)
    swap = _integer(limits.swap_bytes, 0, _MAX_INTEGER)
    if memory % page or swap % page:
        raise CgroupScopeError("memory and swap ceilings must be page aligned")
    tasks = _integer(limits.max_tasks, 1, 2**31 - 1)
    quota = _integer(limits.cpu_quota_us, 1000, _MAX_INTEGER)
    period = _integer(limits.cpu_period_us, 1000, 1000000)
    # Set burst to zero before changing quota. No unbounded 'max' or float,
    # no silently rounded page limits or implicit default resource sizes.
    return {
        "pids.max": str(tasks).encode("ascii"),
        "memory.max": str(memory).encode("ascii"),
        "memory.swap.max": str(swap).encode("ascii"),
        "cpu.max.burst": b"0",
        "cpu.max": f"{quota} {period}".encode("ascii"),
    }


def _empty(control, deadline):
    if (control.read("cgroup.type", deadline) != b"domain\n"
            or parse_cgroup_population(control.read("cgroup.events", deadline))
            or _members(control.read("cgroup.procs", deadline))):
        raise CgroupScopeError("resource controls require an empty exclusive domain")


@contextmanager
def _scope(scope_fd, expected_identity, deadline):
    control = _ControlFiles(scope_fd, expected_identity, deadline)
    try:
        _empty(control, deadline)
        # Non-root scope with an independently available termination control.
        # Opening the control is not a write or signal.
        control.check_termination_control(deadline)
        yield control
    finally:
        control.close()


def _open_limit(control, name, mode, deadline):
    if name not in _CONTROLS or mode not in (os.O_RDONLY, os.O_WRONLY):
        raise CgroupScopeError("unsupported worker resource control")
    return control._open(name, mode, deadline)


def _read_limit(control, name, deadline):
    fd = _open_limit(control, name, os.O_RDONLY, deadline)
    try:
        data = bytearray()
        while len(data) <= _MAX_READBACK:
            _deadline(deadline)
            chunk = os.read(fd, _MAX_READBACK + 1 - len(data))
            if not chunk:
                break
            data.extend(chunk)
        _deadline(deadline)
        if not 1 <= len(data) <= _MAX_READBACK:
            raise CgroupScopeError("resource control readback byte bound")
        return bytes(data)
    finally:
        os.close(fd)


def _write_limit(control, fd, value, deadline):
    control.check(deadline)
    if os.write(fd, value) != len(value):
        raise CgroupScopeError("resource control write unconfirmed")
    _deadline(deadline)


def _verify(control, values, deadline):
    _empty(control, deadline)
    for name, value in values.items():
        if _read_limit(control, name, deadline) != value + b"\n":
            raise CgroupScopeError("resource control readback mismatch: " + name)
    _empty(control, deadline)


def configure_empty_scope_limits(scope_fd: int, *, expected_identity: tuple[int, int],
                                 limits: WorkerResourceLimits, deadline: float):
    """Apply all finite ceilings to the pinned empty domain, verify exact readback.

    No rollback on partial writes; the trusted owner must discard/recover
    any failed scope. Pre-opening all required controls before writes avoids
    partial application for a missing/denied controller, but runtime errors
    can still leave partial state. Do not dispatch on any failure.
    """
    values = _values(limits)
    try:
        with _scope(scope_fd, expected_identity, deadline) as control, ExitStack() as stack:
            descriptors = {}
            # Do not write anything until every fixed control is readable,
            # writable and descriptor-bound to the independently pinned scope.
            for name in values:
                _read_limit(control, name, deadline)
                fd = _open_limit(control, name, os.O_WRONLY, deadline)
                stack.callback(os.close, fd)
                descriptors[name] = fd
            for name, value in values.items():
                _empty(control, deadline)
                _write_limit(control, descriptors[name], value, deadline)
            _verify(control, values, deadline)
    except OSError as exc:
        raise CgroupScopeError("worker resource configuration unconfirmed") from exc


def verify_empty_scope_limits(scope_fd: int, *, expected_identity: tuple[int, int],
                              limits: WorkerResourceLimits, deadline: float):
    """Recheck the exact ceilings before placement, without modifying them.

    This is a point-in-time check, not an attestation of exclusive ownership
    or that controllers are actually exercised under an engineering workload.
    """
    values = _values(limits)
    try:
        with _scope(scope_fd, expected_identity, deadline) as control:
            _verify(control, values, deadline)
    except OSError as exc:
        raise CgroupScopeError("worker resource verification unconfirmed") from exc
