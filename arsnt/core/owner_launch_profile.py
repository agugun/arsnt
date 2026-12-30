"""Uninstalled owner-managed one-shot launch profile and authorization lifecycle.

Only an already trusted root bootstrap selects the profile directory/pin,
exact independently admitted input, admitted record identity, held worker
implementation or recovery generation. No public broker, installation or
new OS permission.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
import fcntl
import hashlib
import json
import os
import secrets
import stat

from .artifact_admission import ArtifactReceipt, MAX_ARTIFACT_BYTES
from .cgroup_resources import WorkerResourceLimits, _values
from .deployment_layout import (
    _measure, _parts, _require_owner_supervisor, _root_directory, _unique,
    audit_owner_enrolled_workspace,
)
from .enrolled_core import EnrolledCoreSettings
from .launcher_job import LauncherJobContext, decode_launcher_job, encode_launcher_job
from .owner_fluid_dispatch import (
    MAX_AUTHORIZATION_BYTES, _GEN, _SHA, _hex, _overlap, dispatch_fixed_owner_fluid_job,
    parse_owner_authorization,
)
from .owner_runtime import RUNTIME_INTERPRETER, audit_owner_managed_runtime
from .supervisor_retention import SupervisorRetention
from .worker_io import MAX_WORKER_SECONDS

MAX_PROFILE_BYTES = 16384
MAX_ADMISSION_BYTES = 8192
_PROFILE = "profile.json"
_REVOKED = "revoked"


class OwnerLaunchProfileError(ValueError):
    """The launch profile is unavailable, refused, busy or revoked."""


@dataclass(frozen=True, slots=True)
class AdmittedProfileJob:
    """Independently retained exact record identity, not a bearer credential."""

    generation_id: str
    record_sha256: str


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
            "runtime_path", "runtime_manifest_sha256",
            "operations", "limits", "worker_timeout_seconds", "core_timeout_seconds"}
            or raw != canonical or value["schema"] != "arsnt.owner-launch-profile.v2"
            or not _hex(value["profile_id"], _SHA)
            or not _hex(value["workspace_sha256"], _SHA)
            or not _hex(value["runtime_manifest_sha256"], _SHA)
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
                 settings["workspace_path"], value["retention_path"], value["runtime_path"]):
        _parts(path, absolute=True)
    if settings["interpreter_path"] != value["runtime_path"] + "/" + RUNTIME_INTERPRETER:
        raise OwnerLaunchProfileError("profile interpreter differs from fixed managed runtime")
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
            runtime = _parts(policy["runtime_path"], absolute=True)
            protected = [_parts(settings[k], absolute=True)
                         for k in ("bundle_path", "workspace_path")]
            if any(_overlap(runtime, path) for path in protected):
                raise OwnerLaunchProfileError("runtime overlaps protected code/workspace")
            protected.append(runtime)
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


def _publish_record(fd, name, raw, *, limit, require_new=False):
    """No-replace exact record, readback and sync before dispatch.

    A leftover staging file or extra link is not automatically repaired.
    Exact authorizations may be reused, but newly minted admissions must
    never reuse an existing generation record. The durable journal remains
    the authoritative new-computation gate.
    """
    if type(raw) is not bytes or not 1 <= len(raw) <= limit:
        raise OwnerLaunchProfileError("launch record byte bound")
    exists = _exists(fd, name)
    if exists and require_new:
        raise OwnerLaunchProfileError("generation already admitted; do not retry with a new ID")
    if not exists:
        temporary = ".launch-record-" + secrets.token_hex(16)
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
    identity, actual = _measure(fd, name, limit, collect=True)
    if actual != raw:
        raise OwnerLaunchProfileError("existing launch record differs from exact job")
    os.fsync(fd)
    return identity["sha256"]


def _audit_policy(policy):
    settings = EnrolledCoreSettings(**policy["settings"])
    runtime = audit_owner_managed_runtime(runtime_path=policy["runtime_path"],
                expected_manifest_sha256=policy["runtime_manifest_sha256"],
                interpreter_path=settings.interpreter_path)
    if (runtime["manifest_sha256"] != policy["runtime_manifest_sha256"]
            or runtime["interpreter_path"] != settings.interpreter_path
            or runtime["acceptance_enabled"] is not False):
        raise OwnerLaunchProfileError("profile differs from measured runtime")
    measured = audit_owner_enrolled_workspace(**asdict(settings))
    if (measured["workspace_sha256"] != policy["workspace_sha256"]
            or measured["manifest_sha256"] != settings.expected_manifest_sha256
            or measured["acceptance_enabled"] is not False):
        raise OwnerLaunchProfileError("profile differs from measured enrollment")
    return settings


def admit_profile_fluid_job(*, profile_directory: str, expected_profile_sha256: str,
                            model_name: str, input_receipt: ArtifactReceipt,
                            input_bytes: bytes) -> AdmittedProfileJob:
    """Mint a new owner generation for exact independently selected input.

    The bootstrap must already have selected the intended model and retained
    an independently obtained Core artifact receipt plus exact bounded bytes.
    Neither a receipt nor a hash establishes caller authorization. This path
    never opens the Core store or DB; Core rechecks the stored object at prepare.
    A fresh admission is a distinct owner action, not a retry mechanism.
    """
    with _profile(profile_directory, expected_profile_sha256) as (fd, policy):
        if "run" not in policy["operations"]:
            raise OwnerLaunchProfileError("run not enabled by owner profile")
        if (type(input_receipt) is not ArtifactReceipt
                or not _hex(input_receipt.sha256, _SHA)
                or type(input_receipt.size_bytes) is not int
                or type(input_bytes) is not bytes
                or not 1 <= len(input_bytes) <= MAX_ARTIFACT_BYTES
                or len(input_bytes) != input_receipt.size_bytes
                or hashlib.sha256(input_bytes).hexdigest() != input_receipt.sha256):
            raise OwnerLaunchProfileError("exact input differs from trusted receipt")
        _audit_policy(policy)
        generation_id = secrets.token_hex(16)
        job = encode_launcher_job(LauncherJobContext(
            policy["workspace_sha256"], generation_id, model_name,
            input_receipt.sha256, input_receipt.size_bytes))
        raw = _canonical({"schema": "arsnt.owner-profile-admission.v1",
                          "profile_sha256": expected_profile_sha256,
                          "job": json.loads(job)})
        try:
            record_pin = _publish_record(fd, "admission-" + generation_id, raw,
                                         limit=MAX_ADMISSION_BYTES, require_new=True)
        except OSError as exc:
            raise OwnerLaunchProfileError("admission publication unconfirmed; do not retry") from exc
        return AdmittedProfileJob(generation_id, record_pin)


def _load_admission(fd, pin, policy, admission):
    if (type(admission) is not AdmittedProfileJob
            or not _hex(admission.generation_id, _GEN)
            or not _hex(admission.record_sha256, _SHA)):
        raise OwnerLaunchProfileError("invalid independent admitted job identity")
    try:
        name = "admission-" + admission.generation_id
        if stat.S_IMODE(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode) != 0o400:
            raise OwnerLaunchProfileError("admission record must be read-only")
        identity, raw = _measure(fd, name, MAX_ADMISSION_BYTES, collect=True)
    except OSError as exc:
        raise OwnerLaunchProfileError("admitted job unavailable") from exc
    if identity["sha256"] != admission.record_sha256:
        raise OwnerLaunchProfileError("admitted job differs from independent record pin")
    try:
        record = json.loads(raw.decode("ascii"), object_pairs_hook=_unique)
        canonical = _canonical(record)
    except (ValueError, RecursionError) as exc:
        raise OwnerLaunchProfileError("invalid admission record") from exc
    if (type(record) is not dict or set(record) != {"schema", "profile_sha256", "job"}
            or raw != canonical or record["schema"] != "arsnt.owner-profile-admission.v1"
            or record["profile_sha256"] != pin):
        raise OwnerLaunchProfileError("admission differs from selected profile")
    raw_job = _canonical(record["job"])
    job = decode_launcher_job(raw_job)
    if (job.generation_id != admission.generation_id
            or job.workspace_sha256 != policy["workspace_sha256"]):
        raise OwnerLaunchProfileError("admission differs from selected generation/workspace")
    return raw_job


def _dispatch(profile_directory, pin, *, operation, admission=None, held_worker=None, generation_id=None):
    with _profile(profile_directory, pin) as (fd, policy):
        if operation not in policy["operations"]:
            raise OwnerLaunchProfileError("operation not enabled by owner profile")
        settings = _audit_policy(policy)
        if operation == "reconcile":
            if not _hex(generation_id, _GEN):
                raise OwnerLaunchProfileError("invalid owner recovery generation")
            # Never accept supplied output or create a job for reconciliation.
            with _root_directory(_parts(policy["retention_path"], absolute=True),
                                 core_identity=(0, 0)) as journal_fd:
                with SupervisorRetention(journal_fd, workspace_sha256=policy["workspace_sha256"]) as journal:
                    raw_job, _ = journal.load_ready(generation_id)
        else:
            if not callable(held_worker):
                raise OwnerLaunchProfileError("missing trusted held worker")
            raw_job = _load_admission(fd, pin, policy, admission)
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
        authorization_pin = _publish_record(fd, name, raw, limit=MAX_AUTHORIZATION_BYTES)
        compute = ({"trusted_job": raw_job, "held_worker": held_worker,
                    "limits": WorkerResourceLimits(**policy["limits"]),
                    "timeout_seconds": policy["worker_timeout_seconds"]} if operation == "run" else {})
        return dispatch_fixed_owner_fluid_job(
            settings=settings, authorization_path=profile_directory + "/" + name,
            expected_authorization_sha256=authorization_pin,
            core_timeout_seconds=policy["core_timeout_seconds"], **compute)


def run_profile_fluid_job(*, profile_directory: str, expected_profile_sha256: str,
                          admitted_job: AdmittedProfileJob, held_worker) -> dict:
    """Trusted one-shot run; select only an independently retained admission."""
    return _dispatch(profile_directory, expected_profile_sha256, operation="run",
                     admission=admitted_job, held_worker=held_worker)


def reconcile_profile_fluid_job(*, profile_directory: str, expected_profile_sha256: str,
                                generation_id: str) -> dict:
    """Trusted explicit recovery of a ready generation, no compute parameters."""
    return _dispatch(profile_directory, expected_profile_sha256, operation="reconcile",
                     generation_id=generation_id)
