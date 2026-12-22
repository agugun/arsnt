"""Lab SCAL observations (#495): the SCAL workbook's optional LabSeries and LabPoints sheets, their structural checks,
and the rows stored with a res version (rock_lab_series, rock_lab_points). Lab data is evidence beside the model: it
never becomes or changes the SWOF/SGOF rows.

  LabSeries  one row per sample x system x branch x basis: Series ID, Sample ID, SATNUM (explicit, never inferred),
             Rock type, Well, Depth, System (water-oil | gas-oil), Branch (drainage | imbibition), Basis (raw |
             corrected), Correction, Test method, Conditions (laboratory | reservoir), Fluid pair, Temperature,
             Pressure, Normalisation
  LabPoints  Series ID, S (Sw for water-oil, Sg for gas-oil), kr water or gas, kr oil, Pc

The spec form (``scal_lab``) keeps the workbook's values and unit system; the build stores them in the res version's
unit system (depth m/ft, temperature degC/degF, pressure bar/psia, Pc bar/psi) and records the source unit system.
Checks are structural only (#495): no engineering threshold."""
from __future__ import annotations

import math
from pathlib import Path

from ..deck.units import SYSTEMS, factor

SYSTEM = ("water-oil", "gas-oil")
BRANCH = ("drainage", "imbibition")
BASIS = ("raw", "corrected")
CONDITIONS = ("laboratory", "reservoir")
SHEETS = ("LabSeries", "LabPoints")

# (spec key, header, required)
SERIES_COLS = [
    ("series_id", "Series ID", True), ("sample_id", "Sample ID", True), ("satnum", "SATNUM", True),
    ("rock_type", "Rock type", False), ("well", "Well", False), ("depth", "Depth (m or ft)", False),
    ("system", "System (water-oil or gas-oil)", True), ("branch", "Branch (drainage or imbibition)", True),
    ("basis", "Basis (raw or corrected)", True), ("correction", "Correction", False),
    ("test_method", "Test method (SS, USS, centrifuge, ...)", False),
    ("conditions", "Conditions (laboratory or reservoir)", True),
    ("fluid_pair", "Fluid pair (oil-brine, air-brine, ...)", False),
    ("temperature", "Temperature (degC or degF)", False), ("pressure", "Pressure (bar or psia)", False),
    ("normalisation", "Normalisation", False),
]
POINT_COLS = [("series_id", "Series ID"), ("s", "S (Sw or Sg)"), ("kr", "kr water or gas"),
              ("kr_oil", "kr oil"), ("pc", "Pc (bar or psi)")]
CHOICES = {"system": SYSTEM, "branch": BRANCH, "basis": BASIS, "conditions": CONDITIONS}
NUMBERS = ("depth", "temperature", "pressure")
TEXT = ("sample_id", "rock_type", "well", "correction", "test_method", "fluid_pair", "normalisation")
# a point's kr columns by system: (water or gas, oil)
KR = {"water-oil": ("krw", "krow"), "gas-oil": ("krg", "krog")}


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _number(v):
    """A finite number, None when blank, or the original value when it isn't one (a required gap)."""
    if _blank(v):
        return None
    if isinstance(v, bool):
        return v
    try:
        x = float(v)
    except (TypeError, ValueError):
        return v
    return x if math.isfinite(x) else v


def _is_number(v) -> bool:
    return type(v) in (int, float) and math.isfinite(v)


# ------------------------------------------------------------------ workbook
def write_sheets(wb, header, example: bool = False) -> None:
    """The two lab sheets in a SCAL workbook template; example=True: one water-oil and one gas-oil series."""
    ws = wb.create_sheet("LabSeries")
    header(ws, [h for _, h, _ in SERIES_COLS], width=20)
    if example:
        ws.append(["P7-WO-D", "Plug 7", 1, "Good sand", "W-1", 2512.4, "water-oil", "drainage", "raw", None,
                   "USS", "laboratory", "oil-brine", 20, 1.01, "none"])
        ws.append(["P7-GO-D", "Plug 7", 1, "Good sand", "W-1", 2512.4, "gas-oil", "drainage", "raw", None,
                   "centrifuge", "laboratory", "gas-oil", 20, 1.01, "none"])
    ws = wb.create_sheet("LabPoints")
    header(ws, [h for _, h in POINT_COLS], width=18)
    if example:
        for s, kr, kro, pc in [(0.2, 0.0, 0.95, 2.5), (0.35, 0.03, 0.4, 0.9), (0.55, 0.15, 0.08, 0.2),
                               (0.7, 0.28, 0.0, 0.0)]:
            ws.append(["P7-WO-D", s, kr, kro, pc])
        for s, kr, kro in [(0.0, 0.0, 0.9), (0.2, 0.12, 0.3), (0.5, 0.6, 0.02)]:
            ws.append(["P7-GO-D", s, kr, kro, None])


def read_lab(path: str | Path, unit_system: str | None, satnums) -> tuple[dict | None, list[dict]]:
    """The workbook's lab sheets in the spec form (None when it has neither sheet) and their gaps. unit_system: the
    workbook's (from Info); satnums: its rock types' SATNUMs."""
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    have = [s for s in SHEETS if s in wb.sheetnames]
    if not have:
        return None, []
    if len(have) == 1:
        return None, [{"severity": "required", "item": "lab sheets",
                       "message": f"{have[0]} without {[s for s in SHEETS if s not in have][0]}: give both lab "
                                  "sheets, or neither"}]
    series, points = [], []
    for n, row in enumerate(wb["LabSeries"].iter_rows(min_row=2, values_only=True), start=2):
        if not row or all(_blank(x) for x in row):
            continue
        row = list(row) + [None] * (len(SERIES_COLS) - len(row))
        s = {k: row[i] for i, (k, _, _) in enumerate(SERIES_COLS)}
        series.append({**s, "source_sheet": "LabSeries", "source_row": n})
    for n, row in enumerate(wb["LabPoints"].iter_rows(min_row=2, values_only=True), start=2):
        if not row or all(_blank(x) for x in row):
            continue
        row = list(row) + [None] * (len(POINT_COLS) - len(row))
        points.append({**{k: row[i] for i, (k, _) in enumerate(POINT_COLS)}, "source_sheet": "LabPoints",
                       "source_row": n})
    if not series and not points:       # the template's empty sheets: no lab data
        return None, []
    lab = normalise({"unit_system": unit_system, "series": series, "points": points})
    return lab, check(lab, satnums)


# ------------------------------------------------------------------ spec form and checks
def normalise(lab: dict) -> dict:
    """Text trimmed and choices lower-cased, numbers as floats (a value that isn't one is kept, for its gap)."""
    def series(s):
        out = dict(s)
        out["series_id"] = None if _blank(s.get("series_id")) else str(s["series_id"]).strip()
        for k in TEXT:
            out[k] = None if _blank(s.get(k)) else str(s[k]).strip()
        for k in CHOICES:
            out[k] = None if _blank(s.get(k)) else str(s[k]).strip().lower()
        for k in NUMBERS:
            out[k] = _number(s.get(k))
        sat = _number(s.get("satnum"))
        out["satnum"] = int(sat) if _is_number(sat) and float(sat).is_integer() else sat
        return out

    def point(p):
        out = dict(p)
        out["series_id"] = None if _blank(p.get("series_id")) else str(p["series_id"]).strip()
        for k in ("s", "kr", "kr_oil", "pc"):
            out[k] = _number(p.get(k))
        return out

    return {"unit_system": lab.get("unit_system"), "series": [series(s) for s in lab.get("series") or []],
            "points": [point(p) for p in lab.get("points") or []]}


def _where(x, sheet):
    return f"{x.get('source_sheet') or sheet} row {x['source_row']}" if x.get("source_row") else sheet


def check(lab: dict, satnums) -> list[dict]:
    """Structural gaps of a normalised lab block: 'required' ones refuse it (#495). satnums: the rock types'."""
    gaps = []

    def gap(sev, item, msg):
        gaps.append({"severity": sev, "item": item, "message": msg})

    if lab.get("unit_system") not in SYSTEMS:
        gap("required", "lab unit_system", "the lab sheets need the workbook's unit_system, METRIC or FIELD")
    ids, satnums = {}, set(satnums or ())
    for s in lab["series"]:
        at = _where(s, "LabSeries")
        sid = s["series_id"]
        for k, h, req in SERIES_COLS:
            if req and s.get(k) is None:
                gap("required", at, f"{at}: {h} is required")
        if sid is not None:
            if sid in ids:
                gap("required", at, f"{at}: series {sid!r} is given twice (also {ids[sid]})")
            ids[sid] = at
        sat = s.get("satnum")
        if sat is not None and not (type(sat) is int and sat >= 1):
            gap("required", at, f"{at}: SATNUM {sat!r} must be an integer >= 1")
        elif sat is not None and sat not in satnums:
            gap("required", at, f"{at}: SATNUM {sat} is not among the rock types {sorted(satnums)}")
        for k, allowed in CHOICES.items():
            if s.get(k) is not None and s[k] not in allowed:
                gap("required", at, f"{at}: {k} {s[k]!r} must be one of {', '.join(allowed)}")
        for k in NUMBERS:
            if s.get(k) is not None and not _is_number(s[k]):
                gap("required", at, f"{at}: {k} {s[k]!r} is not a number")
        missing = [h.split(" (")[0] for k, h, req in SERIES_COLS if not req and s.get(k) is None
                   and k in ("well", "depth", "test_method", "fluid_pair", "temperature", "pressure")]
        if missing and sid is not None:
            gap("recommended", at, f"{at}: series {sid!r} has no {', '.join(missing)}")
    by_id = {s["series_id"]: s for s in lab["series"] if s["series_id"] is not None}
    used = set()
    for p in lab["points"]:
        at = _where(p, "LabPoints")
        sid = p["series_id"]
        if sid is None or sid not in by_id:
            gap("required", at, f"{at}: series {sid!r} is not in LabSeries")
            continue
        used.add(sid)
        if p["s"] is None:
            gap("required", at, f"{at}: S is required")
        for k in ("s", "kr", "kr_oil", "pc"):
            if p[k] is not None and not _is_number(p[k]):
                gap("required", at, f"{at}: {k} {p[k]!r} is not a number")
        if _is_number(p["s"]) and not 0 <= p["s"] <= 1:
            gap("required", at, f"{at}: S {p['s']} must be within 0-1")
        if p["kr"] is None and p["kr_oil"] is None and p["pc"] is None:
            gap("required", at, f"{at}: the point has no kr and no Pc")
    for sid, s in by_id.items():
        if sid not in used:
            gap("recommended", _where(s, "LabSeries"), f"{_where(s, 'LabSeries')}: series {sid!r} has no points")
    return gaps


# ------------------------------------------------------------------ stored rows
def rows(lab: dict, unit_system: str) -> tuple[list[dict], list[dict]]:
    """rock_lab_series and rock_lab_points rows in unit_system (the res version's), from a checked lab block."""
    src = lab["unit_system"]

    def conv(v, q):
        return None if v is None else v * factor(q, src, unit_system)

    def temp(v):
        if v is None or src == unit_system:
            return v
        return (v - 32) / 1.8 if unit_system == "METRIC" else v * 1.8 + 32

    series = []
    for s in lab["series"]:
        series.append({
            "series_id": s["series_id"], "sample_id": s["sample_id"], "satnum": s["satnum"],
            "rock_type": s["rock_type"], "well": s["well"], "depth": conv(s["depth"], "depth"),
            "system": s["system"], "branch": s["branch"], "basis": s["basis"], "correction": s["correction"],
            "test_method": s["test_method"], "conditions": s["conditions"], "fluid_pair": s["fluid_pair"],
            "temperature": temp(s["temperature"]), "pressure": conv(s["pressure"], "pressure"),
            "normalisation": s["normalisation"], "source_unit_system": src,
            "source_sheet": s.get("source_sheet") or "spec", "source_row": s.get("source_row")})
    system = {s["series_id"]: s["system"] for s in lab["series"]}
    points, seq = [], {}
    for p in lab["points"]:
        sid = p["series_id"]
        seq[sid] = seq.get(sid, 0) + 1
        kr, oil = KR[system[sid]]
        row = {"series_id": sid, "seq": seq[sid], "saturation": p["s"], "krw": None, "krow": None, "krg": None,
               "krog": None, "pc": conv(p["pc"], "pressure"), "source_sheet": p.get("source_sheet") or "spec",
               "source_row": p.get("source_row")}
        row[kr], row[oil] = p["kr"], p["kr_oil"]
        points.append(row)
    return series, points


def from_spec(scal_lab, satnums, unit_system: str) -> tuple[list[dict], list[dict], list[dict]]:
    """A res spec's scal_lab as stored rows, with its gaps (the build refuses required ones). None: no rows."""
    if scal_lab is None:
        return [], [], []
    if not isinstance(scal_lab, dict):
        return [], [], [{"severity": "required", "item": "scal_lab", "message": "scal_lab must be an object"}]
    lab = normalise(scal_lab)
    gaps = check(lab, satnums)
    if any(g["severity"] == "required" for g in gaps):
        return [], [], gaps
    series, points = rows(lab, unit_system)
    return series, points, gaps
