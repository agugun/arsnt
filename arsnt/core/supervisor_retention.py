"""Uninstalled, owner-selected Linux supervisor retention.

This journal is separate from Core's authoritative outcome and store. Only
trusted supervisor code may reserve/mark ready; no path, operation, or
generation is selected from modeler output. No scanning, cleanup or grants.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat

from .artifact_admission import (
    ArtifactAdmissionError, ArtifactReceipt, MAX_ARTIFACT_BYTES,
    _check_store, _signature, admit_artifact_bytes, read_admitted_bytes,
)
from .launcher_job import MAX_JOB_BYTES, decode_launcher_job


class SupervisorRetentionError(ValueError):
    """No new computation or submission is authorized by this failure."""


_SHA = re.compile(r"[0-9a-f]{64}")
_GEN = re.compile(r"[0-9a-f]{32}")
_READY_SCHEMA = "arsnt.supervisor-ready.v1"
_MAX_READY_BYTES = 1024


def _hex(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


class SupervisorRetention:
    """Own a duplicate of an independently selected private directory FD.

    Owner must provision a durable, separate supervisor directory and sync
    its parent before use; modeler and unrelated accounts must not have write
    access. This is not installed identity or filesystem-detachment attestation.
    """

    def __init__(self, dir_fd: int, *, workspace_sha256: str):
        if not _hex(workspace_sha256, _SHA):
            raise SupervisorRetentionError("invalid owner workspace identity")
        self._workspace = workspace_sha256
        self._fd = None
        try:
            _check_store(dir_fd)
            self._fd = os.dup(dir_fd)
            self._check()
        except (OSError, ArtifactAdmissionError, SupervisorRetentionError) as exc:
            self.close()
            raise SupervisorRetentionError("unsafe supervisor retention directory") from exc

    def close(self):
        if self._fd is not None:
            fd, self._fd = self._fd, None
            os.close(fd)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _check(self):
        try:
            _check_store(self._fd)
        except (OSError, ArtifactAdmissionError) as exc:
            raise SupervisorRetentionError("unsafe or closed supervisor retention directory") from exc

    def _name(self, kind, generation_id):
        if kind not in ("job", "ready") or not _hex(generation_id, _GEN):
            raise SupervisorRetentionError("invalid retained generation identity")
        return kind + "-" + self._workspace + "-" + generation_id

    def _job(self, raw, generation_id=None):
        job = decode_launcher_job(raw)
        if (job.workspace_sha256 != self._workspace or
                (generation_id is not None and job.generation_id != generation_id)):
            raise SupervisorRetentionError("job differs from owner workspace or generation")
        return job

    def _read(self, name, limit):
        self._check()
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                     dir_fd=self._fd)
        try:
            before = os.fstat(fd)
            if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.geteuid()
                    or stat.S_IMODE(before.st_mode) != 0o400 or before.st_nlink != 1
                    or not 1 <= before.st_size <= limit):
                raise SupervisorRetentionError("unsafe retention record metadata")
            with os.fdopen(fd, "rb", closefd=False) as stream:
                raw = stream.read(before.st_size + 1)
            after = os.fstat(fd)
            current = os.stat(name, dir_fd=self._fd, follow_symlinks=False)
            if (_signature(before) != _signature(after) or _signature(after) != _signature(current)
                    or len(raw) != before.st_size):
                raise SupervisorRetentionError("retention record changed during read")
            return raw
        finally:
            os.close(fd)

    def _publish(self, name, raw, limit):
        """Atomic no-replace record, readback, and file/directory sync.

        A crash may leave a stage or a linked record with extra links: safe
        refusal, never automatic cleanup/replacement or another computation.
        """
        self._check()
        if type(raw) is not bytes or not 1 <= len(raw) <= limit:
            raise SupervisorRetentionError("retention record byte bound")
        temporary = ".retention-" + secrets.token_hex(16)
        staged = False
        try:
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                         0o600, dir_fd=self._fd)
            staged = True
            try:
                with os.fdopen(fd, "wb", closefd=False) as stream:
                    stream.write(raw)
                    stream.flush()
                os.fchmod(fd, 0o400)
                os.fsync(fd)
            finally:
                os.close(fd)
            try:
                os.link(temporary, name, src_dir_fd=self._fd, dst_dir_fd=self._fd,
                        follow_symlinks=False)
            except FileExistsError as exc:
                raise SupervisorRetentionError("generation already retained; explicit recovery only") from exc
            finally:
                os.unlink(temporary, dir_fd=self._fd)
                staged = False
            if self._read(name, limit) != raw:
                raise SupervisorRetentionError("retention record readback mismatch")
            os.fsync(self._fd)
        except OSError as exc:
            raise SupervisorRetentionError("retention publication unconfirmed") from exc
        finally:
            if staged:
                try:
                    os.unlink(temporary, dir_fd=self._fd)
                except OSError as exc:
                    raise SupervisorRetentionError("retention staging cleanup unconfirmed") from exc

    def reserve(self, trusted_job: bytes) -> None:
        """Single new-computation reservation, durable before Core prepare."""
        job = self._job(trusted_job)
        # Never treat orphaned ready state as a fresh job.
        self._check()
        try:
            os.stat(self._name("ready", job.generation_id), dir_fd=self._fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise SupervisorRetentionError("cannot verify generation reservation") from exc
        else:
            raise SupervisorRetentionError("generation already retained; explicit recovery only")
        self._publish(self._name("job", job.generation_id), trusted_job, MAX_JOB_BYTES)

    def retain_completed(self, trusted_job: bytes, output: bytes) -> None:
        """Called by the trusted sequence only after confirmed owner cleanup."""
        job = self._job(trusted_job)
        try:
            if self._read(self._name("job", job.generation_id), MAX_JOB_BYTES) != trusted_job:
                raise SupervisorRetentionError("retained job differs from completed job")
            if type(output) is not bytes or not 1 <= len(output) <= MAX_ARTIFACT_BYTES:
                raise SupervisorRetentionError("completed artifact byte bound")
            receipt = admit_artifact_bytes(self._fd, output, claimed_sha256=_sha(output))
            record = _encode({"schema": _READY_SCHEMA, "job_sha256": _sha(trusted_job),
                              "artifact_sha256": receipt.sha256, "size_bytes": receipt.size_bytes})
            self._publish(self._name("ready", job.generation_id), record, _MAX_READY_BYTES)
        except (OSError, ArtifactAdmissionError) as exc:
            raise SupervisorRetentionError("completed artifact retention unconfirmed") from exc

    def load_ready(self, generation_id: str) -> tuple[bytes, bytes]:
        """Reopen exact owner-selected ready material, never regenerate.

        A reservation with no valid ready record remains unresolved. A
        valid publication after an uncertain directory sync may be recovered
        only after full readback and a new successful directory sync.
        """
        try:
            job_raw = self._read(self._name("job", generation_id), MAX_JOB_BYTES)
            self._job(job_raw, generation_id)
            record = self._read(self._name("ready", generation_id), _MAX_READY_BYTES)
            value = json.loads(record.decode("ascii"))
            if (type(value) is not dict or set(value) != {
                    "schema", "job_sha256", "artifact_sha256", "size_bytes"}
                    or value["schema"] != _READY_SCHEMA or value["job_sha256"] != _sha(job_raw)
                    or not _hex(value["artifact_sha256"], _SHA)
                    or type(value["size_bytes"]) is not int
                    or not 1 <= value["size_bytes"] <= MAX_ARTIFACT_BYTES
                    or _encode(value) != record):
                raise SupervisorRetentionError("invalid retained ready binding")
            output = read_admitted_bytes(self._fd, ArtifactReceipt(value["artifact_sha256"], value["size_bytes"]))
            # Recheck both immutable records before making bytes eligible.
            if (self._read(self._name("job", generation_id), MAX_JOB_BYTES) != job_raw
                    or self._read(self._name("ready", generation_id), _MAX_READY_BYTES) != record):
                raise SupervisorRetentionError("retained ready context changed")
            os.fsync(self._fd)
            return job_raw, output
        except SupervisorRetentionError:
            raise
        except (OSError, ValueError, RecursionError) as exc:
            raise SupervisorRetentionError("retained generation not ready or unverifiable") from exc
