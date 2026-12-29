"""Read-only integrity of registered fluid inputs, not complete import provenance.

The registry is the reference, not an authenticated import-time snapshot.
INCLUDE closure, lab interpretation, solver validation and acceptance are
explicitly outside this diagnostic.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import stat

from ..core.files import KINDS


def _signature(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def _observe(path):
    """Read an ordinary file once, never open a FIFO or follow a final symlink.

    Compare opened inode metadata before/after and pathname metadata after
    reading. This detects ordinary concurrent replacement/modification; it is
    not a filesystem snapshot or protection against adversarial concurrent IO.
    """
    try:
        p = Path(path)
        if not p.is_absolute():
            return None, None, "nonabsolute_registry_path"
        before = p.lstat()
        if not stat.S_ISREG(before.st_mode):
            return None, None, "source_not_regular_file"
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(p, flags)
        try:
            opened = os.fstat(fd)
            if not stat.S_ISREG(opened.st_mode) or _signature(opened) != _signature(before):
                return None, None, "source_changed_during_read"
            h, count = hashlib.sha256(), 0
            with os.fdopen(fd, "rb", closefd=False) as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
                    count += len(chunk)
            after = os.fstat(fd)
            if (_signature(opened) != _signature(after) or
                    _signature(after) != _signature(p.lstat()) or count != after.st_size):
                return None, None, "source_changed_during_read"
            return h.hexdigest(), count, None
        finally:
            os.close(fd)
    except FileNotFoundError:
        return None, None, "source_missing"
    except (OSError, ValueError, TypeError):
        return None, None, "source_unreadable"


def _capture(con, version_id):
    if type(version_id) is not int or version_id < 1:
        raise ValueError("fluid version ID must be a positive integer")
    own = not con.in_transaction
    if own:
        con.execute("BEGIN")
    try:
        header = con.execute(
            "SELECT id, fluid_model_id, version, origin, source_deck_file_id "
            "FROM fluid_model_versions WHERE id=?", (version_id,)).fetchone()
        if header is None:
            raise LookupError(f"fluid version {version_id} not found")
        header = dict(header)
        roles = {}
        if header["source_deck_file_id"] is not None:
            roles[header["source_deck_file_id"]] = ["source_deck"]
        for row in con.execute("SELECT file_id FROM fluid_version_sources WHERE version_id=? ORDER BY file_id",
                               (version_id,)):
            roles.setdefault(row["file_id"], []).append("linked_source")
        rows = []
        for fid, role in sorted(roles.items()):
            row = con.execute("SELECT id, path, kind, sha256, size_bytes FROM files WHERE id=?", (fid,)).fetchone()
            rows.append((fid, role, dict(row) if row is not None else None))
        if own:
            con.execute("COMMIT")
        return header, rows
    except BaseException:
        if own and con.in_transaction:
            con.execute("ROLLBACK")
        raise


def read_source_integrity(con, version_id: int) -> dict:
    """Capture registry relationships once, then compare actual local bytes.

    A caller's transaction remains open; no registration, repair, artifact
    writing, approval or automatic revalidation is done. Digests bind the
    observed file bytes, not the parse or derivation of any PVT property.
    """
    return _project(_capture(con, version_id))


def _project(captured):
    """Verify detached registry rows; no further database access."""
    header, rows = captured
    findings = []
    for fid, roles, row in rows:
        item = {"file_id": fid, "roles": roles, "kind": None, "registered_sha256": None,
                "registered_size_bytes": None, "observed_sha256": None, "observed_size_bytes": None}
        if row is None:
            result, reason = "fail", "registry_record_missing"
        else:
            item.update(kind=row["kind"] if isinstance(row["kind"], str) else None,
                        registered_sha256=row["sha256"] if isinstance(row["sha256"], str) else None,
                        registered_size_bytes=row["size_bytes"] if type(row["size_bytes"]) is int else None)
            valid_digest = isinstance(row["sha256"], str) and re.fullmatch(r"[a-f0-9]{64}", row["sha256"])
            valid_size = type(row["size_bytes"]) is int and row["size_bytes"] >= 0
            if row["kind"] not in KINDS or ("source_deck" in roles and row["kind"] != "deck"):
                result, reason = "fail", "invalid_registry_kind"
            elif not valid_digest or not valid_size:
                result, reason = "not_evaluated", "registry_digest_or_size_unavailable"
            else:
                observed, size, error = _observe(row["path"])
                item.update(observed_sha256=observed, observed_size_bytes=size)
                if error:
                    result, reason = ("fail" if error == "source_missing" else "not_evaluated"), error
                elif observed != row["sha256"] or size != row["size_bytes"]:
                    result, reason = "fail", "registered_content_mismatch"
                else:
                    result, reason = "pass", "registered_content_matches"
        findings.append({**item, "result": result, "reason": reason})
    missing_deck = header["origin"] == "imported" and header["source_deck_file_id"] is None
    states = {item["result"] for item in findings}
    if missing_deck or "fail" in states:
        result = "fail"
    elif not findings or "not_evaluated" in states or header["origin"] == "demo":
        result = "not_evaluated"
    else:
        result = "pass"
    return {
        "schema": "arsnt.fluid_registered_source_integrity.v1",
        "revision": header, "files": findings,
        "result": result, "imported_source_deck_missing": missing_deck,
        "scope": "registered_file_bytes_only",
        "not_evaluated": ["include_closure", "import_time_snapshot", "pvt_derivation",
                          "case_dependencies", "solver_validation", "engineering_acceptance"],
        "engineering_acceptance": "not_evaluated",
    }
