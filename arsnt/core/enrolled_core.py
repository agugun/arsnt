"""Fixed internal enrolled Core operations; not a dispatcher or authority.

Only the trusted bootstrap constructs settings and provides the separately
retained job. Worker output supplies bytes, never workspace selection.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import sqlite3
from typing import BinaryIO

from . import db
from .deployment_layout import (
    DeploymentLayoutError, audit_enrolled_workspace,
    _parts, _root_directory, _verify_workspace, _open_dir_at, _regular,
)
from .launcher_job import decode_launcher_job, prepare_launcher_job, submit_launcher_job
from .draft_generation_binding import GenerationBindingError


@dataclass(frozen=True, slots=True)
class EnrolledCoreSettings:
    """Independently provisioned owner settings, not request data."""
    expected_manifest_sha256: str
    bundle_path: str
    interpreter_path: str
    workspace_path: str
    core_uid: int
    core_gid: int
    modeler_uid: int


def _preflight(settings, trusted_job):
    if type(settings) is not EnrolledCoreSettings:
        raise DeploymentLayoutError("invalid trusted Core settings")
    measured = audit_enrolled_workspace(
        expected_manifest_sha256=settings.expected_manifest_sha256,
        bundle_path=settings.bundle_path, interpreter_path=settings.interpreter_path,
        workspace_path=settings.workspace_path, core_uid=settings.core_uid,
        core_gid=settings.core_gid, modeler_uid=settings.modeler_uid)
    workspace = measured["workspace_sha256"]
    if decode_launcher_job(trusted_job).workspace_sha256 != workspace:
        raise GenerationBindingError("job differs from installed workspace")
    return workspace


def _db_inode(fd, uid, gid):
    st = os.stat("model.db", dir_fd=fd, follow_symlinks=False)
    _regular(st, uid, gid, private=True)
    if not st.st_size:
        raise DeploymentLayoutError("empty database")
    return st.st_dev, st.st_ino


@contextmanager
def _open_fixed_resources(settings):
    """Recheck private layout; open only existing current-schema model.db.

    SQLite resolves its path internally; metadata checks are not SQLite FD
    attestation. Root-managed ancestors and the Core account must be trusted
    throughout the operation. No other writable workspace selector exists.
    """
    uid, gid = settings.core_uid, settings.core_gid
    parts = _parts(settings.workspace_path, absolute=True)
    with _root_directory(parts, core_identity=(uid, gid)) as fd:
        _verify_workspace(fd, uid, gid)
        before = _db_inode(fd, uid, gid)
        with _open_dir_at(fd, "store", uid, gid, private=True) as store_fd:
            # Canonical owner-selected path only. mode=rw forbids SQLite
            # silently creating a database if it disappears after preflight.
            uri = (Path(settings.workspace_path) / "model.db").as_uri() + "?mode=rw"
            con = sqlite3.connect(uri, uri=True, isolation_level=None)
            try:
                if _db_inode(fd, uid, gid) != before:
                    raise DeploymentLayoutError("database identity changed during open")
                con.row_factory = sqlite3.Row
                con.execute("PRAGMA foreign_keys = ON")
                con.execute("PRAGMA busy_timeout = 5000")
                if (con.execute("PRAGMA user_version").fetchone()[0] != db.schema_version()
                        or db.pending(con)):
                    raise DeploymentLayoutError("enrolled database requires current schema")
                yield con, store_fd
            finally:
                con.close()


def prepare_enrolled_job(settings: EnrolledCoreSettings, trusted_job: bytes) -> bytes:
    """Re-audit and prepare only in the independently enrolled workspace."""
    workspace = _preflight(settings, trusted_job)
    with _open_fixed_resources(settings) as (con, store_fd):
        return prepare_launcher_job(con, store_fd, trusted_job,
                                    installed_workspace_sha256=workspace)


def submit_enrolled_job(settings: EnrolledCoreSettings, trusted_job: bytes,
                        output: BinaryIO) -> dict:
    """Re-audit and submit bounded output only to the enrolled workspace."""
    workspace = _preflight(settings, trusted_job)
    with _open_fixed_resources(settings) as (con, store_fd):
        return submit_launcher_job(con, store_fd, trusted_job, output,
                                   installed_workspace_sha256=workspace)
