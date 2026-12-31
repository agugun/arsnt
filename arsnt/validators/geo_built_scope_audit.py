"""Exact built geological notebook source-emission audit (#788), not eligibility."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import json

import numpy as np
import pandas as pd

from ..notebooks import geo_qc_lib as source
from .geo_policy_review import BUILT, IMPORTED, LEGACY, SOURCE_SHA256, review_observations

SCHEMA = "arsnt.geo_built_scope_audit.v1"
PREFIX = "geo.built."
STATUSES = ("pass", "warn", "fail", "n/a")


def _integer(v, minimum=1):
    return type(v) is int and v >= minimum


def _capture_revision(data):
    if not isinstance(data, dict) or not isinstance(data.get("header"), dict):
        raise ValueError("independent built notebook capture required")
    h = data["header"]
    if any(not _integer(h.get(k), minimum=0 if k == "version" else 1)
           for k in ("id", "geo_model_id", "version")):
        raise ValueError("malformed captured revision")
    spec = h.get("spec_json")
    if isinstance(spec, str):
        spec = json.loads(spec)
    marker = spec.get("geo_spec") if isinstance(spec, dict) else None
    if (h.get("origin") not in ("built", "demo") or h.get("unit_system") not in ("METRIC", "FIELD")
            or not isinstance(marker, dict) or "grid_import" in spec
            or json.dumps(marker, sort_keys=True, allow_nan=False)
            != json.dumps(data.get("spec"), sort_keys=True, allow_nan=False)):
        raise ValueError("unsupported built notebook route or captured spec mismatch")
    if (type(data.get("version_id")) is not int or data["version_id"] != h["id"]
            or type(data.get("version")) is not int or data["version"] != h["version"]
            or data.get("tables_from_db") is not True
            or not isinstance(data.get("model_name"), str) or not data["model_name"]):
        raise ValueError("captured notebook identity mismatch")
    # The built pipeline does not include unit_system in its payload; the
    # independently captured header is authoritative for the recorded value.
    if "unit_system" in data and data["unit_system"] != h["unit_system"]:
        raise ValueError("captured unit system mismatch")
    for k in ("nx", "ny", "nz"):
        if not _integer(h.get(k)) or not _integer(data.get(k)) or h[k] != data[k]:
            raise ValueError("captured grid dimension mismatch")
    surfaces, layers = marker.get("surfaces"), marker.get("layers")
    if (not isinstance(surfaces, list) or len(surfaces) < 2
            or any(not isinstance(s, str) or not s.strip() or "\n" in s or "\r" in s for s in surfaces)
            or len(set(surfaces)) != len(surfaces)
            or not isinstance(layers, list) or len(layers) != len(surfaces) - 1
            or any(not _integer(k) for k in layers) or sum(layers) != data["nz"]):
        raise ValueError("malformed or ambiguous surface/layer identity")
    shape = (data["nz"], data["ny"], data["nx"])
    if not isinstance(data.get("arrays"), dict):
        raise ValueError("missing independently captured property populations")
    for k, arr in data["arrays"].items():
        if not isinstance(k, str) or not isinstance(arr, np.ndarray) or arr.shape != shape or arr.dtype.kind not in "biuf":
            raise ValueError("malformed captured property array")
    if "layer_depths" not in data:
        raise ValueError("missing layer-depth availability state")
    for field, expected in (("layer_depths", (shape[0] + 1, *shape[1:])),
                            ("layer_nodes", tuple(x + 1 for x in shape))):
        arr = data.get(field)
        if arr is not None and (not isinstance(arr, np.ndarray) or arr.shape != expected or arr.dtype.kind not in "biuf"):
            raise ValueError("malformed captured layer geometry")
    for col, keys in (("tops", ("well_name", "surface", "x", "y", "tvd")),
                      ("logs", ("well_name", "tvd", "phi", "perm", "vsh")),
                      ("upscaled", ("well_name", "layer", "phi", "perm", "ntg"))):
        frame = data.get(col)
        if not isinstance(frame, pd.DataFrame) or not set(keys) <= set(frame.columns):
            raise ValueError(f"missing or malformed captured {col}")
    for field, required in (("files", {"keyword", "same"}), ("zones", {"zone", "pore_volume_rm3"}),
                            ("contacts", set())):
        rows = data.get(field)
        if not isinstance(rows, list) or any(not isinstance(r, dict) or not required <= r.keys() for r in rows):
            raise ValueError(f"missing or malformed captured {field}")
    if any(not isinstance(r["keyword"], str) or type(r["same"]) is not bool for r in data["files"]):
        raise ValueError("malformed captured file availability")
    if any(not isinstance(z["zone"], str) for z in data["zones"]):
        raise ValueError("malformed captured zone identity")
    if len({z["zone"] for z in data["zones"]}) != len(data["zones"]):
        raise ValueError("ambiguous captured zone identity")
    if "areal" not in data:
        raise ValueError("missing captured areal geometry state")
    if data["areal"] is None and (not data["tops"].empty or
                                  (data["layer_depths"] is not None and "PORO" in data["arrays"])):
        raise ValueError("missing areal geometry for captured operands")
    if data["areal"] is not None:
        a = data["areal"]
        if (not isinstance(a, dict) or any(not isinstance(a.get(k), (float, int)) or isinstance(a.get(k), bool)
                                            or not np.isfinite(a[k]) for k in ("x0", "y0", "dx", "dy"))
                or a["dx"] <= 0 or a["dy"] <= 0):
            raise ValueError("malformed captured areal geometry")
    # Loader prioritizes the stored header areal specification.
    if spec.get("areal") and json.dumps(spec["areal"], sort_keys=True) != json.dumps(data["areal"], sort_keys=True):
        raise ValueError("captured areal geometry mismatch")
    return {k: h[k] for k in ("id", "geo_model_id", "version", "unit_system", "origin")}


def _key(name, zone=None):
    return PREFIX + name, zone


def _expected(data):
    """Enumerate expected identities from capture, not findings.

    Reuse source primitive placement, comparison operands and log selection
    to match emission semantics; never execute a QC findings function.
    """
    result = {_key("registered_files"), _key("tops_misfit")}
    arrays, spec = data["arrays"], data["spec"]
    tops, logs, upscaled = data["tops"], data["logs"], data["upscaled"]
    if data["layer_depths"] is not None and tops["surface"].isin(spec["surfaces"]).any():
        result.update(_key("zone_pinched", z) for z in spec["surfaces"][:-1])
    if upscaled.empty or "PORO" not in arrays:
        result.add(_key("logs_missing"))
    else:
        # at_wells emits an empty frame only on the early return above;
        # all unplaced rows cause missing columns and the runner emits a
        # well execution diagnostic (not a no-logs availability finding).
        wc = source.well_cells(data)
        placed = upscaled[upscaled["well_name"].isin(wc["well_name"])]
        if placed.empty:
            result.add(_key("execution.well"))
        else:
            try:
                df = source.at_wells(data)
            except (KeyError, TypeError, ValueError, IndexError) as exc:
                raise ValueError("cannot enumerate placed well operands from capture") from exc
            for rid, col in (("log_phi", "d_phi"), ("log_perm", "d_log10_perm"), ("log_ntg", "d_ntg")):
                if df[col].notna().any():
                    result.add(_key(rid))
            result.add(_key("layer_log_coverage"))
            if wc.duplicated(["i", "j"], keep=False).any():
                result.add(_key("shared_column"))
            if set(logs["well_name"].astype(str)) - set(tops["well_name"].astype(str)):
                result.add(_key("logged_well_tops"))
            # The source leaves out one row from each group with >=3 rows;
            # it emits the aggregate if any such group exists, not by well.
            if any(len(g) >= 3 for _, g in placed.groupby("layer")):
                result.add(_key("loo_phi"))
    if {"PERMX", "PERMY"} <= arrays.keys():
        result.add(_key("permy_permx"))
    if {"PERMX", "PERMZ"} <= arrays.keys():
        result.add(_key("kvkh"))
    for kw, rid in (("PORO", "poro_clip"), ("PERMX", "perm_clip"), ("NTG", "ntg_range")):
        if kw in arrays:
            result.add(_key(rid))
    if "PORO" in arrays and source.reservoir_logs(data)["phi"].notna().any():
        result.add(_key("mean_phi"))
    if data["layer_depths"] is None or "PORO" not in arrays:
        result.add(_key("volume_missing"))
    else:
        result.add(_key("hcpv"))
        if set(spec["surfaces"][:-1]) & {z["zone"] for z in data["zones"]}:
            result.add(_key("pore_volume_reproduction"))
    return result


def audit_built_scopes(capture: dict, summary: dict) -> dict:
    """Match revision aggregates and exact zone labels, not policy eligibility."""
    revision = _capture_revision(capture)
    if not isinstance(summary, dict):
        raise ValueError("recorded summary required")
    for fld, v in (("version_id", revision["id"]), ("version", revision["version"]),
                   ("model_name", capture["model_name"]), ("tables_from_db", True)):
        if type(summary.get(fld)) is not type(v) or summary[fld] != v:
            raise ValueError(f"summary identity mismatch: {fld}")
    findings = summary.get("findings")
    if not isinstance(findings, list):
        raise ValueError("summary findings unavailable")
    review = review_observations(built_findings=findings)
    observed = {}

    def record(key, row):
        if key in observed:
            raise ValueError(f"duplicate built source finding scope: {key}")
        observed[key] = row

    for item in review["notebook_findings"]["built"]:
        for row in item["observations"]:
            # Source label is the scope even on pass (affects is conditional).
            zone = row["check"][len("Zone "):-len(" is not pinched to the minimum thickness")] if item["id"] == "zone_pinched" else None
            record(_key(item["id"], zone), row)
    execution = review["built_source"]["execution_diagnostics"]
    for row in execution:
        record(_key("execution." + row["area"]), row)
    counts = dict.fromkeys(STATUSES, 0)
    counts.update(Counter(r["status"] for r in findings))
    recorded = summary.get("counts")
    if (not isinstance(recorded, dict) or set(recorded) != set(STATUSES)
            or any(type(v) is not int or v < 0 for v in recorded.values()) or recorded != counts):
        raise ValueError("summary counts disagree with findings")
    expected = _expected(capture)

    def ref(key):
        rid, zone = key
        scope = {"geo_version_id": revision["id"]}
        if zone is not None:
            scope["zone"] = zone
        return {"source_id": rid, "scope": scope,
                "kind": "execution_diagnostic" if rid.startswith(PREFIX + "execution.") else "source_finding"}

    missing, unexpected = expected - observed.keys(), observed.keys() - expected
    diagnostics = sorted(rid.rsplit(".", 1)[1] for rid, _ in expected | observed.keys()
                         if rid.startswith(PREFIX + "execution."))
    result = {
        "schema": SCHEMA, "revision": revision, "source_sha256": dict(SOURCE_SHA256),
        "audited_source_definitions": len(BUILT),
        "excluded_source_definitions": {"imported": len(IMPORTED), "legacy": len(LEGACY)},
        "expected_count": len(expected), "observed_count": len(observed),
        "matched_count": len(expected & observed.keys()),
        "expected": [ref(k) for k in sorted(expected)],
        "observed": [{**ref(k), "finding": deepcopy(observed[k])} for k in sorted(observed)],
        "missing": [ref(k) for k in sorted(missing)], "unexpected": [ref(k) for k in sorted(unexpected)],
        "definitions_without_expected_finding": sorted(PREFIX + r.id for r in BUILT
                                                        if not any(k[0] == PREFIX + r.id for k in expected)),
        "execution_diagnostics": deepcopy(execution), "unresolved_execution_areas": diagnostics,
        "execution_status": "unresolved" if diagnostics else "no_execution_diagnostic",
        "source_scope_coverage": "exact_match" if not missing and not unexpected else "mismatch",
        "full_policy_scope_completeness": "not_evaluated", "engineering_eligibility": "not_evaluated",
    }
    json.dumps(result, allow_nan=False)
    return result
