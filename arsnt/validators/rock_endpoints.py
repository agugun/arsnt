"""Unscaled saturation-table endpoints as OPM Flow derives them (#477, #479).

SWL, SWCR, SWU, SGL, SGCR, SGU, SOWCR and SOGCR (#477), and KRW, KRWR, KRG, KRGR, KRO, KRORW, KRORG, PCW and PCG
(#479: ``findMaxKrw``, ``findKrwr``, ``findMaxKrg``, ``findKrgr``, ``findMaxKro``, ``findKrorw``, ``findKrorg``,
``findMaxPcow``, ``findMaxPcog``, interpolating as ``Tables/TableColumn.cpp`` ``lookup``/``eval``) per SATNUM,
reproduced from opm-common
``opm/input/eclipse/EclipseState/Grid/SatfuncPropertyInitializers.cpp`` at commit
c5d350e7fa29e4515d72707c2092bb05928d5542 (``findMinWaterSaturation``, ``findMaxWaterSaturation``,
``findMinGasSaturation``, ``findMaxGasSaturation``, ``findCriticalWater``, ``findCriticalGas``,
``findCriticalOilWater``, ``findCriticalOilGas``). The critical-saturation scans are OPM's ``std::lower_bound``
(``crit_sat_increasing_KR`` / ``crit_sat_decreasing_KR``), reproduced step by step so a column that does not rise
or fall steadily gives what Flow's search gives. TOLCRIT is the simulator keyword's default; a deck's own TOLCRIT
or ENDSCALE arrays are not seen by a res version. A res version stores no phase list: phase activity is inferred
model-wide from the stored tables (#479), and an inactive phase's value is OPM's 0 inside dependent calculations
only.

Derived evidence only: no rule, threshold, ordering check or severity.
"""
from __future__ import annotations

import math

SOURCE = ("opm-common@c5d350e7fa29e4515d72707c2092bb05928d5542:"
          "opm/input/eclipse/EclipseState/Grid/SatfuncPropertyInitializers.cpp")
DERIVED_BY = "arsnt/validators/rock_endpoints.py::evaluate"
TOLCRIT = 1e-6            # OPM Flow keyword TOLCRIT, item VALUE, default
SIMULATOR_CONSTANTS = ({"name": "TOLCRIT", "value": TOLCRIT, "source": "OPM Flow keyword default"},)
SATURATION_ENDPOINTS = ("SWL", "SWCR", "SWU", "SGL", "SGCR", "SGU", "SOWCR", "SOGCR")
KR_PC_ENDPOINTS = ("KRW", "KRWR", "KRG", "KRGR", "KRO", "KRORW", "KRORG", "PCW", "PCG")
ENDPOINTS = (*SATURATION_ENDPOINTS, *KR_PC_ENDPOINTS)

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


def lookup(xs, x) -> tuple[int, float]:
    """TableColumn::lookup on an increasing column: (index1, weight1). At or beyond the largest value the row of
    that value, at or below the smallest the row of the smallest, otherwise OPM's interval bisection."""
    if x >= max(xs):
        return xs.index(max(xs)), 1.0
    if x <= min(xs):
        return xs.index(min(xs)), 1.0
    low, mid, high = 0, (len(xs) - 1) // 2, len(xs) - 1
    while low + 1 < high:
        if xs[mid] < x:
            low = mid
        else:
            high = mid
        mid = (high + low) // 2
    return mid, 1 - (x - xs[mid]) / (xs[mid + 1] - xs[mid])


def evaluate_at(ys, index) -> float:
    """TableColumn::eval."""
    i, w1 = index
    value = ys[i] * w1
    if w1 < 1.0:
        value += (1 - w1) * ys[i + 1]
    return value


# endpoint: (OPM function, phase it belongs to, {family: definition})
_KR_PC = {
    "KRW": ("findMaxKrw", "water", {"SWOF": "last Krw of SWOF", "SWFN": "last Krw of SWFN"}),
    "KRWR": ("findKrwr", "water", {"SWOF": "Krw at Sw = 1 - (SOWCR + SGL)", "SWFN": "Krw at Sw = 1 - (SOWCR + SGL)"}),
    "KRG": ("findMaxKrg", "gas", {"SWOF": "last Krg of SGOF", "SWFN": "last Krg of SGFN"}),
    "KRGR": ("findKrgr", "gas", {"SWOF": "Krg at Sg = 1 - (SOGCR + SWL)", "SWFN": "Krg at Sg = 1 - (SOGCR + SWL)"}),
    "KRO": ("findMaxKro", "oil", {"SWOF": "first Krow of SWOF (first Krog of SGOF without water)",
                                  "SWFN": "last Krow of SOF3 (water and gas active; otherwise SOF2)"}),
    "KRORW": ("findKrorw", "water", {"SWOF": "Krow at Sw = SWCR + SGL",
                                     "SWFN": "SOF3 Krow at So = 1 - SWCR - SGL (gas active; otherwise SOF2)"}),
    "KRORG": ("findKrorg", "gas", {"SWOF": "Krog at Sg = SGCR",
                                   "SWFN": "SOF3 Krog at So = 1 - SGCR - SWL (water active; otherwise SOF2)"}),
    "PCW": ("findMaxPcow", "water", {"SWOF": "first Pcow of SWOF", "SWFN": "first Pcow of SWFN"}),
    "PCG": ("findMaxPcog", "gas", {"SWOF": "last Pcog of SGOF", "SWFN": "last Pcog of SGFN"}),
}
_WATER_TABLE = {"SWOF": "swof", "SWFN": "swfn"}
_GAS_TABLE = {"SWOF": "sgof", "SWFN": "sgfn"}
# read endpoints: (phase side, column, row picked)
_READ = {"KRW": ("water", "krw", -1), "PCW": ("water", "pcow", 0), "KRG": ("gas", "krg", -1),
         "PCG": ("gas", "pcog", -1)}


class _Missing(Exception):
    def __init__(self, state, reason, invalid=None):
        super().__init__(reason)
        self.state, self.reason, self.invalid = state, reason, invalid


def _dependency(name, sat, sub, family, phases, ref):
    """(value, source row references) OPM uses for a #477 endpoint inside another calculation: 0 for an inactive
    phase's connate or critical saturation, the evaluated endpoint otherwise. Raises _Missing (not_evaluated)."""
    if name in ("SWL", "SWCR") and not phases["water"] or name in ("SGL", "SGCR") and not phases["gas"]:
        return 0.0, []
    if name == "SOGCR" and family == "SWOF" and not phases["water"]:
        # findCriticalOilGas with Swco = 0 (water inactive); #477's own SOGCR entry stays not applicable
        rows = sub["sgof"]
        if any(not (_finite(r["sg"]) and _finite(r["krog"])) for r in rows):
            raise _Missing("not_evaluated", "sogcr_invalid_input")
        i = critical_decreasing([r["krog"] for r in rows])
        if i is None:
            raise _Missing("not_evaluated", "sogcr_no_immobile_state")
        return 1.0 - (rows[i]["sg"] + 0.0), [ref("sgof", rows[i])]
    e = sat[name]
    if e["state"] != "evaluated":
        raise _Missing("not_evaluated", f"{name.lower()}_{e['reason']}")
    return e["value"]["number"], list(e["source_rows"])


def _plan(name, family, phases):
    """(table, x column or None, y column, picked row or None, dependencies) as OPM chooses them."""
    water, gas = _WATER_TABLE[family], _GAS_TABLE[family]
    if name in _READ:
        side, y, pick = _READ[name]
        return (water if side == "water" else gas), None, y, pick, ()
    if name == "KRO":
        if family == "SWOF":
            return ("swof", None, "krow", 0, ()) if phases["water"] else ("sgof", None, "krog", 0, ())
        if not (phases["water"] and phases["gas"]):
            raise _Missing("not_evaluated", "sof2_not_stored")
        return "sof3", None, "krow", -1, ()
    if name == "KRWR":
        return water, "sw", "krw", None, ("SOWCR", "SGL")
    if name == "KRGR":
        return gas, "sg", "krg", None, ("SOGCR", "SWL")
    if name == "KRORW":
        if family == "SWOF":
            return "swof", "sw", "krow", None, ("SWCR", "SGL")
        if not phases["gas"]:
            raise _Missing("not_evaluated", "sof2_not_stored")
        return "sof3", "so", "krow", None, ("SWCR", "SGL")
    if family == "SWOF":                                   # KRORG
        return "sgof", "sg", "krog", None, ("SGCR",)
    if not phases["water"]:
        raise _Missing("not_evaluated", "sof2_not_stored")
    return "sof3", "so", "krog", None, ("SGCR", "SWL")


def _argument(name, family, v):
    """OPM's lookup argument, in its order of arithmetic."""
    if name == "KRWR":
        return 1.0 - (v["SOWCR"] + v["SGL"])
    if name == "KRGR":
        return 1.0 - (v["SOGCR"] + v["SWL"])
    if name == "KRORW":
        return v["SWCR"] + v["SGL"] if family == "SWOF" else 1.0 - v["SWCR"] - v["SGL"]
    return v["SGCR"] if family == "SWOF" else 1.0 - v["SGCR"] - v["SWL"]      # KRORG


def _kr_pc(name, family, sub, sat, phases, ref, typed, cell, unit):
    function, phase, definitions = _KR_PC[name]

    def entry(state, reason, value=None, column=None, refs=(), interpolation=None, depends_on=(), invalid=None):
        out = {"state": state, "reason": reason, "value": None if value is None else cell(value),
               "unit": unit(column) if column else None, "source_rows": list(refs),
               "definition": definitions[family], "opm_function": function, "depends_on": list(depends_on)}
        if interpolation is not None:
            out["interpolation"] = interpolation
        if invalid:
            out["invalid_cells"] = invalid
        return out

    try:
        if phase != "oil" and not phases[phase]:
            raise _Missing("not_applicable", f"{phase}_phase_inactive")
        table, x_col, y_col, pick, deps = _plan(name, family, phases)
        rows = sub[table]
        if not rows:
            raise _Missing("not_applicable", _MISSING[table])
        values = {d: _dependency(d, sat, sub, family, phases, ref) for d in deps}
        columns = (y_col,) if x_col is None else (x_col, y_col)
        bad = [{"row": ref(table, r), "column": c, "observed": typed(r[c])}
               for r in rows for c in columns if not _finite(r[c])]
        if bad:
            raise _Missing("not_evaluated", "invalid_input", bad)
    except _Missing as m:
        return entry(m.state, m.reason, invalid=m.invalid)
    if x_col is None:
        row = rows[pick]
        return entry("evaluated", "read_from_table", row[y_col], y_col, [ref(table, row)])
    x = _argument(name, family, {d: values[d][0] for d in deps})
    index = lookup([r[x_col] for r in rows], x)
    i, w1 = index
    refs = [ref(table, rows[i])] + ([ref(table, rows[i + 1])] if w1 < 1.0 else [])
    for d in deps:
        refs += values[d][1]
    return entry("evaluated", "interpolated_from_table", evaluate_at([r[y_col] for r in rows], index), y_col,
                 refs, {"argument": cell(x), "argument_column": x_col, "weight1": w1}, deps)


def phase_activity(tables: dict, family: str) -> dict:
    """Model-wide, from the stored tables of the family (a res version stores no phase list)."""
    return {"water": bool(tables[_WATER_TABLE[family]]), "gas": bool(tables[_GAS_TABLE[family]]), "oil": True,
            "basis": "inferred_from_stored_tables"}


def evaluate(tables: dict, family: str, ref, typed, cell, unit=lambda column: None) -> list[dict]:
    """One record per SATNUM of the model's saturation family (SWOF or SWFN); an empty list for no tables or a
    mixed family, which OPM refuses (the presence rules report it). Rows are in key (saturation) order. ``unit``
    labels a stored column (Kr dimensionless, Pc bar or psi)."""
    if family not in _FAMILY_TABLES:
        return []
    used = _FAMILY_TABLES[family]
    phases = phase_activity(tables, family)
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
        for name in SATURATION_ENDPOINTS[1:]:
            values[name] = _endpoint(name, family, sub, swl, ref, typed, cell)
        swl.pop("_rows")
        for name in KR_PC_ENDPOINTS:
            values[name] = _kr_pc(name, family, sub, values, phases, ref, typed, cell, unit)
        out.append({"satnum": typed(s), "family": family, "basis": "unscaled_table_endpoints",
                    "phase_activity": dict(phases), "values": values, "simulator_constants": [dict(c) for c in SIMULATOR_CONSTANTS],
                    "definitions_source": SOURCE, "derived_by": DERIVED_BY})
    return out
