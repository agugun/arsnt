"""Internal completion gate for an independently contained worker.

An installed, trusted supervisor must implement the scope adapter. This
module creates no process, cgroup, account, permission, or authority.
"""
from __future__ import annotations

import subprocess
import time
from typing import Protocol

from .worker_io import WorkerIOError, collect_worker_output, _reap_worker

_SCOPE_SECONDS = 2.0
_POLL_SECONDS = 0.05


class WorkerScopeError(WorkerIOError):
    """No worker output is eligible for submission."""


class WorkerScopeUnconfirmed(WorkerScopeError):
    """Scope cleanup is uncertain; require supervisor recovery before retry."""


class WorkerScope(Protocol):
    """Trusted one-shot dedicated scope, not an interface for request data.

    All methods must honor the supplied absolute monotonic deadline. A
    synchronous gate cannot interrupt a blocking or dishonest adapter.
    A true claim must prove the fresh child was placed before untrusted
    execution, bound exclusively, with all descendants unable to escape.
    The supervisor and unrelated workloads must be outside the scope.
    Never claim a scope twice. Termination affects only that proven scope.
    """

    def claim_bound_worker(self, pid: int, *, deadline: float) -> bool: ...

    def populated(self, *, deadline: float) -> bool: ...

    def terminate_all(self, *, deadline: float) -> None: ...


def _check_deadline(deadline):
    if time.monotonic() >= deadline:
        raise WorkerScopeError("scope control deadline exceeded")


def _populated(scope, deadline):
    _check_deadline(deadline)
    try:
        value = scope.populated(deadline=deadline)
    except Exception as exc:
        raise WorkerScopeError("scope population unconfirmed") from exc
    _check_deadline(deadline)
    if type(value) is not bool:
        raise WorkerScopeError("scope population unconfirmed")
    return value


def _cleanup_scope(scope):
    """Bound cleanup attempts for a successfully claimed exclusive scope."""
    deadline = time.monotonic() + _SCOPE_SECONDS
    try:
        try:
            if not _populated(scope, deadline):
                return
        except Exception:
            # Unknown population is not empty. The scope was independently
            # claimed, so attempt whole-scope termination, not PID guessing.
            pass
        _check_deadline(deadline)
        scope.terminate_all(deadline=deadline)
        while _populated(scope, deadline):
            time.sleep(min(_POLL_SECONDS, max(0, deadline - time.monotonic())))
    except Exception as exc:
        raise WorkerScopeUnconfirmed("worker scope cleanup unconfirmed") from exc


def collect_scoped_worker_output(proc: subprocess.Popen, raw_input: bytes, *,
                                 scope: WorkerScope, timeout_seconds: float = 30) -> bytes:
    """Return output only on complete direct computation AND empty scope.

    The trusted supervisor selects and contains the fixed child before it
    can execute untrusted code. The separately supplied scope adapter
    attests that already-established one-shot binding; no fallback to
    process groups, guessed PIDs or uncontained output is permitted.
    Invalid binding kills/reaps only the owned direct child: the caller
    must recover the unverified scope independently, never signal it here.
    After a valid claim, any refusal triggers bounded scope cleanup.
    Leftover descendants invalidate output even if cleanup succeeds.
    """
    if not isinstance(proc, subprocess.Popen):
        raise WorkerScopeError("expected supervisor-owned child")
    try:
        deadline = time.monotonic() + _SCOPE_SECONDS
        if scope.claim_bound_worker(proc.pid, deadline=deadline) is not True:
            raise WorkerScopeUnconfirmed("worker scope binding unconfirmed")
        _check_deadline(deadline)
    except BaseException as exc:
        _reap_worker(proc)
        if not isinstance(exc, Exception):
            raise
        raise WorkerScopeUnconfirmed("worker scope binding unconfirmed") from exc

    try:
        result = collect_worker_output(proc, raw_input, timeout_seconds=timeout_seconds)
        if _populated(scope, time.monotonic() + _SCOPE_SECONDS):
            raise WorkerScopeError("worker descendants remain after direct child exit")
        return result
    except BaseException:
        _cleanup_scope(scope)
        raise
