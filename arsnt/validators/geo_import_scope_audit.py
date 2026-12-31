"""Imported geological notebook source-emission scope audit (#779).

Compare the expected identities of findings with a separately recorded summary
using an independently captured, loader-shaped input. This is a source
inventory audit, not numerical validation, immutable evidence or eligibility.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import json

import numpy as np
import pandas as pd

from ..geo.cells import CornerGrid
from .geo_policy_review import (
    BUILT, IMPORTED, LEGACY, SOURCE_SHA256, review_observations,
)

SCHEMA = "arsnt.geo_import_scope_audit.v1"
_PREFIX = "geo.imported."
_STATUSES = ("pass", "warn", "fail", "n/a")
_REVISION_FIELDS = ("id", "geo_model_id", "version", "unit_system", "origin")


def _integer(value, *, minimum=1):
    return type(value) is int and value >= minimum


def _validate_capture(data: dict) -> dict:
    if not isinstance(data, dict) or not isinstance(data.get("header"), dict):
        raise ValueError("expected independently captured imported notebook input")
    header = data["header"]
    for field in ("id", "geo_model_id", "version"):
        if not _integer(header.get(field), minimum=0 if field == "version" else 1):
            raise ValueError(f"invalid captured revision {field}")
    # grid_import.import_geo_model uses the geo modeler profile, which
    # normally records origin=built. The grid-import notebook route is
    # identified by its captured header marker and matching payload, not
    # inferred from the provenance column.
    spec = header.get("spec_json")
    if isinstance(spec, str):
        spec = json.loads(spec)
    marker = spec.get("grid_import") if isinstance(spec, dict) else None
    if (header.get("origin") not in ("built", "imported")
            or header.get("unit_system") not in ("METRIC", "FIELD")
            or not isinstance(marker, dict) or not marker
            or json.dumps(marker, sort_keys=True, allow_nan=False)
            != json.dumps(data.get("import"), sort_keys=True, allow_nan=False)):
        raise ValueError("capture is not a supported grid-import notebook revision")
    if (type(data.get("version_id")) is not int or data["version_id"] != header["id"]
            or type(data.get("version")) is not int or data["version"] != header["version"]
            or data.get("unit_system") != header["unit_system"]
            or data.get("tables_from_db") is not True
            or not isinstance(data.get("model_name"), str) or not data["model_name"]):
        raise ValueError("notebook input identity differs from captured revision")
    for field in ("nx", "ny", "nz"):
        if (not _integer(header.get(field)) or not _integer(data.get(field))
                or data[field] != header[field]):
            raise ValueError(f"invalid captured grid dimension {field}")
    shape = (data["nz"], data["ny"], data["nx"])
    if "grid" not in data:
        raise ValueError("grid availability was not captured")
    grid = data["grid"]
    if grid is not None and (not isinstance(grid, CornerGrid)
                             or (grid.nz, grid.ny, grid.nx) != shape
                             or grid.actnum.shape != shape):
        raise ValueError("captured grid dimensions disagree")
    arrays = data.get("arrays")
    if not isinstance(arrays, dict):
        raise ValueError("missing captured property populations")
    for keyword, array in arrays.items():
        if (not isinstance(keyword, str) or not isinstance(array, np.ndarray)
                or array.shape != shape or array.dtype.kind not in "biuf"):
            raise ValueError("malformed captured property array")
    # The actual import loader produces lists of row mappings. Do not use a
    # missing population as evidence that no rows existed.
    required_keys = {
        "faults": {"fault_name", "i1", "j1", "k1", "i2", "j2", "k2"},
        "multipliers": {"fault_name"},
        "files": {"keyword", "same"},
    }
    for population, keys in required_keys.items():
        rows = data.get(population)
        if not isinstance(rows, list) or any(not isinstance(row, dict) or not keys <= row.keys()
                                             for row in rows):
            raise ValueError(f"missing or malformed captured {population}")
    for field in ("well_paths", "wells"):
        if not isinstance(data.get(field), pd.DataFrame):
            raise ValueError(f"missing captured {field}")
    if not data["well_paths"].empty and "well_name" not in data["well_paths"]:
        raise ValueError("malformed loaded well paths")
    if not {"well_name", "i", "active"} <= set(data["wells"].columns):
        raise ValueError("malformed captured well placement columns")
    if not data["wells"].empty and (
        not pd.api.types.is_numeric_dtype(data["wells"]["i"])
        or not pd.api.types.is_bool_dtype(data["wells"]["active"])
        or data["wells"]["i"].isna().any() or data["wells"]["active"].isna().any()
    ):
        raise ValueError("malformed captured well placement values")
    return {name: header[name] for name in _REVISION_FIELDS}


def _source_id(rule_id: str) -> str:
    return _PREFIX + rule_id


def _diagnostic_id(area: str) -> str:
    return _PREFIX + "execution." + area


def _enumerate_expected(data: dict) -> set[str]:
    """Enumerate identities, not result status/thresholds or notebook results."""
    grid = data["grid"]
    arrays = data["arrays"]
    expected = {_source_id("registered_files")}

    def add(*ids):
        expected.update(_source_id(rid) for rid in ids)

    if grid is None:
        # The imported notebook reports unreadable grid as an ordinary
        # availability finding; volume_checks raises without geometry.
        add("grid_readable")
        expected.add(_diagnostic_id("volume"))
        has_active = True  # property_checks uses an all-cells fallback.
    else:
        act = grid.actnum.astype(bool)
        has_active = bool(act.any())
        add("active_cells", "inverted_cells", "collapsed_cells", "orientation")
        if has_active:
            add("depth_range", "cell_sizes")
        add("positive_pv")
        if not act.any(axis=(1, 2)).all():
            add("active_layers")

    # On no active cells, any present property with a min/max reduction
    # raises. run_all_checks discards the entire area's local list.
    if not has_active and any(k in arrays for k in ("PORO", "PERMX", "NTG")):
        expected.add(_diagnostic_id("property"))
    else:
        if "PORO" in arrays:
            add("high_poro", "nonpositive_poro")
        if "PERMX" in arrays:
            add("high_perm")
            if "PERMZ" in arrays:
                add("kvkh")
        add("ntg_range" if "NTG" in arrays else "ntg_missing")

    add(*(("fault_bounds", "fault_reference") if data["faults"] else ("faults_missing",)))

    if data["well_paths"].empty:
        add("well_paths_missing")
    else:
        add("well_grid_intersection")
        placements = data["wells"]
        placed = placements[placements.i > 0]
        inactive = set(placed.well_name.astype(str)) - set(placed.loc[placed.active.astype(bool), "well_name"].astype(str))
        if inactive:
            add("well_active_intersection")
    return expected


def _validate_summary(data: dict, revision: dict, summary: dict) -> list[dict]:
    if not isinstance(summary, dict):
        raise ValueError("expected recorded notebook summary")
    for field, expected in (("version_id", revision["id"]), ("version", revision["version"]),
                            ("model_name", data["model_name"]), ("tables_from_db", True)):
        actual = summary.get(field)
        if type(actual) is not type(expected) or actual != expected:
            raise ValueError(f"summary identity mismatch: {field}")
    findings = summary.get("findings")
    if not isinstance(findings, list):
        raise ValueError("summary findings unavailable")
    # Metadata (including label, status and area) is validated by the existing
    # source inventory before identity comparison. Counts never define scope.
    return findings


def audit_imported_scopes(capture: dict, summary: dict) -> dict:
    """Compare every imported notebook finding identity against independent input.

    Ordinary findings are singleton revision-level aggregates. The existing
    source records affected cells/wells/layers as evidence, not as independent
    emitted check instances. Unexpected execution warnings remain explicit
    unmatched diagnostics and cannot establish coverage.
    """
    revision = _validate_capture(capture)
    findings = _validate_summary(capture, revision, summary)
    review = review_observations(imported_findings=findings)
    observed = {}

    def record(rid, finding):
        if rid in observed:
            raise ValueError(f"duplicate imported source finding scope: {rid}")
        observed[rid] = finding

    for item in review["notebook_findings"]["imported"]:
        for finding in item["observations"]:
            record(item["review_id"], finding)
    execution = review["imported_source"]["execution_diagnostics"]
    for finding in execution:
        record(_diagnostic_id(finding["area"]), finding)
    counts = dict.fromkeys(_STATUSES, 0)
    counts.update(Counter(r["status"] for r in findings))
    actual_counts = summary.get("counts")
    if (not isinstance(actual_counts, dict) or set(actual_counts) != set(_STATUSES)
            or any(type(v) is not int or v < 0 for v in actual_counts.values())
            or actual_counts != counts):
        raise ValueError("summary counts disagree with recorded findings")

    expected = _enumerate_expected(capture)

    def ref(rid):
        return {
            "source_id": rid, "scope": {"geo_version_id": revision["id"]},
            "kind": "execution_diagnostic" if rid.startswith(_PREFIX + "execution.") else "source_finding",
        }

    missing = expected - observed.keys()
    unexpected = observed.keys() - expected
    diagnostics = sorted(rid for rid in expected | observed.keys() if rid.startswith(_PREFIX + "execution."))
    result = {
        "schema": SCHEMA,
        "revision": revision,
        "source_sha256": dict(SOURCE_SHA256),
        "audited_source_definitions": len(IMPORTED),
        "excluded_source_definitions": {"built": len(BUILT), "legacy": len(LEGACY)},
        "expected_count": len(expected),
        "observed_count": len(observed),
        "matched_count": len(expected & observed.keys()),
        "expected": [ref(rid) for rid in sorted(expected)],
        "observed": [{**ref(rid), "finding": deepcopy(observed[rid])} for rid in sorted(observed)],
        "missing": [ref(rid) for rid in sorted(missing)],
        "unexpected": [ref(rid) for rid in sorted(unexpected)],
        "definitions_without_expected_finding": sorted(
            _source_id(rule.id) for rule in IMPORTED if _source_id(rule.id) not in expected),
        "execution_diagnostics": deepcopy(execution),
        "unresolved_execution_areas": [rid.rsplit(".", 1)[1] for rid in diagnostics],
        "execution_status": "unresolved" if diagnostics else "no_execution_diagnostic",
        "source_scope_coverage": "exact_match" if not missing and not unexpected else "mismatch",
        "full_policy_scope_completeness": "not_evaluated",
        "engineering_eligibility": "not_evaluated",
    }
    json.dumps(result, allow_nan=False)
    return result
