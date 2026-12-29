"""Versioned component dependency manifest, not a complete case or approval gate.

Capture raw typed registry and specification identities with the PVT snapshot;
verify detached source files afterwards. No raw paths/specification content
are copied into the evidence. Historical stored-data fingerprint stays v1.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict

from ..deck import immutable_source_capture as immutable_closure, import_source_observation as imported
from ..pvt import tuning_evidence
from . import fluid_source_integrity
from .fluid_numeric import stored_value

SCHEMA = "arsnt.fluid_component_dependencies.v3"
SPEC_FIELDS = ("spec_json", "assumptions_json", "user_description")
REGISTRY_FIELDS = ("path", "kind", "sha256", "size_bytes")


def _identity(value):
    typed = asdict(stored_value(value))
    raw = json.dumps(typed, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return {"kind": typed["kind"], "sha256": hashlib.sha256(raw).hexdigest()}


def capture(con, version_id):
    """Detach raw metadata in the SAME caller-owned source transaction."""
    if not con.in_transaction:
        raise ValueError("fluid component dependencies require a source snapshot")
    header = con.execute(
        "SELECT spec_json, assumptions_json, user_description FROM fluid_model_versions WHERE id=?",
        (version_id,)).fetchone()
    if header is None:
        raise LookupError(f"fluid version {version_id} not found")
    spec = {field: _identity(header[field]) for field in SPEC_FIELDS}
    sources = fluid_source_integrity._capture(con, version_id)
    return spec, sources, header["spec_json"]


def _digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def _decoded(raw):
    try:
        spec = json.loads(raw) if raw else {}
    except (TypeError, ValueError, RecursionError):
        return None
    return spec if isinstance(spec, dict) else None


def _import_observation(spec, source):
    header, rows = source
    root = next((row for _, roles, row in rows if "source_deck" in roles), None) or {}
    projected = imported.compare_registered(header["origin"], spec, root.get("path"),
                                           root.get("kind"), root.get("sha256"))
    # Bind current bytes/edges and reason without public raw paths or input data.
    return {"result": projected["result"], "reason": projected["reason"],
            "observation_sha256": _digest(projected)}


def _immutable_closure(spec, source):
    header, rows = source
    root = next((row for _, roles, row in rows if "source_deck" in roles), None) or {}
    return immutable_closure.project_for_dependency_manifest(header["origin"], spec, root.get("path"))


def _tuning_observation(spec):
    if spec is None:
        return {"result": "not_evaluated", "reason": "invalid_component_specification"}
    record = tuning_evidence.read_stored(spec)
    if record["capture_state"] != "recorded":
        return {"result": "not_evaluated", "reason": record["reason"]}
    result = {"schema": record["schema"], "observation_sha256": record["sha256"],
              "checks": [{"check": item["check"], "comparison_result": item["comparison_result"]}
                         for item in record["observations"]]}
    if record["schema"] != tuning_evidence.SCHEMA_V2:
        return {**result, "result": "not_evaluated", "reason": "historical_pair_capture_missing"}
    coverage = record["pair_coverage"]
    if coverage["state"] != "captured":
        return {**result, "result": "not_evaluated", "reason": coverage["reason"]}
    result["pair_coverage"] = [{"check": item["check"], "state": item["state"],
                                "legacy_aggregate": item["legacy_aggregate"]}
                               for item in coverage["checks"]]
    # This says only whether recorded positive targets reconcile, not whether
    # a fit is acceptable or the source/sample was authenticated.
    complete = all(item["state"] in ("complete_positive_targets", "not_applicable")
                   for item in coverage["checks"])
    return {**result, "result": "reconciled" if complete else "incomplete",
            "reason": "recorded_comparison_coverage_only"}


def project(captured):
    """Associate captured metadata and point-in-time file-byte observations."""
    spec, source, raw_spec = captured
    decoded = _decoded(raw_spec)
    registry = [
        {"file_id": fid, "roles": roles,
         "registered_fields": {name: _identity(row[name]) for name in REGISTRY_FIELDS}
         if row is not None else None}
        for fid, roles, row in source[1]
    ]
    return {
        "schema": SCHEMA,
        "specification_fields": spec,
        "registry_identities": registry,
        "source_integrity": fluid_source_integrity._project(source),
        "import_source_observation": _import_observation(decoded, source),
        "immutable_source_closure": _immutable_closure(decoded, source),
        "tuning_observation": _tuning_observation(decoded),
        "not_evaluated": ["specification_semantics", "workbook_sample_and_tuning_provenance",
                          "case_dependencies", "engineering_acceptance"],
        "engineering_acceptance": "not_evaluated",
    }
