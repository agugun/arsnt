"""Excel lab report: template generator and reader.

Sheets: Info, Composition, Separator, CCE, DL, Viscosity. Saturation pressure lives in Info.
Reading returns a fluid_input dict plus a list of gaps (missing required or recommended data).
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from ..pvt.scn import complete_scn, scn_number

COMPONENT_NAMES = {  # lab name -> NeqSim name
    "N2": "nitrogen", "CO2": "CO2", "H2S": "H2S", "C1": "methane", "C2": "ethane", "C3": "propane",
    "IC4": "i-butane", "NC4": "n-butane", "IC5": "i-pentane", "NC5": "n-pentane", "C6": "n-hexane",
}
INFO_FIELDS = [
    ("sample_name", "Sample or well/test name", True),
    ("reservoir_temperature_c", "Reservoir temperature, degC", True),
    ("saturation_pressure_bar", "Measured saturation (bubble) pressure, bar", True),
    ("unit_system", "METRIC, or FIELD: degF, psia, scf/stb, rb/stb, lb/ft3 (converted to METRIC on reading)", True),
    ("pressure_reference", "absolute (default) or gauge: how every pressure in this workbook is given; "
                           "gauge adds 1.01325 bar to each", False),
    ("salinity_ppm", "Formation water salinity, ppm (blank if unknown: PVTW then uses fresh water, and says so)", False),
    ("p_min_bar", "Lowest table pressure, bar", False),
    ("p_max_bar", "Highest table pressure, bar", False),
    ("measured_gor_sm3_sm3", "Separator test GOR, sm3/sm3", False),
    ("measured_bo_fb", "Separator test Bo at bubble point, rm3/sm3", False),
    ("measured_api", "Stock-tank oil API", False),
]
P_HEAD = "Pressure (bar; absolute, or gauge with pressure_reference = gauge)"
SHEETS = {
    "Separator": ["Stage", P_HEAD, "Temperature (degC)"],
    "CCE": [P_HEAD, "Relative volume (V/Vsat)"],
    "DL": [P_HEAD, "Rs (sm3/sm3)", "Bo (rm3/sm3)", "Oil density (kg/m3)"],
    "Viscosity": [P_HEAD, "Oil viscosity (cP)"],
}
# FIELD workbooks (#156): the Info fields whose unit differs, by their FIELD names; the sheets' columns in FIELD
FIELD_INFO = {"reservoir_temperature_c": ("reservoir_temperature_f", "Reservoir temperature, degF"),
              "saturation_pressure_bar": ("saturation_pressure_psia", "Measured saturation (bubble) pressure, psia"),
              "p_min_bar": ("p_min_psia", "Lowest table pressure, psia"),
              "p_max_bar": ("p_max_psia", "Highest table pressure, psia"),
              "measured_gor_sm3_sm3": ("measured_gor_scf_stb", "Separator test GOR, scf/stb"),
              "measured_bo_fb": ("measured_bo_fb", "Separator test Bo at bubble point, rb/stb")}
P_HEAD_FIELD = "Pressure (psia; absolute, or psig with pressure_reference = gauge)"
SHEETS_FIELD = {
    "Separator": ["Stage", P_HEAD_FIELD, "Temperature (degF)"],
    "CCE": [P_HEAD_FIELD, "Relative volume (V/Vsat)"],
    "DL": [P_HEAD_FIELD, "Rs (scf/stb)", "Bo (rb/stb)", "Oil density (lb/ft3)"],
    "Viscosity": [P_HEAD_FIELD, "Oil viscosity (cP)"],
}
COMPOSITION_HEAD = ["Component (N2, CO2, H2S, C1-C6; then C7, C8 ... as the report lists them; last the plus fraction, "
                    "e.g. C7+ or C10+)", "Mol %", "MW (g/mol; C7 and heavier)", "SG (C7 and heavier)"]
P_ATM = 1.01325
_HEAD = Font(bold=True)
_FILL = PatternFill("solid", fgColor="DDEBF7")


def _header(ws, cols):
    ws.append(cols)
    for c in ws[1]:
        c.font, c.fill = _HEAD, _FILL
    for i, _ in enumerate(cols):
        ws.column_dimensions[chr(65 + i)].width = 28


def _f(c: float) -> float:
    return c * 1.8 + 32.0


def _c(f: float | None) -> float | None:
    return None if f is None else (f - 32.0) / 1.8


# A template filled with its example (`--example`) says so in the workbook's properties, and a study's data load
# refuses it: the example is demo data, never a study's lab data (#252)
EXAMPLE_MARK = "arsnt template example: demo values, not measured"


def mark_example(wb) -> None:
    wb.properties.keywords = EXAMPLE_MARK
    wb.properties.subject = EXAMPLE_MARK


def is_template_example(path: str | Path) -> bool:
    """A workbook written by `arsnt fluid template --example` or `arsnt res template --example` (or a copy)."""
    try:
        wb = load_workbook(path, read_only=True)
    except Exception:  # noqa: BLE001  (not a workbook)
        return False
    try:
        return EXAMPLE_MARK in {wb.properties.keywords, wb.properties.subject}
    finally:
        wb.close()


def write_template(path: str | Path, example: bool = False, unit_system: str = "METRIC") -> Path:
    """Create the lab report template. example=True fills in the built-in demo oil. unit_system FIELD: the Info
    fields and sheets in degF, psia, scf/stb, rb/stb and lb/ft3 (#156)."""
    from ..data.units import PSI
    field = str(unit_system).upper() == "FIELD"
    wb = Workbook()
    ws = wb.active
    ws.title = "Info"
    _header(ws, ["Field", "Value", "Description"])
    demo = {"sample_name": "DEMO-1", "reservoir_temperature_c": 100, "saturation_pressure_bar": 131.7,
            "unit_system": "METRIC", "pressure_reference": "absolute", "salinity_ppm": 30000, "p_min_bar": 20,
            "p_max_bar": 400}
    if field:
        demo.update(unit_system="FIELD", reservoir_temperature_c=_f(100), saturation_pressure_bar=131.7 / PSI,
                    p_min_bar=20 / PSI, p_max_bar=400 / PSI)
    for key, desc, req in INFO_FIELDS:
        name, desc = FIELD_INFO[key] if field and key in FIELD_INFO else (key, desc)
        ws.append([name, demo.get(key) if example else None, desc + (" (required)" if req else "")])
    ws = wb.create_sheet("Composition")
    _header(ws, COMPOSITION_HEAD)
    from ..pvt.defaults import DEFAULT_COMPOSITION
    inv = {v: k for k, v in COMPONENT_NAMES.items()}
    for lab in ["N2", "CO2", "H2S", "C1", "C2", "C3", "iC4", "nC4", "iC5", "nC5", "C6"]:
        mol = DEFAULT_COMPOSITION.get(COMPONENT_NAMES[lab.upper()], 0.0) if example else None
        ws.append([lab, mol])
    ws.append(["C7+", 46.0 if example else None, 220.0 if example else None, 0.86 if example else None])
    for name, cols in (SHEETS_FIELD if field else SHEETS).items():
        ws = wb.create_sheet(name)
        _header(ws, cols)
        if name == "Separator" and example:
            ws.append([1, 30.0 / PSI, _f(40.0)] if field else [1, 30.0, 40.0])
            ws.append([2, 1.01325 / PSI, _f(15.56)] if field else [2, 1.01325, 15.56])
    if example:
        mark_example(wb)
    wb.save(path)
    return Path(path)


def _num(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _rows(ws, ncols):
    out = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        vals = [_num(x) for x in r[:ncols]]
        if all(v is not None for v in vals):
            out.append(vals)
    return out


def read_lab_report(path: str | Path) -> tuple[dict, list[dict]]:
    """Read the workbook into a fluid_input dict and a list of gaps {severity, item, message}."""
    wb = load_workbook(path, data_only=True)
    gaps: list[dict] = []

    def gap(sev, item, msg):
        gaps.append({"severity": sev, "item": item, "message": msg})

    missing = [s for s in ["Info", "Composition", *SHEETS] if s not in wb.sheetnames]
    if missing:
        gap("required", "sheets", f"missing sheets: {', '.join(missing)} (use the template)")
        return {}, gaps

    from ..data.units import LB_FT3, PSI, SCF_PER_STB
    info = {}
    for row in wb["Info"].iter_rows(min_row=2, values_only=True):
        if row and row[0]:
            info[str(row[0]).strip()] = row[1]
    # a field's name says its unit: one given by its FIELD name is converted to its METRIC one (#156)
    to_metric = {"reservoir_temperature_f": _c, "saturation_pressure_psia": lambda v: v * PSI,
                 "p_min_psia": lambda v: v * PSI, "p_max_psia": lambda v: v * PSI,
                 "measured_gor_scf_stb": lambda v: v * SCF_PER_STB}
    for key, (fname, _) in FIELD_INFO.items():
        if fname != key and info.get(fname) not in (None, "") and info.get(key) in (None, ""):
            v = _num(info[fname])
            info[key] = None if v is None else to_metric[fname](v)
    for key, desc, req in INFO_FIELDS:
        if req and info.get(key) in (None, ""):
            gap("required", key, f"{desc} is missing")
    unit = str(info.get("unit_system") or "METRIC").strip().upper()
    if unit not in ("METRIC", "FIELD"):
        gap("required", "unit_system", f"unit_system must be METRIC or FIELD, not {info.get('unit_system')}")
    field = unit == "FIELD"
    if field:
        gap("recommended", "unit_system", "the workbook is in FIELD (degF, psia, scf/stb, lb/ft3): converted to "
                                          "METRIC (degC, bar, sm3/sm3, kg/m3)")
    p_ = (lambda v: v * PSI) if field else (lambda v: v)          # the sheets' pressures in bar

    ref = str(info.get("pressure_reference") or "absolute").strip().lower()
    if ref not in ("absolute", "gauge"):
        gap("required", "pressure_reference", f"pressure_reference must be absolute or gauge, not '{ref}'")
    dp = P_ATM if ref == "gauge" else 0.0
    if dp:
        gap("recommended", "pressure_reference",
            f"pressures given as gauge: {P_ATM} bar added to every pressure in the workbook")

    comp, scn, plus = {}, [], None
    for row in wb["Composition"].iter_rows(min_row=2, values_only=True):
        if not row or row[0] is None:
            continue
        name, mol = str(row[0]).strip(), _num(row[1])
        if mol is None or mol == 0:
            continue
        up = name.upper()
        mw, sg = (_num(row[2]) if len(row) > 2 else None), (_num(row[3]) if len(row) > 3 else None)
        if up.endswith("+"):
            n = scn_number(up[:-1]) or (30 if up[:-1] == "C30" else None)
            if n is None:
                gap("required", "plus_fraction", f"unknown plus fraction '{name}' (use C7+ ... C30+)")
            elif plus:
                gap("required", "plus_fraction", f"two plus fractions: {plus['name']}+ and {name}")
            else:
                plus = {"name": up[:-1], "mol_percent": mol, "mw_g_mol": mw, "sg": sg}
        elif up in COMPONENT_NAMES:
            comp[COMPONENT_NAMES[up]] = mol
        elif scn_number(up):
            if any(r["name"] == up for r in scn):
                gap("required", "composition", f"{up} is listed twice")
            scn.append({"name": up, "mol_percent": mol, "mw_g_mol": mw, "sg": sg})
        else:
            gap("required", "composition", f"unknown component '{name}' (use N2, CO2, H2S, C1-C6, "
                                           f"C7 ... C29, and one plus fraction such as C7+ or C10+)")
    scn.sort(key=lambda r: scn_number(r["name"]))
    total = sum(comp.values()) + sum(r["mol_percent"] for r in scn) + (plus["mol_percent"] if plus else 0)
    if not comp:
        gap("required", "composition", "composition is empty")
    elif not 99.0 <= total <= 101.0:
        gap("required", "composition", f"composition sums to {total:.2f} mol %, expected 100")
    if not plus:
        gap("required", "plus_fraction", "the plus fraction (C7+, or C10+ after C7-C9, ...) with mol %, MW and SG "
                                         "is missing")
    else:
        if plus["mw_g_mol"] is None or plus["sg"] is None:
            gap("required", "plus_fraction", f"{plus['name']}+ needs the lab's MW and SG (no generalized value is "
                                             f"used for the plus fraction)")
        n_plus = 30 if plus["name"] == "C30" else scn_number(plus["name"])
        after = [r["name"] for r in scn if n_plus is not None and scn_number(r["name"]) >= n_plus]
        if after:
            gap("required", "composition", f"{', '.join(after)} listed with the plus fraction {plus['name']}+; "
                                           f"single carbon numbers must be lighter than the plus fraction")
        elif n_plus is not None and scn and [scn_number(r["name"]) for r in scn] != list(range(7, n_plus)):
            gap("required", "composition", f"{plus['name']}+ needs every single carbon number from C7 to "
                                           f"C{n_plus - 1}; listed: {', '.join(r['name'] for r in scn)}")
        elif n_plus is not None and n_plus > 7 and not scn:
            gap("required", "composition", f"{plus['name']}+ needs the single carbon numbers C7 to C{n_plus - 1}")
    for line in complete_scn(scn)[1]:
        gap("recommended", "composition", line)

    stages = [{"pressure": p_(p) + dp, "temperature": _c(t) if field else t} for _, p, t in _rows(wb["Separator"], 3)]
    if not stages:
        gap("required", "separator", "field separator stages are missing")
    cce = [{"pressure": p_(p) + dp, "relative_volume": rv} for p, rv in _rows(wb["CCE"], 2)]
    dl = [{"pressure": p_(p) + dp, "rs": rs * SCF_PER_STB if field else rs, "bo": bo,
           "oil_density": d * LB_FT3 if field else d} for p, rs, bo, d in _rows(wb["DL"], 4)]
    visc = [{"pressure": p_(p) + dp, "mu_o": mu} for p, mu in _rows(wb["Viscosity"], 2)]
    for name, data in (("CCE", cce), ("DL", dl), ("Viscosity", visc)):
        if not data:
            gap("recommended", name, f"no {name} data: the model can't be checked against it")

    absolute = lambda v: None if v is None else v + dp  # noqa: E731
    psat = absolute(_num(info.get("saturation_pressure_bar")))
    fluid_input = {
        "sample_name": info.get("sample_name"),
        "temperature_c": _num(info.get("reservoir_temperature_c")),
        "psat_lab": psat,
        "unit_system": "METRIC",
        "salinity_ppm": _num(info.get("salinity_ppm")),   # blank stays blank
        "p_min": absolute(_num(info.get("p_min_bar"))),
        "p_max": absolute(_num(info.get("p_max_bar"))),
        "composition": comp,
        "scn_fractions": scn,
        "plus_fraction": plus,
        "separator_stages": stages,
        "measured": {k: _num(info.get(k)) for k in ("measured_gor_sm3_sm3", "measured_bo_fb", "measured_api")},
        "cce": cce, "dl": dl, "viscosity": visc,
        "source_file": str(Path(path).resolve()),
    }
    if fluid_input["salinity_ppm"] is None:
        gap("recommended", "salinity_ppm", "salinity not given; PVTW at 0 ppm (fresh water)")
    if fluid_input["p_min"] is None and psat:
        gap("recommended", "p_min_bar", "lowest table pressure not given; will use 10% of Psat")
    if fluid_input["p_max"] is None and psat:
        gap("recommended", "p_max_bar", "highest table pressure not given; will use 3 x Psat")
    return fluid_input, gaps
