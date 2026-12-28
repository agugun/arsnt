"""Read-only, declared Core–Studio fluid QC data transport (#467).

Use the existing file registry and report link conservatively. A registry
digest verifies bytes; it is not a persisted trusted QC-run binding.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import stat
from contextlib import closing
from pathlib import Path

from ..contract import database_state
from ..core import db
from ..validators import fluid_lab_match as lab
from ..validators import fluid_component_dependencies as components
from ..validators import fluid_qc_dataset as dataset


def _selection_metadata(con, header, qc_root: Path):
    """Capture candidate registry metadata in the same DB snapshot as PVT rows.

    Do not scan files or use the newest registration. The only candidate
    is the registered sibling of this revision's linked notebook report.
    Neither the report itself nor any path inside the payload is opened.
    """
    report_id = header["qc_report_file_id"]
    info = {
        "state": "unavailable", "reason": "no_linked_report", "report_file_id": report_id,
        "payload_file_id": None, "registered_sha256": None, "registered_size_bytes": None,
    }
    if report_id is None:
        return info, None
    if type(report_id) is not int or report_id < 1:
        info.update(state="refused", reason="invalid_report_registration", report_file_id=None)
        return info, None
    report = con.execute("SELECT path, kind FROM files WHERE id = ?", (report_id,)).fetchone()
    if report is None or report["kind"] != "qc_report" or not isinstance(report["path"], str):
        info.update(state="refused", reason="invalid_report_registration")
        return info, None
    report_path = Path(report["path"])
    if report_path.name != "fluid_qc.html":
        info["reason"] = "notebook_report_not_linked"
        return info, None
    # Registry paths are resolved at registration. Restrict to a single
    # version folder under the configured QC root; old-layout paths work
    # without a name-based lookup. Reject path traversal before file I/O.
    if not report_path.is_absolute() or report_path.parent.parent != qc_root:
        info.update(state="refused", reason="outside_qc_root")
        return info, None
    path = report_path.parent / "payload.json"
    candidates = con.execute(
        "SELECT id, kind, note, sha256, size_bytes FROM files WHERE path = ? ORDER BY id",
        (str(path),),
    ).fetchall()
    if not candidates:
        info["reason"] = "payload_unregistered"
        return info, None
    if len(candidates) != 1:
        info.update(state="refused", reason="ambiguous_payload_registration")
        return info, None
    record = candidates[0]
    if (record["kind"] != "qc_report"
            or record["note"] != f"QC payload, fluid version {header['id']}"):
        info.update(state="refused", reason="payload_registration_not_for_revision")
        return info, None
    info["payload_file_id"] = record["id"]
    digest, size = record["sha256"], record["size_bytes"]
    if (not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)
            or type(size) is not int or size < 1):
        info.update(state="refused", reason="invalid_payload_registration")
        return info, None
    info.update(registered_sha256=digest, registered_size_bytes=size)
    return info, path


def _verified_payload(info, path: Path):
    """Read exactly one recorded artifact, verify the same bytes we evaluate.

    Do not follow symlinked QC paths. On platforms supporting it, open with
    O_NOFOLLOW and O_NONBLOCK, then confirm a regular file. Limit the read
    to the registered size plus one byte, so a growing file is refused.
    """
    try:
        if path.resolve() != path:
            info.update(state="refused", reason="symlink_or_noncanonical_payload_path")
            return None
        # Refuse nonregular files before opening (and recheck the actual
        # descriptor). lstat also refuses a symlink at the artifact itself.
        if not stat.S_ISREG(path.lstat().st_mode):
            info.update(state="refused", reason="payload_not_regular_file")
            return None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(path, flags), "rb") as handle:
            st = os.fstat(handle.fileno())
            if not stat.S_ISREG(st.st_mode):
                info.update(state="refused", reason="payload_not_regular_file")
                return None
            size = info["registered_size_bytes"]
            if st.st_size != size:
                info.update(state="refused", reason="payload_size_mismatch")
                return None
            raw = handle.read(size + 1)
    except FileNotFoundError:
        info.update(state="unavailable", reason="payload_missing")
        return None
    except (OSError, RuntimeError, ValueError, OverflowError):
        info.update(state="refused", reason="payload_unreadable")
        return None
    if len(raw) != size:
        info.update(state="refused", reason="payload_size_mismatch")
        return None
    if hashlib.sha256(raw).hexdigest() != info["registered_sha256"]:
        info.update(state="refused", reason="payload_hash_mismatch")
        return None
    return raw


def _lab_match(version_id, info, path):
    raw = _verified_payload(info, path) if path is not None else None
    if raw is not None:
        try:
            match = lab.evaluate_lab_matches(version_id, raw)
        except (ValueError, TypeError, OverflowError, RecursionError):
            # Optional captured evidence failed: keep the valid stored QC
            # data, but never claim the rejected artifact is usable.
            info.update(state="refused", reason="payload_invalid_for_revision")
        else:
            info.update(state="verified", reason="registered_bytes_match")
            return match
    return lab.evaluate_lab_matches(version_id, None)


def read_workspace_fluid_qc_data(cfg, version_id: int, *, include_component_dependencies=False) -> dict:
    """Only read a current workspace and one exact fluid revision.

    Row and registry reads share a SQLite snapshot. File bytes are checked
    against detached registry metadata after releasing the DB read lock.
    This is not a freshness or acceptance assertion.
    """
    if type(version_id) is not int or version_id < 1:
        raise ValueError("fluid version ID must be a positive integer")
    state = database_state(cfg.database)
    if state["state"] != "current":
        raise ValueError(state["message"])
    qc_root = cfg.file_store.resolve() / "qc"
    with closing(sqlite3.connect(cfg.database.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only = ON")
        con.execute("BEGIN")
        # Recheck in the snapshot: may have changed since database_state().
        if con.execute("PRAGMA user_version").fetchone()[0] != db.schema_version() or db.pending(con):
            raise ValueError("Workspace schema changed; run arsnt contract --json and refresh.")
        captured = _capture_workspace_source(con, version_id, qc_root,
                                             include_component_dependencies=include_component_dependencies)
        con.execute("COMMIT")
    return _build_captured_data(version_id, captured)


def _capture_workspace_source(con, version_id, qc_root, *, include_component_dependencies=True):
    """Detach source rows and artifact metadata in the caller's read snapshot."""
    if not con.in_transaction:
        raise ValueError("fluid source capture requires a transaction")
    header, tables = dataset._capture_stored_source(con, version_id)
    info, path = _selection_metadata(con, header, qc_root)
    dependencies = components.capture(con, version_id) if include_component_dependencies else None
    return header, tables, info, path, dependencies


def _build_captured_data(version_id, captured):
    """Verify captured artifact bytes and project without further DB reads."""
    header, tables, info, path, dependencies = captured
    # No further reads of mutable registry/table metadata.
    match = _lab_match(version_id, info, path)
    result = dataset._build(header, tables, match)
    result["laboratory_matching"]["artifact_selection"] = info
    if info["state"] == "verified":
        result["laboratory_matching"]["artifact_trust"] = "registry_bytes_verified"
    if dependencies is not None:
        result["component_dependencies"] = components.project(dependencies)
    return result
