"""Uninstalled trusted supervisor handoff joining resource setup and placement.

An independently authorized owner provides a fresh exclusive pinned domain,
finite limits, and an actual unreaped child held behind a trusted fixed
bootstrap barrier. No creation, privilege transition, dispatch selection or
authorization is provided here. No caller-controlled request data belongs
in this interface. On any refusal, the owner must close the barrier and
recover the child and dedicated scope; no fallback or retry on the scope.
"""
from __future__ import annotations

import os
import subprocess

from .cgroup_resources import (
    WorkerResourceLimits, configure_empty_scope_limits, verify_empty_scope_limits,
)
from .cgroup_scope import CgroupScopeError, CgroupV2WorkerScope, _deadline


def start_resource_limited_held_worker(
    scope_fd: int, *, expected_identity: tuple[int, int], limits: WorkerResourceLimits,
    proc: subprocess.Popen, barrier_fd: int, deadline: float,
) -> CgroupV2WorkerScope:
    """Return the completion-gate scope only after verified limits and release.

    All steps use one duplicated scope descriptor. The caller exclusively
    owns the fresh child and both the independent scope provisioning and
    trusted barrier relationship. The child must not execute untrusted code
    until the start token arrives. On success the caller owns the returned
    scope and must use the existing scoped completion gate before submission.
    No implicit kill of an unverified scope, even after partial configuration.
    """
    _deadline(deadline)
    if type(scope_fd) is not int or scope_fd < 0:
        raise CgroupScopeError("invalid scope descriptor")
    try:
        pinned = os.dup(scope_fd)
    except OSError as exc:
        raise CgroupScopeError("scope descriptor unavailable") from exc
    scope = None
    try:
        scope = CgroupV2WorkerScope(pinned, expected_identity=expected_identity, deadline=deadline)
        configure_empty_scope_limits(pinned, expected_identity=expected_identity,
                                     limits=limits, deadline=deadline)
        verify_empty_scope_limits(pinned, expected_identity=expected_identity,
                                  limits=limits, deadline=deadline)
        scope.place_held_worker_and_release(proc, barrier_fd, deadline=deadline)
        return scope
    except BaseException:
        if scope is not None:
            scope.close()
        raise
    finally:
        os.close(pinned)
