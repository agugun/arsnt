"""Unexposed one-shot data ingress for the fixed bound fluid draft operation.

A protected supervisor must select the already-open DB, store descriptor,
workspace and independently retained binding. This module does not launch
a process, authenticate a caller, or grant an OS identity.
"""
from __future__ import annotations

from typing import BinaryIO

from .artifact_admission import MAX_ARTIFACT_BYTES, admit_artifact_bytes
from .bound_fluid_draft import persist_bound_fluid_draft
from .draft_generation_binding import (
    GenerationArtifactBinding, GenerationBindingError, verify_generation_artifact,
)


def read_bounded_artifact_stream(stream: BinaryIO) -> bytes:
    """Read one bounded EOF-terminated worker stream; supervisor owns deadline."""
    # Read to EOF even if a stream returns short chunks. Never allocate
    # beyond the ingress bound plus a sentinel byte in the buffer, and reject nonblocking/invalid
    # reads. No operation, paths, settings, or identity from input.
    data = bytearray()
    while len(data) <= MAX_ARTIFACT_BYTES:
        limit = min(65536, MAX_ARTIFACT_BYTES + 1 - len(data))
        chunk = stream.read(limit)
        if type(chunk) is not bytes or len(chunk) > limit:
            raise GenerationBindingError("invalid artifact stream")
        if not chunk:
            break
        data.extend(chunk)
    if not 1 <= len(data) <= MAX_ARTIFACT_BYTES:
        raise GenerationBindingError("artifact byte bound")
    return bytes(data)


def invoke_bound_fluid_once(con, store_fd: int, expected: GenerationArtifactBinding,
                            stream: BinaryIO, *, workspace_sha256: str) -> dict:
    """Consume one bounded EOF-terminated byte stream and return a small receipt.

    The supervisor must enforce a deadline and close the pipe; a blocking
    read has no internal timeout. A lost response is not proof of rollback.
    Retry only with the identical independently retained binding and bytes.
    """
    if type(expected) is not GenerationArtifactBinding:
        raise GenerationBindingError("invalid retained binding")
    raw = read_bounded_artifact_stream(stream)
    verified = verify_generation_artifact(expected, expected.context, raw)
    if type(workspace_sha256) is not str or workspace_sha256 != expected.context.workspace_sha256:
        raise GenerationBindingError("wrong protected workspace")
    admit_artifact_bytes(store_fd, verified, claimed_sha256=expected.artifact_sha256)
    outcome = persist_bound_fluid_draft(con, store_fd, expected, workspace_sha256=workspace_sha256)
    return {
        "result": "recorded_draft",
        "version_id": outcome["recorded_draft"]["version_id"],
        "replayed": outcome["replayed"],
        "acceptance_enabled": False,
    }
