"""Internal Linux byte admission primitive for a preselected private Core store.

The directory descriptor must be selected by trusted deployment code. This
module does not establish that trust boundary, accept arbitrary input paths,
register files in SQLite, or confer engineering eligibility.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
import re
import secrets
import stat
import sys

MAX_ARTIFACT_BYTES = 4 * 1024 * 1024
_DIGEST = re.compile(r"[0-9a-f]{64}")


class ArtifactAdmissionError(ValueError):
    """Refused or unsuccessful artifact intake; never treat as approval."""


@dataclass(frozen=True)
class ArtifactReceipt:
    sha256: str
    size_bytes: int


def _name(receipt: ArtifactReceipt) -> str:
    if (type(receipt) is not ArtifactReceipt or type(receipt.sha256) is not str
            or not _DIGEST.fullmatch(receipt.sha256)
            or type(receipt.size_bytes) is not int
            or not 1 <= receipt.size_bytes <= MAX_ARTIFACT_BYTES):
        raise ArtifactAdmissionError("invalid artifact receipt")
    return "sha256-" + receipt.sha256


def _check_store(dir_fd: int) -> None:
    if not sys.platform.startswith("linux"):
        raise ArtifactAdmissionError("artifact admission requires the Linux candidate")
    if type(dir_fd) is not int or dir_fd < 0:
        raise ArtifactAdmissionError("invalid store descriptor")
    st = os.fstat(dir_fd)
    if (not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid()
            or stat.S_IMODE(st.st_mode) != 0o700):
        raise ArtifactAdmissionError("store must be a private owner-controlled directory")


def _signature(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mode, st.st_uid, st.st_nlink,
            st.st_mtime_ns, st.st_ctime_ns)


def _read_verified(dir_fd: int, receipt: ArtifactReceipt) -> bytes:
    name = _name(receipt)
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                 dir_fd=dir_fd)
    try:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.geteuid()
                or stat.S_IMODE(before.st_mode) != 0o400 or before.st_nlink != 1
                or before.st_size != receipt.size_bytes):
            raise ArtifactAdmissionError("artifact object metadata mismatch")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(receipt.size_bytes + 1)
        after = os.fstat(fd)
        current = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        if (_signature(before) != _signature(after) or _signature(after) != _signature(current)
                or len(raw) != receipt.size_bytes or hashlib.sha256(raw).hexdigest() != receipt.sha256):
            raise ArtifactAdmissionError("artifact object content or identity mismatch")
        return raw
    finally:
        os.close(fd)


def read_admitted_bytes(dir_fd: int, receipt: ArtifactReceipt) -> bytes:
    """Return verified bytes, never a path for a later unchecked open."""
    try:
        _check_store(dir_fd)
        return _read_verified(dir_fd, receipt)
    except OSError as exc:
        raise ArtifactAdmissionError("artifact readback failed") from exc


def admit_artifact_bytes(dir_fd: int, raw: bytes, *, claimed_sha256: str) -> ArtifactReceipt:
    """Admit a bounded byte object, with no name or path supplied by its producer.

    The caller must have bounded the transport before allocating raw. A
    digest is content identity, not evidence authenticity. Publication is
    no-replace; a verified identical object is returned on retry. If syncing
    fails after linking, there may be an unreferenced complete object; no
    success is returned. Retry with the exact bytes and digest.
    """
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_ARTIFACT_BYTES:
        raise ArtifactAdmissionError("artifact byte bound")
    receipt = ArtifactReceipt(claimed_sha256, len(raw))
    name = _name(receipt)
    if hashlib.sha256(raw).hexdigest() != receipt.sha256:
        raise ArtifactAdmissionError("artifact digest mismatch")
    temporary = ".stage-" + secrets.token_hex(16)
    staged = False
    try:
        _check_store(dir_fd)
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                     0o600, dir_fd=dir_fd)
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
            os.link(temporary, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd, follow_symlinks=False)
        except FileExistsError:
            # No replacement, even if the existing object is invalid.
            pass
        finally:
            os.unlink(temporary, dir_fd=dir_fd)
            staged = False
        # Verify before returning; a transient concurrent stage hardlink
        # may cause a safe refusal, after which exact retry is appropriate.
        if _read_verified(dir_fd, receipt) != raw:
            raise ArtifactAdmissionError("existing artifact bytes differ")
        os.fsync(dir_fd)
        return receipt
    except OSError as exc:
        raise ArtifactAdmissionError("artifact publication failed; verify exact outcome before retry") from exc
    finally:
        if staged:
            primary = sys.exception()
            try:
                os.unlink(temporary, dir_fd=dir_fd)
            except FileNotFoundError:
                pass
            except OSError as exc:
                if primary is not None:
                    primary.add_note("artifact staging cleanup failed; inspect the protected store")
                else:
                    raise ArtifactAdmissionError("artifact staging cleanup failed") from exc
