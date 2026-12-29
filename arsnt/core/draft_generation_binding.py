"""Internal, pure artifact-to-draft-generation binding (not an authority).

Only protected Core code may select the context and retain the expected
binding. Consume bytes from verified admission; never use a request's
self-asserted binding as evidence. No database or dispatch integration.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re

# Keep aligned with bounded artifact admission; no dependency on its branch.
_MAX_BYTES = 4 * 1024 * 1024
_SHA256 = re.compile(r"[0-9a-f]{64}")
_GENERATION = re.compile(r"[0-9a-f]{32}")
_DOMAIN = b"arsnt.fluid-draft-generation-artifact.v1\x00"


class GenerationBindingError(ValueError):
    """A context, binding or artifact does not meet the internal contract."""


@dataclass(frozen=True, slots=True)
class DraftGenerationContext:
    workspace_sha256: str
    generation_id: str
    model_name: str
    input_sha256: str
    expected_latest_version_id: int | None
    expected_latest_snapshot_sha256: str | None


@dataclass(frozen=True, slots=True)
class GenerationArtifactBinding:
    context: DraftGenerationContext
    artifact_sha256: str
    size_bytes: int
    binding_sha256: str


def _digest(value: str) -> bool:
    return type(value) is str and _SHA256.fullmatch(value) is not None


def _validate_context(context: DraftGenerationContext) -> None:
    if type(context) is not DraftGenerationContext:
        raise GenerationBindingError("invalid generation context")
    if not _digest(context.workspace_sha256) or not _digest(context.input_sha256):
        raise GenerationBindingError("invalid workspace or input digest")
    if type(context.generation_id) is not str or not _GENERATION.fullmatch(context.generation_id):
        raise GenerationBindingError("invalid generation ID")
    name = context.model_name
    if (type(name) is not str or not 1 <= len(name) <= 256 or not name.strip()
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in name)):
        raise GenerationBindingError("invalid model name")
    try:
        if len(name.encode("utf-8")) > 256:
            raise GenerationBindingError("model name byte bound")
    except UnicodeEncodeError as exc:
        raise GenerationBindingError("invalid model name encoding") from exc
    version = context.expected_latest_version_id
    snapshot = context.expected_latest_snapshot_sha256
    if version is None:
        if snapshot is not None:
            raise GenerationBindingError("absent revision must have absent snapshot")
    elif type(version) is not int or not 1 <= version < 1 << 63 or not _digest(snapshot):
        raise GenerationBindingError("existing revision requires exact snapshot digest")


def _binding_digest(context: DraftGenerationContext, digest: str, size: int) -> str:
    # Fixed schema, strings/integers/null only, sorted ASCII JSON, no
    # normalization of the exact model name. Versioned domain separation.
    data = {
        "artifact_sha256": digest,
        "size_bytes": size,
        "workspace_sha256": context.workspace_sha256,
        "generation_id": context.generation_id,
        "model_name": context.model_name,
        "input_sha256": context.input_sha256,
        "expected_latest_version_id": context.expected_latest_version_id,
        "expected_latest_snapshot_sha256": context.expected_latest_snapshot_sha256,
    }
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return hashlib.sha256(_DOMAIN + encoded).hexdigest()


def bind_generation_artifact(context: DraftGenerationContext, raw: bytes) -> GenerationArtifactBinding:
    """Bind exact bytes to Core-selected context; does not admit or validate them.

    The protected caller establishes and retains this record after verified
    readback. The workspace/input/snapshot digests are independently selected,
    not supplied by a producer. They do not by themselves prove provenance.
    """
    _validate_context(context)
    if type(raw) is not bytes or not 1 <= len(raw) <= _MAX_BYTES:
        raise GenerationBindingError("artifact byte bound")
    digest = hashlib.sha256(raw).hexdigest()
    return GenerationArtifactBinding(context, digest, len(raw), _binding_digest(context, digest, len(raw)))


def verify_generation_artifact(
    expected: GenerationArtifactBinding, current: DraftGenerationContext, raw: bytes
) -> bytes:
    """Check independently retained binding against current context and bytes.

    Returns the exact immutable bytes for downstream consumption, not a
    filesystem path. Core must establish current context (including the
    revision snapshot) inside the eventual owned writer transaction.
    """
    if type(expected) is not GenerationArtifactBinding:
        raise GenerationBindingError("invalid retained artifact binding")
    _validate_context(expected.context)
    if (not _digest(expected.artifact_sha256) or not _digest(expected.binding_sha256)
            or type(expected.size_bytes) is not int or not 1 <= expected.size_bytes <= _MAX_BYTES):
        raise GenerationBindingError("invalid retained artifact identity")
    _validate_context(current)
    if expected.context != current:
        raise GenerationBindingError("stale or mismatched generation context")
    actual = bind_generation_artifact(current, raw)
    if actual != expected:
        raise GenerationBindingError("artifact or binding identity mismatch")
    return raw
