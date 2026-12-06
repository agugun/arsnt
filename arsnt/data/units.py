"""The units of a study's input data (#156).

The models ARSNT builds from a study's data are METRIC (m, sm3, bar, degC). Input data may come in FIELD units (ft,
stb, Mscf, psia, degF): a column says its unit in its name ("TVDSS (ft)", "Oil [stb]", "bhp_psia"), a LAS file in
its curve units, a workbook or geo.json in its unit_system; what says nothing is in the study's unit system. All of
it is converted to METRIC when the study's data is loaded, and what was converted is said.
"""
from __future__ import annotations

import re

import pandas as pd

M_PER_FT = 0.3048
STB = 0.158987294928          # m3 in a barrel
SCF = 0.028316846592          # m3 in a cubic foot
PSI = 0.0689475729316836      # bar in a psi
P_ATM = 1.01325               # bar
SCF_PER_STB = SCF / STB       # scf/stb -> sm3/sm3 is x this (0.1781)
LB_FT3 = 16.01846337          # kg/m3 in a lb/ft3

# unit as written (lower case, first word) -> (quantity, factor, offset): metric = value x factor + offset
UNIT = {
    **{u: ("length", 1.0, 0.0) for u in ("m", "metre", "meter", "metres", "meters")},
    **{u: ("length", M_PER_FT, 0.0) for u in ("ft", "feet", "foot", "f")},
    **{u: ("volume", 1.0, 0.0) for u in ("sm3", "m3", "rm3")},
    **{u: ("liquid", STB, 0.0) for u in ("stb", "bbl", "rb")},
    **{u: ("liquid", 1e3 * STB, 0.0) for u in ("mstb", "mbbl")},
    **{u: ("liquid", 1e6 * STB, 0.0) for u in ("mmstb", "mmbbl")},
    **{u: ("gas", SCF, 0.0) for u in ("scf", "cf")},
    **{u: ("gas", 1e3 * SCF, 0.0) for u in ("mscf", "mcf")},
    **{u: ("gas", 1e6 * SCF, 0.0) for u in ("mmscf", "mmcf")},
    **{u: ("pressure", 1.0, 0.0) for u in ("bar", "bara", "barsa")},
    "barg": ("pressure", 1.0, P_ATM),
    **{u: ("pressure", PSI, 0.0) for u in ("psi", "psia")},
    "psig": ("pressure", PSI, P_ATM),
    "kpa": ("pressure", 0.01, 0.0), "mpa": ("pressure", 10.0, 0.0),
}
# what a column holds, and its unit when nothing says, per unit system
QUANTITY = {**{c: "length" for c in ("x", "y", "tvd", "md", "top_md", "bottom_md", "ref_depth", "kb", "diameter")},
            **{c: "liquid" for c in ("oil", "water", "water_inj")}, **{c: "gas" for c in ("gas", "gas_inj")},
            **{c: "pressure" for c in ("bhp", "thp")}, "rate": "rate"}
DEFAULT = {"METRIC": {"length": "m", "liquid": "sm3", "gas": "sm3", "pressure": "bar"},
           "FIELD": {"length": "ft", "liquid": "stb", "gas": "mscf", "pressure": "psia"}}
METRIC_NAME = {"length": "m", "liquid": "sm3", "gas": "sm3", "volume": "sm3", "pressure": "bar"}
GAS_CONTROLS = {"GRAT"}


def unit_of(written: str | None) -> tuple[str, float, float] | None:
    """'Stb/d', 'm TVDSS', 'psia' -> (quantity, factor, offset); None when not a unit ARSNT converts."""
    if not written:
        return None
    u = re.split(r"[\s,;]+", str(written).strip().lower())[0]
    u = re.sub(r"/(d|day)$", "", u)            # a rate converts as its volume
    return UNIT.get(u)


def _fits(quantity: str, unit_quantity: str) -> bool:
    return unit_quantity == quantity or (unit_quantity == "volume" and quantity in ("liquid", "gas"))


def _say(cols: list[str], unit: str, quantity: str) -> str:
    return f"{', '.join(cols)} in {unit}, converted to {METRIC_NAME[quantity]}"


def to_metric(df: pd.DataFrame, unit_system: str | None, where: str, phases: dict | None = None
              ) -> tuple[pd.DataFrame, list[str], list[str]]:
    """A canonical table (its units in attrs["units"]) -> (the table in METRIC, notes on what was converted,
    problems that stop it loading). A column with no unit of its own is in the study's unit system. phases: well
    name -> its phase, for a controls table's rate (a gas injector's RATE is gas)."""
    system = (unit_system or "METRIC").upper()
    given = dict(df.attrs.get("units") or {})
    out = df.copy()
    out.attrs = dict(df.attrs)
    said: dict[tuple[str, str], list[str]] = {}
    problems: list[str] = []
    for col in [c for c in out.columns if c in QUANTITY]:
        q = QUANTITY[col]
        written = given.get(col)
        if q == "rate":
            problems += _rate(out, written, system, where, said, phases or {})
            continue
        u = unit_of(written) if written else unit_of(DEFAULT[system][q])
        if u is None:
            problems.append(f"{where}: {col} is in {written}, a unit ARSNT doesn't convert: give it in "
                            f"{DEFAULT['METRIC'][q]} or {DEFAULT['FIELD'][q]}")
            continue
        uq, factor, offset = u
        if not _fits(q, uq):
            problems.append(f"{where}: {col} is in {written}, not a unit of {q}")
            continue
        if factor != 1.0 or offset:
            out[col] = pd.to_numeric(out[col], errors="coerce") * factor + offset
            said.setdefault((written or DEFAULT[system][q], q, bool(written)), []).append(col)
    notes = [f"{where}: {_say(cols, unit, q)}" + ("" if own else f" (no unit given: the study's {system})")
             for (unit, q, own), cols in said.items()]
    return out, notes, problems


def _rate(df: pd.DataFrame, written: str | None, system: str, where: str, said: dict, phases: dict) -> list[str]:
    """A controls table's target rate: liquid (stb/d, sm3/d) or gas (Mscf/d, sm3/d) by the row's control."""
    ctl = df["control"].astype(str).str.upper() if "control" in df else pd.Series("", index=df.index)
    wells = df["well_name"].astype(str) if "well_name" in df else pd.Series("", index=df.index)
    gas = ctl.isin(GAS_CONTROLS) | ((ctl == "RATE") & wells.map(lambda w: str(phases.get(w) or "").upper() == "GAS").astype(bool))
    rate = pd.to_numeric(df["rate"], errors="coerce")
    problems = []
    for q, rows in (("liquid", ~gas), ("gas", gas)):
        if not (rows & rate.notna()).any():
            continue
        u = unit_of(written) if written else unit_of(DEFAULT[system][q])
        if u is None:
            return [f"{where}: rate is in {written}, a unit ARSNT doesn't convert: give it in sm3/d, stb/d or Mscf/d"]
        uq, factor, _ = u
        if not _fits(q, uq):
            problems.append(f"{where}: rate is in {written}, but {int((rows & rate.notna()).sum())} row(s) are "
                            f"{q} rates ({'GRAT, or RATE of a gas injector' if q == 'gas' else 'ORAT, WRAT, LRAT, RESV or RATE'}"
                            f"): give those in a {q} unit, or the rates in sm3/d")
            continue
        if factor != 1.0:
            rate = rate.where(~rows, rate * factor)
            said.setdefault(((written or DEFAULT[system][q]) + ("" if written else "/d"), q, bool(written)),
                            []).append(f"{q} rates")
    df["rate"] = rate
    return problems


# ---------------------------------------------------------------- geo.json
def spec_to_metric(spec: dict, unit_system: str) -> tuple[dict, list[str]]:
    """geo.json in FIELD (its own "units", else the study's): lengths in ft, pressures in psia, compressibility in
    1/psi, aquifer volumes in stb and productivity in stb/d/psi -> METRIC. Returns (spec, notes)."""
    system = str(spec.get("units") or unit_system or "METRIC").upper()
    out = {k: v for k, v in spec.items() if k != "units"}
    if system != "FIELD":
        return out, []
    ft, notes = lambda v: None if v is None else v * M_PER_FT, []  # noqa: E731
    psia = lambda v: None if v is None else v * PSI                 # noqa: E731
    per_psi = lambda v: None if v is None else v / PSI              # noqa: E731

    def conv(d: dict, rules: dict) -> dict:
        return {k: (rules[k](v) if k in rules and isinstance(v, (int, float)) else v) for k, v in d.items()}

    if isinstance(out.get("areal"), dict):
        out["areal"] = conv(out["areal"], dict.fromkeys(("x0", "y0", "dx", "dy", "margin"), ft))
    if "min_thickness" in out:
        out["min_thickness"] = ft(out["min_thickness"])
    contact = {"datum_depth": ft, "owc_depth": ft, "goc_depth": ft, "datum_pressure": psia}
    c = out.get("contacts")
    if c is not None:
        out["contacts"] = [conv(x, contact) for x in c] if isinstance(c, list) else conv(c, contact)
    r = out.get("rock")
    if r is not None:
        rules = {"p_ref": psia, "cr": per_psi}
        out["rock"] = [conv(x, rules) for x in r] if isinstance(r, list) else conv(r, rules)
    if isinstance(out.get("aquifers"), list):
        rules = {"ct": per_psi, "water_volume": lambda v: v * STB, "productivity_index": lambda v: v * STB / PSI,
                 "inner_radius": ft, "thickness": ft, "datum_depth": ft, "init_pressure": psia}
        out["aquifers"] = [conv(a, rules) for a in out["aquifers"]]
    if out.get("scal") is not None:
        out["scal"] = scal_to_metric(out["scal"])
    notes.append("geo.json in FIELD: areal x0, y0, dx, dy and contact depths in ft, pressures in psia, "
                 "compressibilities in 1/psi, aquifer volumes in stb: converted to METRIC")
    return out, notes


def scal_to_metric(scal):
    """SCAL rock types with Pc in psi -> Pc in bar (Corey parameters have no units)."""
    def one(t: dict) -> dict:
        t = dict(t)
        for tab, pc in (("swof", "pcow"), ("sgof", "pcog")):
            if t.get(tab):
                t[tab] = [{**r, pc: r[pc] * PSI} if r.get(pc) is not None else r for r in t[tab]]
        return t
    return [one(t) for t in scal] if isinstance(scal, list) else one(scal)


# ---------------------------------------------------------------- LAS
DEPTH_CURVES = {"DEPT", "DEPTH", "MD", "TVD", "TVDSS", "TVDRKB"}
POROSITY_PERCENT = {"%", "pu", "p.u.", "percent"}


def las_to_metric(df: pd.DataFrame, units: dict[str, str | None]) -> tuple[pd.DataFrame, list[str]]:
    """A LAS table (depth index first, a column per curve; units: mnemonic -> unit) -> depths in m, porosity as a
    fraction. Returns (table, notes)."""
    out, notes = df.copy(), []
    feet = [c for c in out.columns if (c == out.columns[0] or c in DEPTH_CURVES)
            and str(units.get(c) or "").strip().lower() in ("ft", "f", "feet", "foot")]
    for c in feet:
        out[c] = out[c] * M_PER_FT
    if feet:
        notes.append(f"{', '.join(feet)} in ft, converted to m")
    from ..geo.build import CURVES
    pct = [c for c in out.columns if c in CURVES["phi"] and str(units.get(c) or "").strip().lower() in POROSITY_PERCENT]
    for c in pct:
        out[c] = out[c] / 100.0
    if pct:
        notes.append(f"{', '.join(pct)} in %, converted to a fraction")
    return out, notes


def las_frame(las) -> tuple[pd.DataFrame, list[str]]:
    """A lasio file -> its table in METRIC (depth index first, mnemonics upper case) and the notes."""
    df = las.df().reset_index()
    df.columns = [str(c).upper() for c in df.columns]
    units = {str(c.mnemonic).upper(): c.unit for c in las.curves}
    return las_to_metric(df, units)


__all__ = ["to_metric", "spec_to_metric", "scal_to_metric", "las_frame", "las_to_metric", "unit_of", "M_PER_FT",
           "STB", "SCF", "PSI", "P_ATM", "SCF_PER_STB", "LB_FT3"]
