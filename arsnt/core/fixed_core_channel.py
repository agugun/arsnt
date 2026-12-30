"""Uninstalled fixed one-shot Core subprocess transport.

An independently trusted owner bootstrap chooses the measured settings and
exact job pin. No public request interface or OS permission mechanism.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import math
import re
import subprocess

from .artifact_admission import MAX_ARTIFACT_BYTES
from .deployment_layout import _require_owner_supervisor, audit_owner_enrolled_workspace
from .enrolled_core import EnrolledCoreSettings
from .launcher_job import decode_launcher_job
from .worker_io import MAX_WORKER_SECONDS, collect_worker_output

_ENTRY = "/arsnt/core/fixed_core_entry.py"
_PREPARE_MARKER = b"P"
_MAX_RECEIPT_BYTES = 1024
_SHA = re.compile(r"[0-9a-f]{64}")


class FixedCoreChannelError(ValueError):
    """Refused or unconfirmed fixed Core transport; no automatic retry."""


def _canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _receipt(raw):
    if type(raw) is not bytes or not 1 <= len(raw) <= _MAX_RECEIPT_BYTES:
        raise FixedCoreChannelError("Core receipt byte bound")
    try:
        value = json.loads(raw.decode("ascii"))
        canonical = _canonical(value)
    except (ValueError, RecursionError) as exc:
        raise FixedCoreChannelError("invalid Core response") from exc
    if (raw != canonical or type(value) is not dict
            or set(value) != {"result", "version_id", "replayed", "acceptance_enabled"}
            or value["result"] != "recorded_draft"
            or type(value["version_id"]) is not int or value["version_id"] <= 0
            or type(value["replayed"]) is not bool or value["acceptance_enabled"] is not False):
        raise FixedCoreChannelError("invalid or unlocked Core receipt")
    return value


@dataclass(frozen=True, slots=True)
class FixedEnrolledCoreChannel:
    """Fixed channel bound to an exact owner-selected enrolled job digest."""

    settings: EnrolledCoreSettings
    expected_job_sha256: str
    timeout_seconds: float

    def __post_init__(self):
        _require_owner_supervisor()
        if (type(self.settings) is not EnrolledCoreSettings
                or type(self.expected_job_sha256) is not str
                or not _SHA.fullmatch(self.expected_job_sha256)
                or type(self.timeout_seconds) not in (int, float)
                or not 0 < self.timeout_seconds <= MAX_WORKER_SECONDS
                or not math.isfinite(self.timeout_seconds)):
            raise FixedCoreChannelError("invalid fixed Core channel context")

    def _call(self, operation, raw_job, payload):
        _require_owner_supervisor()
        job = decode_launcher_job(raw_job)
        if hashlib.sha256(raw_job).hexdigest() != self.expected_job_sha256:
            raise FixedCoreChannelError("job differs from owner channel pin")
        if (operation not in ("prepare", "submit") or type(payload) is not bytes
                or not 1 <= len(payload) <= MAX_ARTIFACT_BYTES
                or (operation == "prepare" and payload != _PREPARE_MARKER)):
            raise FixedCoreChannelError("invalid fixed Core operation or payload")
        settings = asdict(self.settings)
        measured = audit_owner_enrolled_workspace(**settings)
        if (measured["workspace_sha256"] != job.workspace_sha256
                or measured["manifest_sha256"] != self.settings.expected_manifest_sha256
                or measured["acceptance_enabled"] is not False):
            raise FixedCoreChannelError("Core channel differs from measured enrollment")
        # Root-managed complete bundle and interpreter were just measured.
        # No shell, PATH lookup, caller-selected script, env, uid or extra FDs.
        proc = subprocess.Popen(
            [self.settings.interpreter_path, "-I", "-S", "-B",
             self.settings.bundle_path + _ENTRY, _canonical(settings).decode("ascii"),
             operation, raw_job.decode("ascii")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd="/", env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, close_fds=True,
            user=self.settings.core_uid, group=self.settings.core_gid,
            extra_groups=[], umask=0o077,
        )
        return collect_worker_output(proc, payload, timeout_seconds=self.timeout_seconds)

    def prepare(self, trusted_job: bytes) -> bytes:
        job = decode_launcher_job(trusted_job)
        result = self._call("prepare", trusted_job, _PREPARE_MARKER)
        if (len(result) != job.input_size_bytes
                or hashlib.sha256(result).hexdigest() != job.input_sha256):
            raise FixedCoreChannelError("Core prepare response differs from exact input")
        return result

    def submit(self, trusted_job: bytes, output: bytes) -> dict:
        return _receipt(self._call("submit", trusted_job, output))
