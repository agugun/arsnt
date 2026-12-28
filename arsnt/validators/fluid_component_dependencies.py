"""Versioned component dependency manifest, not a complete case or approval gate.

Capture raw typed registry and specification identities with the PVT snapshot;
verify detached source files afterwards. No raw paths/specification content
are copied into the evidence. Historical stored-data fingerprint stays v1.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict

from . import fluid_source_integrity
from .fluid_numeric import stored_value

SCHEMA = "arsnt.fluid_component_dependencies.v1"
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
    return spec, sources


def project(captured):
    """Associate captured metadata and point-in-time file-byte observations."""
    spec, source = captured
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
        "not_evaluated": ["specification_semantics", "workbook_sample_and_tuning_provenance",
                          "parse_time_include_closure", "filesystem_snapshot",
                          "case_dependencies", "engineering_acceptance"],
        "engineering_acceptance": "not_evaluated",
    }
