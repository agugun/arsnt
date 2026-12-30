"""Internal computation-only adapter for the existing METRIC black-oil engine.

This is not a launcher, a public command, a source-admission or acceptance API.
"""
from __future__ import annotations

import json
import math
import re

INPUT_SCHEMA = "arsnt.fluid-blackoil-input.v1"
MAX_INPUT_BYTES = 64 * 1024
MAX_OUTPUT_BYTES = 4 * 1024 * 1024  # Existing Core worker artifact ceiling.
_SPEC_FIELDS = {
    "composition", "tbp_fractions", "plus_name", "plus_mol", "plus_mw",
    "plus_density", "temperature_c", "eos", "volume_shift", "pseudo_components",
    "kij_c1_plus", "lbc_parameters", "plus_mw_multiplier",
    "pseudo_tc_multiplier", "pseudo_pc_multiplier",
}
_REQUEST_FIELDS = {"schema", "spec", "p_min", "p_max", "n", "stages",
                   "salinity_ppm", "p_ref_water"}
_ROW_FIELDS = {
    "pvto": {"rs", "pressure", "bo", "mu_o", "is_saturated"},
    "pvdg": {"pressure", "bg", "mu_g"},
    "pvtw": {"p_ref", "bw", "cw", "mu_w", "viscosibility"},
    "density": {"oil", "water", "gas"},
}
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _+()\-]{0,63}")


class BlackOilContractError(ValueError):
    """Invalid input or structurally unusable engine output."""


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise BlackOilContractError("duplicate JSON key")
        result[key] = value
    return result


def _nonfinite(_):
    raise BlackOilContractError("nonfinite JSON number")


def _fields(value, expected):
    if type(value) is not dict or set(value) != expected:
        raise BlackOilContractError("unexpected or missing object fields")


def _number(value, *, lower=None, strict=False):
    if (type(value) not in (int, float)
            or (type(value) is int and not -(1 << 53) <= value <= (1 << 53))
            or not math.isfinite(value)):
        raise BlackOilContractError("finite numeric value required")
    if lower is not None and (value < lower or (strict and value == lower)):
        raise BlackOilContractError("numeric value outside supported domain")


def _positive(value):
    _number(value, lower=0, strict=True)


def _integer(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise BlackOilContractError("integer outside worker bounds")


def _name(value):
    if type(value) is not str or _NAME.fullmatch(value) is None:
        raise BlackOilContractError("unsupported component name")


def _temperature(value):
    _number(value, lower=-273.15, strict=True)


def _decode(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_INPUT_BYTES:
        raise BlackOilContractError("input must be bounded nonempty bytes")
    try:
        request = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                             parse_constant=_nonfinite)
    except (ValueError, RecursionError) as exc:
        raise BlackOilContractError("invalid input JSON") from exc
    _fields(request, _REQUEST_FIELDS)
    if request["schema"] != INPUT_SCHEMA:
        raise BlackOilContractError("unsupported input schema")
    spec = request["spec"]
    _fields(spec, _SPEC_FIELDS)
    composition = spec["composition"]
    if type(composition) is not dict or len(composition) > 64:
        raise BlackOilContractError("invalid composition")
    for name, mol in composition.items():
        _name(name)
        _number(mol, lower=0)
    tbp = spec["tbp_fractions"]
    if type(tbp) is not list or len(tbp) > 64:
        raise BlackOilContractError("invalid TBP fractions")
    names = set(composition)
    for row in tbp:
        _fields(row, {"name", "mol", "mw", "density"})
        _name(row["name"])
        if row["name"] in names:
            raise BlackOilContractError("duplicate component name")
        names.add(row["name"])
        _number(row["mol"], lower=0)
        _positive(row["mw"])
        _positive(row["density"])
    _name(spec["plus_name"])
    _number(spec["plus_mol"], lower=0)
    if spec["plus_mol"] > 0 and spec["plus_name"] in names:
        raise BlackOilContractError("duplicate plus component")
    # Match the existing PVTService.characterize mol-percent tolerance.
    total = sum(composition.values()) + sum(r["mol"] for r in tbp) + spec["plus_mol"]
    if not 99.0 <= total <= 101.0:
        raise BlackOilContractError("composition must sum to 99–101 mol percent")
    for key in ("plus_mw", "plus_density", "plus_mw_multiplier",
                "pseudo_tc_multiplier", "pseudo_pc_multiplier"):
        _positive(spec[key])
    _temperature(spec["temperature_c"])
    if spec["eos"] not in ("PR", "PR78", "SRK") or type(spec["volume_shift"]) is not bool:
        raise BlackOilContractError("unsupported EOS or volume shift")
    _integer(spec["pseudo_components"], 1, 32)
    if spec["kij_c1_plus"] is not None:
        _number(spec["kij_c1_plus"])
    coefficients = spec["lbc_parameters"]
    if coefficients is not None:
        if type(coefficients) is not list or len(coefficients) != 5:
            raise BlackOilContractError("five LBC coefficients required")
        for value in coefficients:
            _number(value)
    _positive(request["p_min"])
    _positive(request["p_max"])
    if request["p_min"] >= request["p_max"]:
        raise BlackOilContractError("pressure range must be increasing")
    _integer(request["n"], 4, 64)
    stages = request["stages"]
    if type(stages) is not list or not 1 <= len(stages) <= 8:
        raise BlackOilContractError("explicit separator stages required")
    for stage in stages:
        _fields(stage, {"pressure", "temperature"})
        _positive(stage["pressure"])
        _temperature(stage["temperature"])
    _number(request["salinity_ppm"], lower=0)
    if request["p_ref_water"] is not None:
        _positive(request["p_ref_water"])
    return request


def _generate(request):
    # Import the JVM-backed engine only after the entire input is validated.
    from .engine import FluidSpec, Stage, generate_black_oil

    return generate_black_oil(
        FluidSpec(**request["spec"]), request["p_min"], request["p_max"],
        n=request["n"], stages=[Stage(**s) for s in request["stages"]],
        salinity_ppm=request["salinity_ppm"], p_ref_water=request["p_ref_water"],
    )


def compute_black_oil_draft(raw: bytes) -> bytes:
    """Compute a candidate artifact; Core independently decides draft validity.

    No filesystem selectors, authority, QC evidence or approval are accepted.
    Engine exceptions propagate; a failed calculation has no returned artifact.
    """
    request = _decode(raw)
    result = _generate(request)
    _fields(result, {"tables", "summary"})
    tables = result["tables"]
    _fields(tables, set(_ROW_FIELDS))
    for name, rows in tables.items():
        if type(rows) is not list or not rows or len(rows) > 10000:
            raise BlackOilContractError("invalid engine table size")
        if name in ("pvtw", "density") and len(rows) != 1:
            raise BlackOilContractError("expected a single PVT region")
        for row in rows:
            _fields(row, _ROW_FIELDS[name])
            for value in row.values():
                _number(value)
            if name == "pvto":
                _integer(row["is_saturated"], 0, 1)
    artifact = {
        "schema": "arsnt.fluid-draft.v1",
        "header": {"unit_system": "METRIC", "model_type": "black_oil",
                   "phases": "OIL,WATER,GAS", "has_disgas": 1, "has_vapoil": 0},
        "tables": tables,
    }
    output = json.dumps(artifact, ensure_ascii=True, sort_keys=True,
                        separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(output) > MAX_OUTPUT_BYTES:
        raise BlackOilContractError("artifact exceeds worker output ceiling")
    return output
