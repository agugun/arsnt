"""Existing res QC notebook SCAL and ROCK diagnostics for the rock QC dataset (#471).

The derived end points are ``notebooks.res_qc_lib.end_points`` itself, on the SWOF/SGOF shape
``core.satfun.swof_sgof`` gives (the SWFN/SGFN/SOF3 family through SOF3 interpolation, as the notebook loads
it). The diagnostics restate ``scal_checks`` and ``rock_checks`` with the notebook's own constants
(``MOBILE_WARN``, ``KRO_TOL``, ``CR_RANGE``) and status on a violation. They are QC-report diagnostics,
not validator gates, and not engineering acceptance criteria.

One difference is deliberate: the notebook runs ``end_points`` over every SATNUM at once, so a SATNUM with SWOF
but no SGOF, in a model where another SATNUM has SGOF, compares against NaN and is reported as a warning. Here
each SATNUM is projected on its own and those two checks are not applicable for it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from ..core.satfun import swof_sgof
from ..notebooks import res_qc_lib as nb

SOURCE = "arsnt/notebooks/res_qc_lib.py"
_SAT = ("swof", "sgof", "swfn", "sgfn", "sof3")
_USED = {"swof": ("sw", "krw", "krow", "pcow"), "sgof": ("sg", "krg", "krog", "pcog"),
         "swfn": ("sw", "krw", "pcow"), "sgfn": ("sg", "krg", "pcog"), "sof3": ("so", "krow", "krog")}
SGOF_ROOM = 1e-6      # scal_checks: last Sg <= 1 - Swc + 1e-6
PC_STEP = 1e-12       # scal_checks: Pcow steps <= 1e-12


@dataclass(frozen=True)
class Diagnostic:
    rule_id: str
    check: str                 # the notebook's check label (SATNUM/region prefix omitted)
    criterion: str
    status_on_violation: str   # the notebook's status when the criterion is not met
    constants: tuple = ()
    table: str | None = None
    version: int = 1
    family: str = "notebook"


RULES = (
    Diagnostic("rock.notebook.scal.swof_present", "SWOF present", "end points can be read (SWOF-shaped rows exist)",
               "fail", table="swof"),
    Diagnostic("rock.notebook.scal.mobile_oil_window", "mobile oil window",
               "1 - Swc - Sorw >= MOBILE_WARN", "warn", (("MOBILE_WARN", nb.MOBILE_WARN),), "swof"),
    Diagnostic("rock.notebook.scal.kro_connate", "kro at connate water, SWOF and SGOF",
               "|SWOF krow at Swc - SGOF krog at Sg 0| <= KRO_TOL", "warn", (("KRO_TOL", nb.KRO_TOL),), "sgof"),
    Diagnostic("rock.notebook.scal.sgof_within_room", "SGOF ends within 1 - Swc",
               "last SGOF Sg <= 1 - Swc + 1e-6", "warn", (("tolerance", SGOF_ROOM),), "sgof"),
    Diagnostic("rock.notebook.scal.pcow_trend", "Pcow does not rise with Sw",
               "every Pcow step <= 1e-12 as Sw rises", "warn", (("tolerance", PC_STEP),), "swof"),
    Diagnostic("rock.notebook.rock.cr_range", "compressibility in the usual range",
               "CR_RANGE low <= cr <= CR_RANGE high for the stored unit system", "warn",
               (("CR_RANGE", {k: list(v) for k, v in nb.CR_RANGE.items()}),), "rock"),
)
_BY_ID = {r.rule_id: r for r in RULES}


def _finite(v):
    return type(v) in (int, float) and math.isfinite(v)


def _float(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)


def _satnum_tables(tables, satnum, used):
    # the notebook picks the family for the whole model (core.satfun.family), not per SATNUM
    return {t: [r for r in tables[t] if r["satnum"] == satnum] if t in used else [] for t in _SAT}


def _invalid(sub, ref, typed):
    return [{"row": ref(t, r), "column": c, "observed": typed(r[c])} for t in _SAT for r in sub[t]
            for c in _USED[t] if not _finite(r[c])]


def evaluate(tables: dict, family: str, unit_system: str, ref, typed) -> tuple[list, list]:
    """(end point records, outcome tuples (rule, scope, applicability, result, reason, evidence, status))."""
    basis = ("SWFN/SGFN with krow/krog interpolated from SOF3 (core.satfun.swof_sgof)" if family == "SWFN"
             else "stored SWOF/SGOF rows")
    used = ("swfn", "sgfn", "sof3") if family == "SWFN" else ("swof", "sgof")
    satnums = sorted({r["satnum"] for t in used for r in tables[t]
                      if type(r["satnum"]) is int and r["satnum"] >= 1})   # invalid keys: region-key rules
    endpoints, out = [], []
    invalid_groups = 0
    for s in satnums:
        sub = _satnum_tables(tables, s, used)
        bad = _invalid(sub, ref, typed)
        swof, sgof = swof_sgof(sub) if not bad else ([], [])
        if not bad and not swof:
            continue   # end_points iterates over SATNUMs with SWOF-shaped rows only
        if bad and not (sub["swof"] or sub["swfn"]):
            continue
        invalid_groups += bool(bad)
        scope = {"satnum": typed(s)}
        rows = [ref(t, r) for t in _SAT for r in sub[t]]
        if bad:
            for rule in RULES[1:5]:
                out.append((rule, scope, "applicable", "not_evaluated", "invalid_input",
                            {"invalid_cells": bad, "rows": rows}, None))
            continue
        ep = nb.end_points({"swof": pd.DataFrame(swof), "sgof": pd.DataFrame(sgof)}).to_dict("records")[0]
        rec = {k: _float(v) for k, v in ep.items() if k != "satnum"}
        has_sgof = "kro_sgof" in ep
        endpoints.append({"satnum": typed(s), "basis": basis, "derived_by": f"{SOURCE}::end_points",
                          "values": {k: rec.get(k) for k in ("swc", "sorw", "krw_at_sorw", "kro_swof", "mobile_oil",
                                                             "pc_max", "pc_at_max_sw", "sgc", "sg_max", "kro_sgof",
                                                             "sorg")},
                          "sgof_present": has_sgof, "source_rows": rows})
        mob = ep["mobile_oil"]
        ok = not mob < nb.MOBILE_WARN
        out.append((_BY_ID["rock.notebook.scal.mobile_oil_window"], scope, "applicable", "pass" if ok else "fail",
                    "condition_met" if ok else "below_constant",
                    {"mobile_oil": float(mob), "swc": float(ep["swc"]), "sorw": float(ep["sorw"]),
                     "constant": nb.MOBILE_WARN}, None if ok else "warn"))
        if has_sgof:
            d = abs(ep["kro_swof"] - ep["kro_sgof"])
            ok = d <= nb.KRO_TOL
            out.append((_BY_ID["rock.notebook.scal.kro_connate"], scope, "applicable", "pass" if ok else "fail",
                        "condition_met" if ok else "above_tolerance",
                        {"kro_swof": float(ep["kro_swof"]), "kro_sgof": float(ep["kro_sgof"]),
                         "absolute_difference": float(d), "tolerance": nb.KRO_TOL}, None if ok else "warn"))
            room = 1 - ep["swc"]
            ok = ep["sg_max"] <= room + SGOF_ROOM
            out.append((_BY_ID["rock.notebook.scal.sgof_within_room"], scope, "applicable", "pass" if ok else "fail",
                        "condition_met" if ok else "beyond_room",
                        {"sg_max": float(ep["sg_max"]), "one_minus_swc": float(room), "tolerance": SGOF_ROOM},
                        None if ok else "warn"))
        else:
            for rid in ("rock.notebook.scal.kro_connate", "rock.notebook.scal.sgof_within_room"):
                out.append((_BY_ID[rid], scope, "not_applicable", "not_applicable", "no_sgof_table_for_satnum",
                            {}, None))
        pcow = [r["pcow"] for r in sorted(swof, key=lambda r: r["sw"])]
        rises = [[a, b] for a, b in zip(pcow, pcow[1:]) if not b - a <= PC_STEP]
        out.append((_BY_ID["rock.notebook.scal.pcow_trend"], scope, "applicable", "fail" if rises else "pass",
                    "rises" if rises else "condition_met",
                    {"first_pcow": float(pcow[0]), "last_pcow": float(pcow[-1]), "rising_steps": rises,
                     "tolerance": PC_STEP}, "warn" if rises else None))
    present = _BY_ID["rock.notebook.scal.swof_present"]
    evidence = {"satnums_with_end_points": len(endpoints), "satnums_with_invalid_input": invalid_groups}
    if endpoints:
        out.insert(0, (present, {}, "applicable", "pass", "condition_met", evidence, None))
    elif invalid_groups:
        out.insert(0, (present, {}, "applicable", "not_evaluated", "invalid_input", evidence, None))
    else:
        out.insert(0, (present, {}, "applicable", "fail", "no_swof_rows", evidence, "fail"))
    lo, hi = nb.CR_RANGE.get(unit_system, nb.CR_RANGE["METRIC"])
    unit = "1/psi" if unit_system == "FIELD" else "1/bar"
    cr_rule = _BY_ID["rock.notebook.rock.cr_range"]
    for r in tables["rock"]:
        scope = {"region": typed(r["region"])}
        if not _finite(r["cr"]):
            out.append((cr_rule, scope, "applicable", "not_evaluated", "invalid_input",
                        {"row": ref("rock", r), "observed": typed(r["cr"])}, None))
            continue
        ok = lo <= r["cr"] <= hi
        out.append((cr_rule, scope, "applicable", "pass" if ok else "fail", "condition_met" if ok else "outside_range",
                    {"row": ref("rock", r), "cr": r["cr"], "low": lo, "high": hi, "unit": unit},
                    None if ok else "warn"))
    return endpoints, out
