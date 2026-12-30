"""Internal bound fluid draft transaction. No public dispatch or authority."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json

from . import db, models
from .artifact_admission import ArtifactReceipt, read_admitted_bytes
from .draft_generation_binding import (
    GenerationArtifactBinding, GenerationBindingError, verify_generation_artifact,
)

# Snapshot limits are deliberately separate from the 4 MiB worker output limit.
_MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024
_MAX_SNAPSHOT_ROWS = 100_000
_TABLE_ORDER = {
    "pvto": "pvtnum,rs,pressure", "pvdo": "pvtnum,pressure",
    "pvdg": "pvtnum,pressure", "pvtg": "pvtnum,pressure,rv",
    "pvtw": "pvtnum", "density": "pvtnum",
    "rsvd": "eqlnum,depth", "pbvd": "eqlnum,depth",
    "fluid_version_sources": "file_id",
}


def _encode(value) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("ascii")


def _snapshot_locked(con, model_name: str) -> tuple[int | None, str | None]:
    """Hash the actual DB model, latest version, child rows and source links.

    Called under the same writer lock as creation, or a separate owned
    transaction when Core prepares a generation. Not a file-content digest.
    """
    if not con.in_transaction:
        raise RuntimeError("snapshot requires an owned transaction")
    model = con.execute("SELECT * FROM fluid_models WHERE name=?", (model_name,)).fetchone()
    if model is None:
        return None, None
    version = con.execute(
        "SELECT * FROM fluid_model_versions WHERE fluid_model_id=? ORDER BY version DESC LIMIT 1",
        (model["id"],)).fetchone()
    if version is None:
        raise GenerationBindingError("model has no latest revision")
    h = hashlib.sha256(b"arsnt.fluid-latest-db-snapshot.v1\x00")
    total = count = 0

    def add(table, row):
        nonlocal total, count
        try:
            part = _encode([table, dict(row)]) + b"\n"
        except (TypeError, ValueError) as exc:
            raise GenerationBindingError("unsupported stored snapshot value") from exc
        total += len(part)
        count += 1
        if total > _MAX_SNAPSHOT_BYTES or count > _MAX_SNAPSHOT_ROWS:
            raise GenerationBindingError("latest snapshot exceeds bounds")
        h.update(part)

    add("fluid_models", model)
    add("fluid_model_versions", version)
    for table, order in _TABLE_ORDER.items():
        for row in con.execute(f"SELECT * FROM {table} WHERE version_id=? ORDER BY {order}",
                               (version["id"],)):
            add(table, row)
    return version["id"], h.hexdigest()


def capture_latest_snapshot(con, model_name: str) -> tuple[int | None, str | None]:
    """Core preparation helper; the result must be rechecked at commit."""
    with db.transaction(con):
        return _snapshot_locked(con, model_name)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise GenerationBindingError("duplicate artifact JSON key")
        result[key] = value
    return result


def _reject_constant(value):
    raise GenerationBindingError("nonfinite artifact JSON number")


def _decode(raw: bytes) -> tuple[dict, dict]:
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                          parse_constant=_reject_constant)
    except (ValueError, RecursionError) as exc:
        raise GenerationBindingError("invalid fluid draft artifact JSON") from exc
    if (type(data) is not dict or set(data) != {"schema", "header", "tables"}
            or data["schema"] != "arsnt.fluid-draft.v1"
            or type(data["header"]) is not dict or type(data["tables"]) is not dict):
        raise GenerationBindingError("unsupported fluid draft artifact envelope")
    return data["header"], data["tables"]


def persist_bound_fluid_draft(con, store_fd: int, expected: GenerationArtifactBinding, *,
                              workspace_sha256: str) -> dict:
    """Consume only admitted bytes and append an atomic historical receipt.

    The launcher must independently select the workspace, store and database,
    and retain expected (not accept it from a producer). No authentication,
    source provenance, single-UID protection or engineering acceptance here.
    Exact replay reports the original creation outcome, not current status.
    """
    if type(expected) is not GenerationArtifactBinding:
        raise GenerationBindingError("invalid retained binding")
    with db.transaction(con):
        raw = read_admitted_bytes(store_fd, ArtifactReceipt(expected.artifact_sha256, expected.size_bytes))
        # First verify the binding itself, even on a replay.
        raw = verify_generation_artifact(expected, expected.context, raw)
        ctx = expected.context
        if type(workspace_sha256) is not str or workspace_sha256 != ctx.workspace_sha256:
            raise GenerationBindingError("wrong protected workspace")
        previous = con.execute(
            "SELECT * FROM fluid_generation_outcomes WHERE generation_id=?",
            (ctx.generation_id,)).fetchone()
        if previous is not None:
            if (previous["workspace_sha256"] != workspace_sha256
                    or previous["binding_sha256"] != expected.binding_sha256):
                raise GenerationBindingError("generation ID already used by a different binding")
            result = json.loads(previous["result_json"])
            if result["version_id"] != previous["version_id"]:
                raise GenerationBindingError("inconsistent retained generation outcome")
            return {"recorded_draft": result, "replayed": True}

        latest, snapshot = _snapshot_locked(con, ctx.model_name)
        current = replace(ctx, expected_latest_version_id=latest,
                          expected_latest_snapshot_sha256=snapshot)
        header, tables = _decode(verify_generation_artifact(expected, current, raw))
        result = models._create_validated_fluid_draft_locked(
            con, ctx.model_name, header, tables, expected_latest_version_id=latest)
        recorded_json = _encode(result).decode("ascii")
        con.execute(
            "INSERT INTO fluid_generation_outcomes "
            "(generation_id,workspace_sha256,binding_sha256,version_id,result_json) VALUES (?,?,?,?,?)",
            (ctx.generation_id, workspace_sha256, expected.binding_sha256, result["version_id"],
             recorded_json))
        return {"recorded_draft": json.loads(recorded_json), "replayed": False}
