"""Transactional registration of exact *draft* fluid review receipts (#597).

Schema 27's existing file registry is the durable receipt store, not a
human decision record. No caller-supplied receipt or file path is registered.
The DB and file store are assumed Core-controlled. Currentness after capture,
approved policy coverage and authorization remain separate decision checks.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass, replace
import json
from pathlib import Path
import sqlite3

from ..contract import database_state
from ..core import db, files, models, qc_policy as qc
from ..core.config import Config
from ..validators.fluid_policy_preview import _bytes
from . import capture_lifecycle, review_store
from .review_inventory import FluidWorkspaceReview, read_workspace_fluid_review


AUTO_REVIEW_PREFIX = "auto-qc-v1:"


@dataclass(frozen=True)
class RegisteredReview:
    file_id: int
    receipt: review_store.ReviewReceipt


def _pinned(cfg: Config) -> Config:
    # Resolve once before opening the writer transaction or capturing evidence.
    # Later operations must not follow a retargeted workspace symlink.
    return replace(cfg, database=Path(cfg.database).resolve(), file_store=Path(cfg.file_store).resolve())


def _path(cfg, version_id, review_id):
    root = Path(cfg.file_store).resolve()
    if not root.is_dir():
        raise qc.PolicyError("fluid review file store does not exist")
    path = review_store._path(root, version_id, review_id)
    if path.resolve() != path:
        raise qc.PolicyError("noncanonical or symlinked fluid review bundle path")
    return path


def _note(receipt):
    return files.FLUID_REVIEW_RECEIPT_PREFIX + _bytes({
        "version_id": receipt.version_id, "review_id": receipt.review_id,
        "inventory_sha256": receipt.inventory_sha256,
    }).decode("ascii")


def _open(cfg, *, writable):
    state = database_state(cfg.database)
    if state["state"] != "current":
        raise qc.PolicyError(state["message"])
    mode = "rw" if writable else "ro"
    con = sqlite3.connect(Path(cfg.database).resolve().as_uri() + f"?mode={mode}",
                          uri=True, isolation_level=None, timeout=5)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    if not writable:
        con.execute("PRAGMA query_only = ON")
    return con


def _check_schema(con):
    if con.execute("PRAGMA user_version").fetchone()[0] != db.schema_version() or db.pending(con):
        raise qc.PolicyError("workspace schema changed; refresh review")


def _registered_row(con, path):
    rows = con.execute("SELECT id, kind, note, sha256, size_bytes FROM files WHERE path=? ORDER BY id",
                       (str(path),)).fetchall()
    if len(rows) > 1:
        raise qc.PolicyError("ambiguous fluid review bundle registration")
    return rows[0] if rows else None


def _verify(cfg, path, row, version_id, review_id):
    note = row["note"]
    if row["kind"] != "other_input" or not isinstance(note, str) or not note.startswith(files.FLUID_REVIEW_RECEIPT_PREFIX):
        raise qc.PolicyError("foreign fluid review bundle registration")
    try:
        identity = json.loads(note[len(files.FLUID_REVIEW_RECEIPT_PREFIX):])
        receipt = review_store.ReviewReceipt(version_id, review_id, identity["inventory_sha256"], row["sha256"])
        if note != _note(receipt):
            raise qc.PolicyError("fluid review registration identity mismatch")
        if type(row["size_bytes"]) is not int or row["size_bytes"] <= 0 or path.stat().st_size != row["size_bytes"]:
            raise qc.PolicyError("fluid review registration size mismatch")
    except qc.PolicyError:
        raise
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise qc.PolicyError("invalid or missing registered fluid review bundle") from exc
    # Check the registered digest against verified canonical bytes; no input
    # path or note-provided path is ever opened.
    review = review_store.load(Path(cfg.file_store).resolve(), receipt)
    return RegisteredReview(row["id"], receipt), review


def register_current(cfg, version_id: int, review_id: str,
                     expected_inventory_sha256: str) -> RegisteredReview:
    """Register one fresh, exact draft capture atomically with respect to DB writers.

    Failure may leave an unregistered immutable file; an identical fresh
    retry may register it. Never repair/delete a registered file or bless an
    arbitrary caller-supplied receipt.
    """
    qc._text(review_id, "review ID")
    if review_id.startswith(AUTO_REVIEW_PREFIX):
        raise qc.PolicyError("automatic QC review IDs are reserved for model submission")
    qc._sha(expected_inventory_sha256, "expected inventory digest")
    cfg = _pinned(cfg)
    path = _path(cfg, version_id, review_id)
    with closing(_open(cfg, writable=True)) as con, db.transaction(con):
        _check_schema(con)
        return _register_locked(cfg, con, path, version_id, review_id, expected_inventory_sha256)


def submission_review_id(version_id: int, report_id: int, submitted_at: str) -> str:
    qc._version(version_id, "fluid revision ID")
    qc._version(report_id, "QC report ID")
    qc._text(submitted_at, "submission time")
    return AUTO_REVIEW_PREFIX + capture_lifecycle.submission_key(version_id, report_id, submitted_at)


class SubmissionChanged(qc.PolicyError):
    """An automatic operation targeted a non-current or non-reviewable submission."""


def _check_submission(con, version_id, report_id, submitted_at):
    header = models.header(con, "fluid", version_id)
    if (header["status"] != "qc_ready" or header["qc_report_file_id"] != report_id
            or header["qc_ready_at"] != submitted_at):
        raise SubmissionChanged("fluid submission changed; automatic QC capture refused")
    return header


def record_submission_failure(cfg, version_id, report_id, submitted_at):
    """Best-effort failure record; never overwrite another submission or a receipt."""
    review_id = submission_review_id(version_id, report_id, submitted_at)
    cfg = _pinned(cfg)
    # Pure path construction: the file store itself might be the failed resource.
    path = review_store._path(cfg.file_store, version_id, review_id)
    with closing(_open(cfg, writable=True)) as con, db.transaction(con):
        _check_schema(con)
        try:
            _check_submission(con, version_id, report_id, submitted_at)
        except SubmissionChanged:
            return False
        if (capture_lifecycle.latest(con, version_id, report_id, submitted_at) == "captured"
                or _registered_row(con, path) is not None):
            return False
        capture_lifecycle.record(con, version_id, report_id, submitted_at, "failed")
        return True


def register_submission(cfg, version_id: int, report_id: int, submitted_at: str) -> RegisteredReview:
    """Routine QC, not engineer registration or acceptance; bind the exact submission."""
    review_id = submission_review_id(version_id, report_id, submitted_at)
    cfg = _pinned(cfg)
    path = _path(cfg, version_id, review_id)
    with closing(_open(cfg, writable=True)) as con, db.transaction(con):
        _check_schema(con)
        _check_submission(con, version_id, report_id, submitted_at)
        marker = capture_lifecycle.latest(con, version_id, report_id, submitted_at)
        if marker == "captured" and _registered_row(con, path) is None:
            raise qc.PolicyError("automatic QC receipt registration is missing; not repaired")
        models.check_qc_report(con, report_id)
        current = read_workspace_fluid_review(cfg, version_id, review_id)
        record = _register_locked(cfg, con, path, version_id, review_id, current.inventory.sha256)
        # Receipt registration and successful state are committed together.
        capture_lifecycle.record(con, version_id, report_id, submitted_at, "captured")
        return record


def _register_locked(cfg, con, path, version_id, review_id, expected_inventory_sha256):
    row = _registered_row(con, path)
    prior = None
    if row is not None:
        prior, _ = _verify(cfg, path, row, version_id, review_id)
        if prior.receipt.inventory_sha256 != expected_inventory_sha256:
            raise qc.PolicyError("different fluid review already registered for this identity")
    # Core captures through a separate read-only connection while this
    # BEGIN IMMEDIATE holds the database writer lock. No competing DB
    # source/registry update can occur between capture and registration.
    receipt = review_store.publish(cfg, version_id, review_id, expected_inventory_sha256)
    if _path(cfg, version_id, review_id) != path:
        raise qc.PolicyError("fluid review bundle path changed")
    review_store.load(Path(cfg.file_store).resolve(), receipt)
    if prior is not None:
        if prior.receipt != receipt:
            raise qc.PolicyError("different fluid review already registered for this identity")
        return prior
    cur = con.execute(
        "INSERT INTO files(path, sha256, kind, size_bytes, note) VALUES (?,?,?,?,?)",
        (str(path), receipt.file_sha256, "other_input", path.stat().st_size, _note(receipt)),
    )
    return RegisteredReview(cur.lastrowid, receipt)


def load_registered(cfg, version_id: int, review_id: str) -> tuple[RegisteredReview, FluidWorkspaceReview]:
    """Load a registered historical draft by identity; never discover or adopt orphans."""
    cfg = _pinned(cfg)
    path = _path(cfg, version_id, review_id)
    with closing(_open(cfg, writable=False)) as con:
        con.execute("BEGIN")
        _check_schema(con)
        record = _load_in_snapshot(cfg, con, path, version_id, review_id)
        con.execute("COMMIT")
    return record


def _load_in_snapshot(cfg, con, path, version_id, review_id):
    """Verify the exact registered bundle in a caller-owned read snapshot."""
    if not con.in_transaction:
        raise qc.PolicyError("registered review load requires a transaction")
    row = _registered_row(con, path)
    if row is None:
        raise qc.PolicyError("fluid review bundle is not registered")
    return _verify(cfg, path, row, version_id, review_id)
