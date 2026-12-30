"""Internal Core-owned preparation and one-time artifact sealing for a launcher.

Requires an independently selected protected workspace, DB and store. These
records do not authenticate a caller or prove that a worker used the inputs.
"""
from __future__ import annotations

from dataclasses import replace
from typing import BinaryIO

from . import db
from .artifact_admission import ArtifactReceipt, read_admitted_bytes
from .bound_fluid_draft import _snapshot_locked
from .draft_generation_binding import (
    DraftGenerationContext, GenerationArtifactBinding, GenerationBindingError,
    _validate_context, bind_generation_artifact, verify_generation_artifact,
)
from .fixed_fluid_invocation import invoke_bound_fluid_once


def _row(con, generation_id):
    return con.execute("SELECT * FROM fluid_generation_preparations WHERE generation_id=?",
                       (generation_id,)).fetchone()


def _context(row):
    ctx = DraftGenerationContext(
        row["workspace_sha256"], row["generation_id"], row["model_name"], row["input_sha256"],
        row["expected_latest_version_id"], row["expected_latest_snapshot_sha256"])
    _validate_context(ctx)
    return ctx


def _require(con, generation_id, workspace_sha256):
    # No caller-controlled SQL type coercion, path resolution or workspace selection.
    if type(generation_id) is not str or type(workspace_sha256) is not str:
        raise GenerationBindingError("invalid protected generation selector")
    row = _row(con, generation_id)
    if row is None:
        raise GenerationBindingError("generation not prepared")
    ctx = _context(row)
    if ctx.workspace_sha256 != workspace_sha256 or ctx.generation_id != generation_id:
        raise GenerationBindingError("wrong protected workspace or generation")
    return row, ctx


def _outcome_exists(con, generation_id):
    return con.execute("SELECT 1 FROM fluid_generation_outcomes WHERE generation_id=?",
                       (generation_id,)).fetchone() is not None


def prepare_fluid_generation(con, *, workspace_sha256: str, generation_id: str,
                             model_name: str, input_sha256: str) -> DraftGenerationContext:
    """Core reserves a trusted context BEFORE dispatching untrusted computation.

    The supervisor creates a fresh generation ID and independently establishes
    the input digest. An identical retry returns the original snapshot, never
    silently re-bases it. No worker output is needed to prepare.
    """
    proposed = DraftGenerationContext(workspace_sha256, generation_id, model_name, input_sha256, None, None)
    _validate_context(proposed)
    with db.transaction(con):
        row = _row(con, generation_id)
        if row is not None:
            ctx = _context(row)
            if replace(ctx, expected_latest_version_id=None,
                       expected_latest_snapshot_sha256=None) != proposed:
                raise GenerationBindingError("generation ID already prepared for different context")
            return ctx
        if _outcome_exists(con, generation_id):
            raise GenerationBindingError("generation ID already has an unprepared outcome")
        latest, snapshot = _snapshot_locked(con, model_name)
        ctx = replace(proposed, expected_latest_version_id=latest,
                      expected_latest_snapshot_sha256=snapshot)
        _validate_context(ctx)
        con.execute(
            "INSERT INTO fluid_generation_preparations "
            "(generation_id,workspace_sha256,model_name,input_sha256,"
            "expected_latest_version_id,expected_latest_snapshot_sha256) VALUES (?,?,?,?,?,?)",
            (generation_id, workspace_sha256, model_name, input_sha256, latest, snapshot))
        return ctx


def _sealed(row, ctx):
    if row["binding_sha256"] is None:
        raise GenerationBindingError("generation is not sealed")
    return GenerationArtifactBinding(ctx, row["artifact_sha256"], row["size_bytes"], row["binding_sha256"])


def seal_fluid_generation(con, store_fd: int, receipt: ArtifactReceipt, *,
                          workspace_sha256: str, generation_id: str) -> GenerationArtifactBinding:
    """Bind a single verified admitted output to the prepared generation.

    Core selection of generation/receipt is required; the content digest
    identifies bytes only. Identical seal retry is allowed; no replacement.
    No draft write or engineering validation occurs here.
    """
    with db.transaction(con):
        row, ctx = _require(con, generation_id, workspace_sha256)
        raw = read_admitted_bytes(store_fd, receipt)
        actual = bind_generation_artifact(ctx, raw)
        if row["binding_sha256"] is not None:
            expected = _sealed(row, ctx)
            verify_generation_artifact(expected, ctx, raw)
            return expected
        if _outcome_exists(con, generation_id):
            raise GenerationBindingError("unsealed generation already has an outcome")
        latest, snapshot = _snapshot_locked(con, ctx.model_name)
        if (latest, snapshot) != (ctx.expected_latest_version_id, ctx.expected_latest_snapshot_sha256):
            raise GenerationBindingError("stale generation preparation")
        con.execute(
            "UPDATE fluid_generation_preparations SET artifact_sha256=?,size_bytes=?,binding_sha256=? "
            "WHERE generation_id=?",
            (actual.artifact_sha256, actual.size_bytes, actual.binding_sha256, generation_id))
        return actual


def load_sealed_fluid_generation(con, store_fd: int, *, workspace_sha256: str,
                                 generation_id: str) -> GenerationArtifactBinding:
    """Get the independently retained binding and verify its actual bytes."""
    with db.transaction(con):
        row, ctx = _require(con, generation_id, workspace_sha256)
        expected = _sealed(row, ctx)
        raw = read_admitted_bytes(store_fd, ArtifactReceipt(expected.artifact_sha256, expected.size_bytes))
        verify_generation_artifact(expected, ctx, raw)
        return expected


def invoke_prepared_fluid_once(con, store_fd: int, stream: BinaryIO, *,
                               workspace_sha256: str, generation_id: str) -> dict:
    """Supervisor selects the retained context, stream contains only artifact bytes.

    No model, workspace, generation, expected digest or path comes from the
    stream. Unknown outcome: repeat only the identical sealed generation.
    """
    expected = load_sealed_fluid_generation(con, store_fd, workspace_sha256=workspace_sha256,
                                            generation_id=generation_id)
    return invoke_bound_fluid_once(con, store_fd, expected, stream, workspace_sha256=workspace_sha256)
