"""Candidate owner-only authorization gate, not an installed broker.

Only an already trusted root bootstrap selects the settings, authorization
path/pin, fixed Core channel and held worker implementation. No requester
entry point, privilege acquisition, credential, or engineering approval.
"""
from __future__ import annotations

import hashlib
import json
import re

from .deployment_layout import (
    _parts, _root_directory, _measure, _unique,
    _require_owner_supervisor, audit_owner_enrolled_workspace,
)
from .enrolled_core import EnrolledCoreSettings
from .enrolled_worker_sequence import run_retained_enrolled_fluid_job, _submit_enrolled_output
from .launcher_job import decode_launcher_job
from .fixed_core_channel import FixedEnrolledCoreChannel
from .supervisor_retention import SupervisorRetention

MAX_AUTHORIZATION_BYTES = 4096
_SHA = re.compile(r"[0-9a-f]{64}")
_GEN = re.compile(r"[0-9a-f]{32}")


class OwnerDispatchError(ValueError):
    """No authorized dispatch; do not fall back to a less constrained route."""


def _hex(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def parse_owner_authorization(raw: bytes) -> dict:
    """Strict canonical exact-action owner record; not a bearer credential."""
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_AUTHORIZATION_BYTES:
        raise OwnerDispatchError("owner authorization byte bound")
    try:
        value = json.loads(raw.decode("ascii"), object_pairs_hook=_unique)
        canonical = json.dumps(value, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=True, allow_nan=False).encode("ascii")
    except (ValueError, RecursionError) as exc:
        raise OwnerDispatchError("invalid owner authorization JSON") from exc
    if (type(value) is not dict or set(value) != {
            "schema", "operation", "manifest_sha256", "workspace_sha256",
            "retention_path", "generation_id", "job_sha256"}
            or value["schema"] != "arsnt.owner-fluid-dispatch.v1"
            or value["operation"] not in ("run", "reconcile")
            or not all(_hex(value[k], _SHA) for k in
                       ("manifest_sha256", "workspace_sha256", "job_sha256"))
            or not _hex(value["generation_id"], _GEN) or raw != canonical):
        raise OwnerDispatchError("invalid owner authorization envelope")
    _parts(value["retention_path"], absolute=True)
    return value


def _read_authorization(path, pin):
    if not _hex(pin, _SHA):
        raise OwnerDispatchError("missing independent owner authorization pin")
    parts = _parts(path, absolute=True)
    try:
        with _root_directory(parts[:-1]) as fd:
            identity, raw = _measure(fd, parts[-1], MAX_AUTHORIZATION_BYTES, collect=True)
    except OSError as exc:
        raise OwnerDispatchError("owner authorization unavailable") from exc
    if identity["sha256"] != pin:
        raise OwnerDispatchError("owner authorization differs from pin")
    return parse_owner_authorization(raw)


def _overlap(a, b):
    return a[:len(b)] == b or b[:len(a)] == a


def _check_job(raw, auth):
    job = decode_launcher_job(raw)
    if (hashlib.sha256(raw).hexdigest() != auth["job_sha256"]
            or job.workspace_sha256 != auth["workspace_sha256"]
            or job.generation_id != auth["generation_id"]):
        raise OwnerDispatchError("job differs from exact owner authorization")


def dispatch_owner_authorized_fluid_job(
    *, settings: EnrolledCoreSettings, authorization_path: str,
    expected_authorization_sha256: str, core, trusted_job: bytes | None = None,
    held_worker=None, limits=None, timeout_seconds=None,
    _fixed_core_timeout=None,
) -> dict:
    """Dispatch only the pinned action. Reconcile takes no compute inputs.

    The already trusted bootstrap owns the Core channel, worker factory,
    resource policy and both independent pins. Owner layout measurement
    is read-only; every actual Core operation still re-audits as Core.
    No permission is granted by a file hash or successful preflight.
    """
    _require_owner_supervisor()
    if type(settings) is not EnrolledCoreSettings:
        raise OwnerDispatchError("expected owner-selected Core settings")
    auth = _read_authorization(authorization_path, expected_authorization_sha256)
    if auth["manifest_sha256"] != settings.expected_manifest_sha256:
        raise OwnerDispatchError("authorization differs from enrolled manifest")
    retention = _parts(auth["retention_path"], absolute=True)
    # The journal is a distinct writable owner tree, never code or Core data.
    if any(_overlap(retention, _parts(path, absolute=True)) for path in (
            settings.bundle_path, settings.workspace_path, settings.interpreter_path,
            authorization_path)):
        raise OwnerDispatchError("retention must be independent of code, policy and workspace")

    if auth["operation"] == "run":
        if trusted_job is None or not callable(held_worker) or limits is None or timeout_seconds is None:
            raise OwnerDispatchError("incomplete owner run context")
        _check_job(trusted_job, auth)
    elif any(arg is not None for arg in (trusted_job, held_worker, limits, timeout_seconds)):
        raise OwnerDispatchError("reconcile accepts no compute inputs")

    measured = audit_owner_enrolled_workspace(
        expected_manifest_sha256=settings.expected_manifest_sha256,
        bundle_path=settings.bundle_path, interpreter_path=settings.interpreter_path,
        workspace_path=settings.workspace_path, core_uid=settings.core_uid,
        core_gid=settings.core_gid, modeler_uid=settings.modeler_uid)
    if (measured["workspace_sha256"] != auth["workspace_sha256"]
            or measured["manifest_sha256"] != auth["manifest_sha256"]
            or measured["acceptance_enabled"] is not False):
        raise OwnerDispatchError("authorization differs from measured enrollment")

    if _fixed_core_timeout is not None:
        if core is not None:
            raise OwnerDispatchError("fixed Core transport cannot be overridden")
        core = FixedEnrolledCoreChannel(settings, auth["job_sha256"], _fixed_core_timeout)
    elif core is None:
        raise OwnerDispatchError("missing trusted Core channel")

    # Descriptor retained through dispatch, with root-owned safe ancestors
    # and exact private mode. No path from input or modeler output.
    with _root_directory(retention, core_identity=(0, 0)) as fd:
        with SupervisorRetention(fd, workspace_sha256=auth["workspace_sha256"]) as journal:
            if auth["operation"] == "run":
                return run_retained_enrolled_fluid_job(
                    trusted_job, journal=journal, core=core, held_worker=held_worker,
                    limits=limits, timeout_seconds=timeout_seconds)
            job, output = journal.load_ready(auth["generation_id"])
            _check_job(job, auth)
            return _submit_enrolled_output(core, job, output)


def dispatch_fixed_owner_fluid_job(
    *, settings: EnrolledCoreSettings, authorization_path: str,
    expected_authorization_sha256: str, core_timeout_seconds: float,
    trusted_job: bytes | None = None, held_worker=None, limits=None, timeout_seconds=None,
) -> dict:
    """Owner-only candidate using a fixed channel, not an injected Core callback."""
    if core_timeout_seconds is None:
        raise OwnerDispatchError("missing owner Core transport deadline")
    return dispatch_owner_authorized_fluid_job(
        settings=settings, authorization_path=authorization_path,
        expected_authorization_sha256=expected_authorization_sha256,
        core=None, trusted_job=trusted_job, held_worker=held_worker, limits=limits,
        timeout_seconds=timeout_seconds, _fixed_core_timeout=core_timeout_seconds)
