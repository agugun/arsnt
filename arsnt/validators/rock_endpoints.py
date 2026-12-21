"""Unscaled saturation-table endpoints as OPM Flow derives them (#477).

SWL, SWCR, SWU, SGL, SGCR, SGU, SOWCR and SOGCR per SATNUM, reproduced from opm-common
``opm/input/eclipse/EclipseState/Grid/SatfuncPropertyInitializers.cpp`` at commit
c5d350e7fa29e4515d72707c2092bb05928d5542 (``findMinWaterSaturation``, ``findMaxWaterSaturation``,
``findMinGasSaturation``, ``findMaxGasSaturation``, ``findCriticalWater``, ``findCriticalGas``,
``findCriticalOilWater``, ``findCriticalOilGas``). The critical-saturation scans are OPM's ``std::lower_bound``
(``crit_sat_increasing_KR`` / ``crit_sat_decreasing_KR``), reproduced step by step so a column that does not rise
or fall steadily gives what Flow's search gives. TOLCRIT is the simulator keyword's default; a deck's own TOLCRIT
or ENDSCALE arrays are not seen by a res version.

Derived evidence only: no rule, threshold, ordering check or severity.
"""
from __future__ import annotations

import math

SOURCE = ("opm-common@c5d350e7fa29e4515d72707c2092bb05928d5542:"
          "opm/input/eclipse/EclipseState/Grid/SatfuncPropertyInitializers.cpp")
DERIVED_BY = "arsnt/validators/rock_endpoints.py::evaluate"
TOLCRIT = 1e-6            # OPM Flow keyword TOLCRIT, item VALUE, default
SIMULATOR_CONSTANTS = ({"name": "TOLCRIT", "value": TOLCRIT, "source": "OPM Flow keyword default"},)
ENDPOINTS = ("SWL", "SWCR", "SWU", "SGL", "SGCR", "SGU", "SOWCR", "SOGCR")

# endpoint: {family: (table, columns read, definition, OPM function)}
_DEFS = {
    "SWL": {"SWOF": ("swof", ("sw",), "first Sw of SWOF", "findMinWaterSaturation"),
            "SWFN": ("swfn", ("sw",), "first Sw of SWFN", "findMinWaterSaturation")},
    "SWU": {"SWOF": ("swof", ("sw",), "last Sw of SWOF", "findMaxWaterSaturation"),
            "SWFN": ("swfn", ("sw",), "last Sw of SWFN", "findMaxWaterSaturation")},
    "SWCR": {"SWOF": ("swof", ("sw", "krw"), "last Sw with Krw <= TOLCRIT", "findCriticalWater"),
             "SWFN": ("swfn", ("sw", "krw"), "last Sw with Krw <= TOLCRIT", "findCriticalWater")},
    "SGL": {"SWOF": ("sgof", ("sg",), "first Sg of SGOF", "findMinGasSaturation"),
            "SWFN": ("sgfn", ("sg",), "first Sg of SGFN", "findMinGasSaturation")},
    "SGU": {"SWOF": ("sgof", ("sg",), "last Sg of SGOF", "findMaxGasSaturation"),
            "SWFN": ("sgfn", ("sg",), "last Sg of SGFN", "findMaxGasSaturation")},
    "SGCR": {"SWOF": ("sgof", ("sg", "krg"), "last Sg with Krg <= TOLCRIT", "findCriticalGas"),
             "SWFN": ("sgfn", ("sg", "krg"), "last Sg with Krg <= TOLCRIT", "findCriticalGas")},
    "SOWCR": {"SWOF": ("swof", ("sw", "krow"), "1 - (first Sw with Krow <= TOLCRIT)", "findCriticalOilWater"),
              "SWFN": ("sof3", ("so", "krow"), "last So with Krow <= TOLCRIT (SOF3)", "findCriticalOilWater")},
    "SOGCR": {"SWOF": ("sgof", ("sg", "krog"), "1 - (first Sg with Krog <= TOLCRIT + SWL)", "findCriticalOilGas"),
              "SWFN": ("sof3", ("so", "krog"), "last So with Krog <= TOLCRIT (SOF3)", "findCriticalOilGas")},
}
_MISSING = {"swof": "no_water_table_for_satnum", "swfn": "no_water_table_for_satnum",
            "sgof": "no_gas_table_for_satnum", "sgfn": "no_gas_table_for_satnum", "sof3": "no_oil_table_for_satnum"}
_FAMILY_TABLES = {"SWOF": ("swof", "sgof"), "SWFN": ("swfn", "sgfn", "sof3")}


def _finite(v) -> bool:
    return type(v) in (int, float) and math.isfinite(v)


def lower_bound(values, pred) -> int:
    """std::lower_bound(begin, end, tolcrit, pred): the first position for which pred(value) is false, found by
    the same binary search (on any sequence, sorted or not)."""
    first, count = 0, len(values)
    while count > 0:
        step = count // 2
        if pred(values[first + step]):
            first += step + 1
            count -= step + 1
        else:
            count = step
    return first


def critical_increasing(kr) -> int | None:
    """crit_sat_increasing_KR: the row of the last saturation with Kr <= TOLCRIT, or None where OPM's scan has no
    answer (asserts, or would read before the first row)."""
    i = lower_bound(kr, lambda k: not TOLCRIT < k)
    return None if i == len(kr) or i == 0 else i - 1


def critical_decreasing(kr) -> int | None:
    """crit_sat_decreasing_KR: the row of the first saturation with Kr <= TOLCRIT, or None (OPM asserts)."""
    i = lower_bound(kr, lambda k: k > TOLCRIT)
    return None if i == len(kr) else i


def _entry(name, family, state, reason, value=None, source_rows=(), *, ref, cell):
    table, _, definition, function = _DEFS[name][family]
    return {"state": state, "reason": reason, "value": None if value is None else cell(value), "unit": "fraction",
            "source_rows": [ref(t, r) for t, r in source_rows], "definition": definition,
            "opm_function": function}


def _endpoint(name, family, sub, swl, ref, typed, cell):
    table, columns, *_ = _DEFS[name][family]
    rows = sub[table]
    if not rows:
        return _entry(name, family, "not_applicable", _MISSING[table], ref=ref, cell=cell)
    sat = columns[0]
    bad = [{"row": ref(table, r), "column": c, "observed": typed(r[c])}
           for r in rows for c in columns if not _finite(r[c])]
    if name == "SOGCR" and family == "SWOF":
        if swl["state"] != "evaluated":
            out = _entry(name, family, swl["state"], swl["reason"], ref=ref, cell=cell)
            out["reason"] = "swl_" + swl["reason"] if swl["state"] == "not_evaluated" else swl["reason"]
            return out
    if bad:
        out = _entry(name, family, "not_evaluated", "invalid_input", ref=ref, cell=cell)
        out["invalid_cells"] = bad
        return out
    if len(columns) == 1:
        row = rows[0] if name in ("SWL", "SGL") else rows[-1]
        return _entry(name, family, "evaluated", "read_from_table", row[sat], [(table, row)], ref=ref, cell=cell)
    kr = [r[columns[1]] for r in rows]
    decreasing = family == "SWOF" and name in ("SOWCR", "SOGCR")
    i = critical_decreasing(kr) if decreasing else critical_increasing(kr)
    if i is None:
        return _entry(name, family, "not_evaluated", "no_immobile_state", ref=ref, cell=cell)
    row = rows[i]
    if name == "SOWCR" and family == "SWOF":
        return _entry(name, family, "evaluated", "derived_from_table", 1.0 - row[sat], [(table, row)],
                      ref=ref, cell=cell)
    if name == "SOGCR" and family == "SWOF":
        # OPM sums the saturations before subtracting from one (Sg + Swco == 1 gives exactly zero)
        return _entry(name, family, "evaluated", "derived_from_table", 1.0 - (row[sat] + swl["value"]["number"]),
                      [(table, row), *[(t, r) for t, r in swl["_rows"]]], ref=ref, cell=cell)
    return _entry(name, family, "evaluated", "read_from_table", row[sat], [(table, row)], ref=ref, cell=cell)


def evaluate(tables: dict, family: str, ref, typed, cell) -> list[dict]:
    """One record per SATNUM of the model's saturation family (SWOF or SWFN); an empty list for no tables or a
    mixed family, which OPM refuses (the presence rules report it). Rows are in key (saturation) order."""
    if family not in _FAMILY_TABLES:
        return []
    used = _FAMILY_TABLES[family]
    satnums = sorted({r["satnum"] for t in used for r in tables[t]
                      if type(r["satnum"]) is int and r["satnum"] >= 1})   # invalid keys: region-key rules
    out = []
    for s in satnums:
        sub = {t: [r for r in tables[t] if r["satnum"] == s] for t in used}
        values = {}
        swl = _endpoint("SWL", family, sub, None, ref, typed, cell)
        water = _DEFS["SWL"][family][0]
        swl["_rows"] = [(water, sub[water][0])] if swl["state"] == "evaluated" else []
        values["SWL"] = swl
        for name in ENDPOINTS[1:]:
            values[name] = _endpoint(name, family, sub, swl, ref, typed, cell)
        swl.pop("_rows")
        out.append({"satnum": typed(s), "family": family, "basis": "unscaled_table_endpoints",
                    "values": values, "simulator_constants": [dict(c) for c in SIMULATOR_CONSTANTS],
                    "definitions_source": SOURCE, "derived_by": DERIVED_BY})
    return out
