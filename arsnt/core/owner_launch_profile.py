"""Uninstalled owner-managed one-shot launch profile and authorization lifecycle.

Only an already trusted root bootstrap selects the profile directory/pin,
admitted job, held worker implementation or recovery generation. No public
broker, installation or new OS permission.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, fields
import fcntl
import hashlib
import json
import os
import secrets

from .cgroup_resources import WorkerResourceLimits, _values
from .deployment_layout import (
    _measure, _parts, _require_owner_supervisor, _root_directory, _unique,
    audit_owner_enrolled_workspace,
)
from .enrolled_core import EnrolledCoreSettings
from .launcher_job import decode_launcher_job
from .owner_fluid_dispatch import (
    MAX_AUTHORIZATION_BYTES, _GEN, _SHA, _hex, _overlap, dispatch_fixed_owner_fluid_job,
    parse_owner_authorization,
)
from .supervisor_retention import SupervisorRetention
from .worker_io import MAX_WORKER_SECONDS

MAX_PROFILE_BYTES = 16384
_PROFILE = "profile.json"
_REVOKED = "revoked"


class OwnerLaunchProfileError(ValueError):
    """The launch profile is unavailable, refused, busy or revoked."""


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def parse_launch_profile(raw: bytes) -> dict:
    """Canonical owner-pinned profile, not a bearer authorization."""
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_PROFILE_BYTES:
        raise OwnerLaunchProfileError("launch profile byte bound")
    try:
        value = json.loads(raw.decode("ascii"), object_pairs_hook=_unique)
        canonical = _canonical(value)
    except (ValueError, RecursionError) as exc:
        raise OwnerLaunchProfileError("invalid launch profile JSON") from exc
    if (type(value) is not dict or set(value) != {
            "schema", "profile_id", "settings", "workspace_sha256", "retention_path",
            "operations", "limits", "worker_timeout_seconds", "core_timeout_seconds"}
            or raw != canonical or value["schema"] != "arsnt.owner-launch-profile.v1"
            or not _hex(value["profile_id"], _SHA)
            or not _hex(value["workspace_sha256"], _SHA)
            or value["operations"] not in (["run"], ["reconcile"], ["reconcile", "run"])
            or any(type(value[k]) is not int or not 1 <= value[k] <= MAX_WORKER_SECONDS
                   for k in ("worker_timeout_seconds", "core_timeout_seconds"))):
        raise OwnerLaunchProfileError("invalid launch profile envelope")
    settings, limits = value["settings"], value["limits"]
    if (type(settings) is not dict or set(settings) != {f.name for f in fields(EnrolledCoreSettings)}
            or type(limits) is not dict or set(limits) != {f.name for f in fields(WorkerResourceLimits)}
            or not _hex(settings["expected_manifest_sha256"], _SHA)
            or any(type(settings[k]) is not int or not 1 <= settings[k] < 2**32-1
                   for k in ("core_uid", "core_gid", "modeler_uid"))
            or settings["core_uid"] == settings["modeler_uid"]):
        raise OwnerLaunchProfileError("invalid launch profile settings or limits")
    for path in (settings["bundle_path"], settings["interpreter_path"],
                 settings["workspace_path"], value["retention_path"]):
        _parts(path, absolute=True)
    # Use existing finite/aligned resource validator, not a new sizing policy.
    _values(WorkerResourceLimits(**limits))
    return value


def _exists(fd, name):
    try:
        os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


@contextmanager
def _profile(directory, pin, *, permit_revoked=False):
    """Hold exclusive nonblocking descriptor lock through issue/dispatch/revoke.

    Root must not replace the profile directory or restore old contents.
    A successful revocation never races a cooperating in-flight dispatch.
    """
    _require_owner_supervisor()
    if not _hex(pin, _SHA):
        raise OwnerLaunchProfileError("missing independent launch profile pin")
    parts = _parts(directory, absolute=True)
    with _root_directory(parts, core_identity=(0, 0)) as fd:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise OwnerLaunchProfileError("launch profile busy or lock unavailable") from exc
        try:
            identity, raw = _measure(fd, _PROFILE, MAX_PROFILE_BYTES, collect=True)
            if identity["sha256"] != pin:
                raise OwnerLaunchProfileError("launch profile differs from owner pin")
            policy = parse_launch_profile(raw)
            # Profile and journal are separate owner trees, not executable/Core trees.
            settings = policy["settings"]
            retention = _parts(policy["retention_path"], absolute=True)
            protected = [_parts(settings[k], absolute=True)
                         for k in ("bundle_path", "interpreter_path", "workspace_path")]
            if _overlap(parts, retention) or any(
                    _overlap(path, protected_path) for path in (parts, retention)
                    for protected_path in protected):
                raise OwnerLaunchProfileError("launch profile/retention overlap protected paths")
            if not permit_revoked and _exists(fd, _REVOKED):
                raise OwnerLaunchProfileError("launch profile revoked")
            yield fd, policy
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)


def revoke_launch_profile(*, profile_directory: str, expected_profile_sha256: str) -> None:
    """Owner-only durable tombstone. Never remove it or cancel an active job.

    Any existing tombstone (even an incomplete one) refuses later launch.
    The owner must wait for a busy profile to quiesce before revocation.
    """
    with _profile(profile_directory, expected_profile_sha256, permit_revoked=True) as (fd, _):
        try:
            if not _exists(fd, _REVOKED):
                marker = os.open(_REVOKED, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                                 os.O_NOFOLLOW | os.O_CLOEXEC, 0o400, dir_fd=fd)
                try:
                    os.fchmod(marker, 0o400)
                    os.fsync(marker)
                finally:
                    os.close(marker)
            os.fsync(fd)
        except OSError as exc:
            raise OwnerLaunchProfileError("revocation unconfirmed; do not dispatch") from exc


def _publish_authorization(fd, name, raw):
    """No-replace exact record, readback and sync before dispatch.

    A leftover staging file or extra link is not automatically repaired.
    An existing identical complete record may be reused; durable journal
    reservation remains the authoritative new-computation gate.
    """
    if not _exists(fd, name):
        temporary = ".authorization-" + secrets.token_hex(16)
        staged = False
        try:
            child = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                            os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=fd)
            staged = True
            try:
                with os.fdopen(child, "wb", closefd=False) as stream:
                    stream.write(raw)
                    stream.flush()
                os.fchmod(child, 0o400)
                os.fsync(child)
            finally:
                os.close(child)
            os.link(temporary, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        finally:
            if staged:
                os.unlink(temporary, dir_fd=fd)
    identity, actual = _measure(fd, name, MAX_AUTHORIZATION_BYTES, collect=True)
    if actual != raw:
        raise OwnerLaunchProfileError("existing authorization differs from exact job")
    os.fsync(fd)
    return identity["sha256"]


def _dispatch(profile_directory, pin, *, operation, raw_job=None, held_worker=None, generation_id=None):
    with _profile(profile_directory, pin) as (fd, policy):
        if operation not in policy["operations"]:
            raise OwnerLaunchProfileError("operation not enabled by owner profile")
        settings = EnrolledCoreSettings(**policy["settings"])
        measured = audit_owner_enrolled_workspace(**asdict(settings))
        if (measured["workspace_sha256"] != policy["workspace_sha256"]
                or measured["manifest_sha256"] != settings.expected_manifest_sha256
                or measured["acceptance_enabled"] is not False):
            raise OwnerLaunchProfileError("profile differs from measured enrollment")
        if operation == "reconcile":
            if not _hex(generation_id, _GEN):
                raise OwnerLaunchProfileError("invalid owner recovery generation")
            # Never accept supplied output or create a job for reconciliation.
            with _root_directory(_parts(policy["retention_path"], absolute=True),
                                 core_identity=(0, 0)) as journal_fd:
                with SupervisorRetention(journal_fd, workspace_sha256=policy["workspace_sha256"]) as journal:
                    raw_job, _ = journal.load_ready(generation_id)
        elif not callable(held_worker):
            raise OwnerLaunchProfileError("missing trusted held worker")
        job = decode_launcher_job(raw_job)
        if job.workspace_sha256 != policy["workspace_sha256"]:
            raise OwnerLaunchProfileError("job differs from launch profile workspace")
        digest = hashlib.sha256(raw_job).hexdigest()
        raw = _canonical({"schema": "arsnt.owner-fluid-dispatch.v1", "operation": operation,
                          "manifest_sha256": settings.expected_manifest_sha256,
                          "workspace_sha256": job.workspace_sha256, "generation_id": job.generation_id,
                          "job_sha256": digest, "retention_path": policy["retention_path"]})
        parse_owner_authorization(raw)
        name = operation + "-" + job.generation_id + "-" + digest
        authorization_pin = _publish_authorization(fd, name, raw)
        compute = ({"trusted_job": raw_job, "held_worker": held_worker,
                    "limits": WorkerResourceLimits(**policy["limits"]),
                    "timeout_seconds": policy["worker_timeout_seconds"]} if operation == "run" else {})
        return dispatch_fixed_owner_fluid_job(
            settings=settings, authorization_path=profile_directory + "/" + name,
            expected_authorization_sha256=authorization_pin,
            core_timeout_seconds=policy["core_timeout_seconds"], **compute)


def run_profile_fluid_job(*, profile_directory: str, expected_profile_sha256: str,
                          trusted_job: bytes, held_worker) -> dict:
    """Trusted one-shot run; profile selects exact enrolled settings and ceilings."""
    return _dispatch(profile_directory, expected_profile_sha256, operation="run",
                     raw_job=trusted_job, held_worker=held_worker)


def reconcile_profile_fluid_job(*, profile_directory: str, expected_profile_sha256: str,
                                generation_id: str) -> dict:
    """Trusted explicit recovery of a ready generation, no compute parameters."""
    return _dispatch(profile_directory, expected_profile_sha256, operation="reconcile",
                     generation_id=generation_id)
