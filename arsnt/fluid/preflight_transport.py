"""Versioned read-only fluid acceptance diagnostic transport (#604)."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from typing import TYPE_CHECKING

from ..core import qc_policy as qc
if TYPE_CHECKING:
    from .warning_intents import WarningIntent

REQUEST_SCHEMA = "arsnt.fluid_preflight_request"
RESPONSE_SCHEMA = "arsnt.fluid_preflight"
SCHEMA_VERSION = 1
ARGS = "--request-stdin --json"
MAX_REQUEST_BYTES = 256 * 1024
MAX_INTENTS = 512
FIELDS = ("schema", "version_id", "review_id", "revision_sha256", "inventory_sha256",
          "receipt", "source_check", "intent_batch_sha256", "bound_intents", "legacy",
          "blockers", "engineering_acceptance", "acceptance_enabled")


@dataclass(frozen=True)
class PreflightRequest:
    version_id: int
    review_id: str
    inventory_sha256: str
    intents: tuple[WarningIntent, ...]


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise qc.PolicyError("duplicate key in fluid preflight request")
        result[key] = value
    return result


def _no_constant(_):
    raise qc.PolicyError("non-finite value in fluid preflight request")


def _exact_fields(obj, fields):
    if not isinstance(obj, dict) or set(obj) != set(fields):
        raise qc.PolicyError("unexpected or missing fluid preflight request fields")


def _utf8_text(value, label):
    qc._text(value, label)
    try:
        value.encode("utf-8")
    except UnicodeError as exc:
        raise qc.PolicyError(f"{label} must be valid Unicode") from exc


def parse_request(raw: bytes) -> PreflightRequest:
    """Validate the entire finite, exact v1 input before opening any workspace."""
    from .warning_intents import WarningIntent, _check_intents

    if type(raw) is not bytes or not raw or len(raw) > MAX_REQUEST_BYTES:
        raise qc.PolicyError("fluid preflight request must contain 1 to 262144 UTF-8 bytes")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_no_constant)
    except qc.PolicyError:
        raise
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise qc.PolicyError("malformed fluid preflight request JSON") from exc
    _exact_fields(obj, ("schema", "version_id", "review_id", "inventory_sha256", "intents"))
    schema = obj["schema"]
    _exact_fields(schema, ("name", "version"))
    if schema["name"] != REQUEST_SCHEMA or type(schema["version"]) is not int or schema["version"] != SCHEMA_VERSION:
        raise qc.PolicyError("unsupported fluid preflight request schema")
    qc._version(obj["version_id"], "fluid revision ID")
    _utf8_text(obj["review_id"], "review ID")
    qc._sha(obj["inventory_sha256"], "expected inventory digest")
    if type(obj["intents"]) is not list or len(obj["intents"]) > MAX_INTENTS:
        raise qc.PolicyError("fluid preflight intents must be a list of at most 512 records")
    intents = []
    for item in obj["intents"]:
        _exact_fields(item, ("scope", "finding_sha256", "justification", "confirmed"))
        _utf8_text(item["justification"], "warning justification")
        intents.append(WarningIntent(**item))
    request = PreflightRequest(obj["version_id"], obj["review_id"], obj["inventory_sha256"], tuple(intents))
    _check_intents(request.inventory_sha256, request.intents)
    return request


def preflight_response(cfg, request: PreflightRequest) -> dict:
    # Defer import: the internal preflight depends on the Core contract.
    from .acceptance_preflight import read_preflight

    result = read_preflight(cfg, request.version_id, request.review_id, request.inventory_sha256, request.intents)
    receipt = result.registered.receipt
    batch = result.warning_intents
    return {
        "schema": {"name": RESPONSE_SCHEMA, "version": SCHEMA_VERSION},
        "version_id": result.inventory.version_id,
        "review_id": result.inventory.review_id,
        "revision_sha256": result.inventory.revision_sha256,
        "inventory_sha256": result.inventory.sha256,
        "receipt": {"file_id": result.registered.file_id, "file_sha256": receipt.file_sha256},
        "source_check": "matched_at_capture",
        # Binds exact justification bytes without copying them into the response.
        "intent_batch_sha256": batch.sha256,
        "bound_intents": [{
            "scope": item.intent.scope,
            "finding_sha256": item.intent.finding_sha256,
            "rule_id": item.rule_id,
            "rule_version": item.rule_version,
            "run_sha256": item.run_sha256,
            "snapshot_sha256": item.snapshot_sha256,
            "evidence": [asdict(ref) for ref in item.evidence],
        } for item in batch.warnings],
        "legacy": asdict(result.legacy),
        "blockers": [asdict(b) for b in result.blockers],
        "engineering_acceptance": result.engineering_acceptance,
        "acceptance_enabled": result.acceptance_enabled,
    }
