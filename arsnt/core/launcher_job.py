"""Fixed internal launcher job context: trusted control plane, not worker data.

Requires an independently protected supervisor and installed workspace
selection. Canonical encoding/digest are identities, not authorization.
No public route, privilege transition, arbitrary command or path selection.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import BinaryIO

from .artifact_admission import ArtifactReceipt, MAX_ARTIFACT_BYTES, read_admitted_bytes
from .draft_generation_binding import DraftGenerationContext, GenerationBindingError, _validate_context
from .prepared_fluid_generation import (
    load_prepared_fluid_context, prepare_fluid_generation, submit_prepared_fluid_once,
)

MAX_JOB_BYTES = 4096
_SCHEMA = "arsnt.fluid-launcher-job.v1"


@dataclass(frozen=True, slots=True)
class LauncherJobContext:
    workspace_sha256: str
    generation_id: str
    model_name: str
    input_sha256: str
    input_size_bytes: int


def _validate(job: LauncherJobContext):
    if type(job) is not LauncherJobContext:
        raise GenerationBindingError("invalid launcher job context")
    _validate_context(DraftGenerationContext(
        job.workspace_sha256, job.generation_id, job.model_name, job.input_sha256, None, None))
    if type(job.input_size_bytes) is not int or not 1 <= job.input_size_bytes <= MAX_ARTIFACT_BYTES:
        raise GenerationBindingError("invalid launcher input byte bound")


def encode_launcher_job(job: LauncherJobContext) -> bytes:
    _validate(job)
    raw = json.dumps({
        "schema": _SCHEMA, "workspace_sha256": job.workspace_sha256,
        "generation_id": job.generation_id, "model_name": job.model_name,
        "input_sha256": job.input_sha256, "input_size_bytes": job.input_size_bytes,
    }, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    if len(raw) > MAX_JOB_BYTES:
        raise GenerationBindingError("launcher job byte bound")
    return raw


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise GenerationBindingError("duplicate launcher job key")
        result[key] = value
    return result


def decode_launcher_job(raw: bytes) -> LauncherJobContext:
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_JOB_BYTES:
        raise GenerationBindingError("launcher job byte bound")
    try:
        data = json.loads(raw.decode("ascii"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise GenerationBindingError("invalid launcher job JSON") from exc
    if (type(data) is not dict or set(data) != {
            "schema", "workspace_sha256", "generation_id", "model_name", "input_sha256", "input_size_bytes"}
            or data["schema"] != _SCHEMA):
        raise GenerationBindingError("invalid launcher job envelope")
    job = LauncherJobContext(data["workspace_sha256"], data["generation_id"], data["model_name"],
                             data["input_sha256"], data["input_size_bytes"])
    if encode_launcher_job(job) != raw:
        raise GenerationBindingError("noncanonical launcher job")
    return job


def create_launcher_job(store_fd: int, input_receipt: ArtifactReceipt, *, workspace_sha256: str,
                        generation_id: str, model_name: str) -> bytes:
    """Supervisor-selected input receipt, independently retained generation ID.

    Caller must already have selected/admitted the exact intended input via
    a trusted channel; receipt/digest alone do not prove input provenance.
    This does not reserve a generation or select a workspace.
    """
    raw = read_admitted_bytes(store_fd, input_receipt)
    job = LauncherJobContext(workspace_sha256, generation_id, model_name,
                             hashlib.sha256(raw).hexdigest(), len(raw))
    return encode_launcher_job(job)


def _checked_job(trusted_job: bytes, installed_workspace_sha256: str) -> LauncherJobContext:
    job = decode_launcher_job(trusted_job)
    if type(installed_workspace_sha256) is not str or installed_workspace_sha256 != job.workspace_sha256:
        raise GenerationBindingError("wrong installed workspace")
    return job


def _input(store_fd, job):
    # Digest and size are checked against actual readback, not claimed input.
    return read_admitted_bytes(store_fd, ArtifactReceipt(job.input_sha256, job.input_size_bytes))


def prepare_launcher_job(con, store_fd: int, trusted_job: bytes, *,
                         installed_workspace_sha256: str) -> bytes:
    """Fixed prepare operation; return verified exact input to trusted supervisor.

    Context is received separately from every worker pipe. Preparation must
    commit before supervisor dispatches computation. Identical retry reuses
    the original snapshot; it never silently refreshes a stale preparation.
    """
    job = _checked_job(trusted_job, installed_workspace_sha256)
    raw = _input(store_fd, job)
    prepare_fluid_generation(con, workspace_sha256=job.workspace_sha256, generation_id=job.generation_id,
                             model_name=job.model_name, input_sha256=job.input_sha256)
    return raw


def submit_launcher_job(con, store_fd: int, trusted_job: bytes, output: BinaryIO, *,
                        installed_workspace_sha256: str) -> dict:
    """Fixed submit operation; verify retained context before reading output.

    Never prepare a new generation on submit. The independently selected
    job context and input bytes are not taken from modeler stdout. Keep the
    input object available even for exact retry. Existing guarded intake
    verifies output bounds, seal, latest snapshot, and durable outcome.
    """
    job = _checked_job(trusted_job, installed_workspace_sha256)
    context = load_prepared_fluid_context(con, workspace_sha256=job.workspace_sha256,
                                          generation_id=job.generation_id)
    if (context.model_name, context.input_sha256) != (job.model_name, job.input_sha256):
        raise GenerationBindingError("launcher job differs from retained preparation")
    _input(store_fd, job)
    return submit_prepared_fluid_once(con, store_fd, output, workspace_sha256=job.workspace_sha256,
                                      generation_id=job.generation_id)
