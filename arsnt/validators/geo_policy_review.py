"""Review-only geological QA/QC source inventory (#767).

Preserve source observations, not a new validator, policy, or trusted receipt.
Legacy issue keys are not unique predicate identifiers, and notebook finding
labels are not versioned rule IDs. No missing observation implies a pass.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from copy import deepcopy
import json
import re

SCHEMA = "arsnt.geo_policy_review.v1"
# Audit pins, verified by tests; no runtime source-integrity assertion.
SOURCE_SHA256 = {
    "arsnt/validators/geo.py": "e0f1a87c43aff50d96851fe99d19fe4bd95ff9a18e2055e2ffdaf120dc2fb75c",
    "arsnt/notebooks/geo_qc_lib.py": "21723861474824c530a060787f5b5ec7a3d6e20f78d663488dc2944247f229fc",
    "arsnt/notebooks/geo_import_qc_lib.py": "d2de9ed3c4182d4fb43cb4235d999d3dedefc826f9fdf357d0802cfa2665c194",
}


@dataclass(frozen=True)
class LegacyBranch:
    id: str
    key: str
    severity: str
    criterion: str


LEGACY = (
    LegacyBranch("version_exists", "exists", "error", "geo version exists"),
    LegacyBranch("required_properties", "required", "error", "PORO, PERMX, PERMY and PERMZ registrations exist"),
    LegacyBranch("cartesian_geometry", "required", "error", "cartesian DX/DY/DZ/TOPS scalar or array exists"),
    LegacyBranch("array_read_exception", "array_read", "error", "property value read does not raise"),
    LegacyBranch("array_registration", "array_read", "error", "property value read returns a value list"),
    LegacyBranch("array_length", "array_length", "error", "file length equals ncell, or nx*ny for TOPS"),
    LegacyBranch("fraction_range", "range", "error", "PORO/NTG in [0, 1]"),
    LegacyBranch("nonnegative", "range", "error", "PERMX/PERMY/PERMZ, MULTX/Y/Z and minus directions, MULTPV, DX/DY/DZ nonnegative"),
    LegacyBranch("permeability_zero", "range", "warning", "a keyword starting PERM with a zero value warns"),
    LegacyBranch("actnum_binary", "range", "error", "ACTNUM values 0 or 1"),
    LegacyBranch("pvtnum_integer", "range", "error", "PVTNUM integer values >= 1"),
    LegacyBranch("pvtnum_contiguous", "regions", "error", "integer-converted PVTNUM values run 1..N without gaps"),
    LegacyBranch("fault_upper_bounds", "fault_range", "error", "fault i2/j2/k2 do not exceed grid dimensions"),
    LegacyBranch("fault_reference", "fault_name", "error", "MULTFLT refers to a stored fault name"),
)


@dataclass(frozen=True)
class NotebookFinding:
    id: str
    area: str
    label: str
    statuses: tuple[str, ...]
    kind: str
    criterion: str
    pattern: bool = False


def _check(id, area, label, statuses, criterion, *, kind="predicate", pattern=False):
    return NotebookFinding(id, area, label, tuple(statuses.split()), kind, criterion, pattern)


BUILT = (
    _check("tops_misfit", "surfaces", "Surfaces honour the well tops", "pass warn fail n/a",
           "largest absolute misfit <= 2 m pass, <= 10 m warn, else fail; n/a without tops/layer depths"),
    _check("zone_pinched", "surfaces", r"Zone .+ is not pinched to the minimum thickness", "pass warn",
           "warn if any columns have thickness <= spec min_thickness (default 0.5) + 1e-6", pattern=True),
    _check("logs_missing", "wells", "Model honours the upscaled logs at the wells", "n/a",
           "no upscaled log values", kind="availability"),
    _check("log_phi", "wells", "Model phi matches the upscaled logs at the wells", "pass warn fail",
           "largest absolute difference <= 0.01 pass, <= 0.03 warn, else fail; missing series omitted"),
    _check("log_perm", "wells", "Model log10 perm matches the upscaled logs at the wells", "pass warn fail",
           "largest absolute log10 permeability difference <= 0.1 pass, <= 0.3 warn, else fail; missing series omitted"),
    _check("log_ntg", "wells", "Model ntg matches the upscaled logs at the wells", "pass warn fail",
           "largest absolute difference <= 0.05 pass, <= 0.15 warn, else fail; missing series omitted"),
    _check("shared_column", "wells", "Each well has its own grid column", "warn",
           "warn only when wells share a grid column"),
    _check("layer_log_coverage", "wells", "Every layer has log data", "pass warn", "warn if layers lack log samples"),
    _check("logged_well_tops", "wells", "Every logged well has tops", "warn", "warn only for logged wells without tops"),
    _check("loo_phi", "wells", "Porosity predicted from the other wells (leave one well out)", "pass warn",
           "porosity prediction RMSE > 0.04 warns; omitted without predictions"),
    _check("permy_permx", "properties", "PERMY = PERMX", "pass fail",
           "numpy.allclose PERMY, PERMX with rtol=1e-5 and default atol; both arrays required"),
    _check("kvkh", "properties", "PERMZ / PERMX = kv/kh", "pass fail",
           "numpy.allclose PERMZ/PERMX to spec kv_kh (default 0.1), rtol=1e-3 and default atol; both arrays required"),
    _check("poro_clip", "properties", "PORO not held at the build's clip limits", "pass warn",
           "share <= lo*(1+1e-5) or >= hi*(1-1e-5), lo=0.01 hi=0.45; share > 0.01 warns"),
    _check("perm_clip", "properties", "PERMX not held at the build's clip limits", "pass warn",
           "share <= lo*(1+1e-5) or >= hi*(1-1e-5), lo=0.01 hi=20000; share > 0.01 warns"),
    _check("ntg_range", "properties", "NTG within 0-1", "pass fail", "stored NTG minimum >= 0 and maximum <= 1"),
    _check("mean_phi", "properties", "Model mean porosity close to the log mean", "pass warn",
           "absolute model cell mean minus reservoir log sample mean > 0.02 warns; requires PORO and log phi"),
    _check("volume_missing", "volumes", "Volumes", "n/a", "no layer depths or porosity", kind="availability"),
    _check("pore_volume_reproduction", "volumes", "Stored arrays give the build's pore volumes", "pass fail",
           "worst matched zone abs(PV-built PV)/max(built PV,1e-9) > 1e-4 fails; omitted if no matching zone"),
    _check("hcpv", "volumes", "Hydrocarbon pore volume", "pass fail n/a",
           "total HCPV > 0 passes, otherwise fails; n/a for missing HCPV (no OWC in spec)"),
    _check("registered_files", "files", "Grid and arrays are the registered files", "pass fail",
           "any registered file marked changed or missing fails"),
)

IMPORTED = (
    _check("grid_readable", "grid", "Grid file readable", "fail", "grid object absent; violation-only availability", kind="availability"),
    _check("active_cells", "grid", "Active cells", "pass fail", "active cell count > 0"),
    _check("inverted_cells", "grid", "Layers increase with depth (k down)", "pass fail",
           "any active cell thickness < -1e-6 fails"),
    _check("collapsed_cells", "grid", "No collapsed active cells", "pass warn",
           "any active cell abs(thickness) < 0.01 in grid units warns; no active cells can emit pass here"),
    _check("orientation", "grid", "Grid orientation", "pass", "reports handedness and bearing; both accepted by source", kind="descriptive"),
    _check("depth_range", "grid", "Depth range", "pass warn", "shallowest active-cell top below 0 warns; omitted without active cells"),
    _check("cell_sizes", "grid", "Cell sizes", "pass", "reports active-cell median sizes; omitted without active cells", kind="descriptive"),
    _check("high_poro", "properties", "Porosity within 0-0.4", "pass warn", "active-cell PORO > 0.40 warns; not a complete range check"),
    _check("nonpositive_poro", "properties", "Active cells have porosity", "pass warn", "active-cell PORO <= 0 warns"),
    _check("high_perm", "properties", "Permeability up to 20,000 mD", "pass warn", "active-cell PERMX > 20000 mD warns"),
    _check("kvkh", "properties", "kv/kh at most 1", "pass warn",
           "active-cell PERMZ/max(PERMX,1e-12) > 1+1e-9 warns; recorded limit says 1"),
    _check("ntg_range", "properties", "Net to gross within 0-1", "pass fail", "active-cell NTG minimum >= 0 and maximum <= 1"),
    _check("ntg_missing", "properties", "Net to gross", "n/a", "no NTG: source describes OPM default 1", kind="availability"),
    _check("faults_missing", "faults", "Faults", "n/a", "no stored fault segments", kind="availability"),
    _check("fault_bounds", "faults", "Fault segments inside the grid", "pass fail",
           "i1/j1/k1 below 1 or i2/j2/k2 above grid dimensions fails"),
    _check("fault_reference", "faults", "MULTFLT on known faults", "pass fail", "MULTFLT names absent from stored faults fail"),
    _check("well_paths_missing", "wells", "Wells against the grid", "n/a", "no loaded well paths", kind="availability"),
    _check("well_grid_intersection", "wells", "Well paths pass through the grid", "pass warn", "any well in placement results with i=0 warns"),
    _check("well_active_intersection", "wells", "Well paths reach active cells", "warn",
           "warn only for placed wells intersecting no active cell"),
    _check("positive_pv", "volumes", "Pore volume", "pass fail", "total active-cell pore volume > 0"),
    _check("active_layers", "volumes", "Every layer has active cells", "warn", "warn only for layers without active cells"),
    _check("registered_files", "files", "Grid and arrays are the registered files", "pass fail",
           "any registered file marked changed or missing fails"),
)

NOTEBOOKS = {"built": BUILT, "imported": IMPORTED}
EXECUTION_AREAS = {
    "built": ("surface", "well", "property", "volume"),
    "imported": ("grid", "property", "fault", "well", "volume"),
}


def review_catalog() -> dict:
    """Return scoped review-local entries and original source semantics."""
    return {
        "schema": SCHEMA, "source_sha256": dict(SOURCE_SHA256),
        "legacy_branches": [{**asdict(r), "review_id": f"geo.legacy.{r.id}",
                             "policy_classification": "pending_engineering_review"} for r in LEGACY],
        "notebook_findings": {
            family: [{**asdict(r), "review_id": f"geo.{family}.{r.id}",
                      "policy_classification": "pending_engineering_review" if r.kind == "predicate"
                      else "not_a_policy_predicate"} for r in rules]
            for family, rules in NOTEBOOKS.items()
        },
        "engineering_eligibility": "not_evaluated",
        "expected_scope_completeness": "not_evaluated",
    }


def review_observations(*, legacy_issues: list[dict] | None = None,
                        built_findings: list[dict] | None = None,
                        imported_findings: list[dict] | None = None) -> dict:
    """Map only supplied observations, distinguishing absence and ambiguity.

    Legacy issues are grouped by emitted key/severity (multiple candidates
    intentionally retained). Notebook labels are matched only in their declared
    source family; original observed limits, affects and evidence are retained.
    No source execution, authentication, or applicability reconstruction.
    """
    result = review_catalog()
    if legacy_issues is not None and not isinstance(legacy_issues, list):
        raise ValueError("legacy issues must be a list or None")
    legacy = []
    for row in legacy_issues or []:
        if (not isinstance(row, dict) or not isinstance(row.get("message"), str)
                or not isinstance(row.get("rule"), str) or not isinstance(row.get("severity"), str)):
            raise ValueError("malformed legacy geo issue")
        candidates = [f"geo.legacy.{r.id}" for r in LEGACY
                      if (r.key, r.severity) == (row["rule"], row["severity"])]
        if not candidates:
            raise ValueError("unmapped legacy geo issue")
        legacy.append({"observation": deepcopy(row), "candidate_review_ids": candidates,
                       "mapping": "unique_source_branch" if len(candidates) == 1 else "ambiguous_source_branches"})
    result["legacy_observations"] = {
        "source_status": "not_supplied" if legacy_issues is None else "supplied",
        "observations": legacy, "absence_means_pass": False,
    }
    for family, findings in (("built", built_findings), ("imported", imported_findings)):
        if findings is not None and not isinstance(findings, list):
            raise ValueError("notebook findings must be a list or None")
        entries = result["notebook_findings"][family]
        groups = {r.id: [] for r in NOTEBOOKS[family]}
        errors = []
        for row in findings or []:
            if (not isinstance(row, dict) or any(not isinstance(row.get(k), str)
                                                for k in ("area", "check", "status", "detail"))):
                raise ValueError("malformed geo notebook finding")
            if row["check"] == "check could run":
                if row["area"] not in EXECUTION_AREAS[family] or row["status"] != "warn":
                    raise ValueError("unknown geo execution diagnostic")
                errors.append(deepcopy(row))
                continue
            matches = [r for r in NOTEBOOKS[family] if r.area == row["area"] and
                       (re.fullmatch(r.label, row["check"]) if r.pattern else r.label == row["check"])]
            if len(matches) != 1 or row["status"] not in matches[0].statuses:
                raise ValueError("unmapped geo notebook finding/status")
            groups[matches[0].id].append(deepcopy(row))
        for entry in entries:
            entry["observations"] = groups[entry["id"]]
            entry["coverage"] = "observations_present" if entry["observations"] else "no_observations"
        result[f"{family}_source"] = {
            "source_status": "not_supplied" if findings is None else "supplied",
            "execution_diagnostics": errors,
            "entries_without_observations": [entry["review_id"] for entry in entries if not entry["observations"]],
        }
    json.dumps(result, allow_nan=False)
    return result
