"""Raw data for a small study, the way an engineer might hand it over: an example lab report, tops and LAS logs,
and well tables in one workbook with non-standard column names."""
from pathlib import Path

import pandas as pd

from arsnt.fluid.excel import write_template
from tests.test_geo_modeler import SPEC, write_inputs


def as_lab_data(path) -> Path:
    """The template's example, used here as a study's lab data: without the example mark a study's load refuses
    (#252). Only the tests do this; ARSNT has no way to clear it."""
    from openpyxl import load_workbook
    wb = load_workbook(path)
    wb.properties.keywords = wb.properties.subject = None
    wb.save(path)
    return Path(path)


def write_raw(inbox: Path, *, with_logs: bool = True, with_spec: bool = True, controls_date: str = "2026-01-01",
              rates: tuple[float, float] = (300, 350)) -> None:
    """controls_date: when the wells' (prediction) controls start; later than the start when history comes first.
    rates: the producer's oil rate and the injector's water rate under those controls."""
    inbox.mkdir(parents=True, exist_ok=True)
    as_lab_data(write_template(inbox / "PVT lab report WELL-A.xlsx", example=True))
    tops, logs = write_inputs(inbox)
    pd.read_csv(tops).rename(columns={"well_name": "WELL", "x": "EASTING", "y": "NORTHING", "tvd": "TVDSS",
                                      "surface": "HORIZON"}).to_csv(inbox / "picks.csv", index=False)
    Path(tops).unlink()
    if not with_logs:
        for p in logs:
            Path(p).unlink()
    if with_spec:
        import json
        (inbox / "grid.json").write_text(json.dumps(SPEC))
    wells = pd.DataFrame([{"WELL": "P1", "Type": "PRODUCER", "Phase": "OIL", "Easting": 1700, "Northing": 1700,
                           "Datum": 2000},
                          {"WELL": "I1", "Type": "INJECTOR", "Phase": "WATER", "Easting": 300, "Northing": 300,
                           "Datum": 2000}])
    surveys = pd.DataFrame([{"Well": w, "MD": md, "X": x, "Y": y, "TVD": md}
                            for w, x, y in (("P1", 1700, 1700), ("I1", 300, 300)) for md in (0.0, 2200.0)])
    perfs = pd.DataFrame([{"Well": "P1", "Date": "2026-01-01", "MD_TOP": 2018, "MD_BOTTOM": 2066},
                          {"Well": "I1", "Date": "2026-01-01", "MD_TOP": 2004, "MD_BOTTOM": 2052}])
    ctl = pd.DataFrame([{"Well": "P1", "Date": controls_date, "Control": "ORAT", "Rate": rates[0], "BHP": 100},
                        {"Well": "I1", "Date": controls_date, "Control": "RATE", "Rate": rates[1], "BHP": 350}])
    with pd.ExcelWriter(inbox / "well data.xlsx") as x:
        wells.to_excel(x, sheet_name="Wells", index=False)
        surveys.to_excel(x, sheet_name="Deviation", index=False)
        perfs.to_excel(x, sheet_name="Perfs", index=False)
        ctl.to_excel(x, sheet_name="Controls", index=False)
    (inbox / "notes.txt").write_text("call the geologist about zone 2")
    (inbox / "mystery.bin").write_bytes(b"\x00\x01")


def load_raw(con, name: str, **kw) -> dict:
    """Write the raw data into the study's inbox and load it (the data manager's job)."""
    from arsnt.core import studies
    from arsnt.data.load import load
    write_raw(Path(studies._study(con, name)["folder"]) / "inbox", **kw)
    return load(con, name)


def shift_logs(inbox: Path, dz: float) -> None:
    """Move the LAS samples dz down: the example logs have samples on the zone boundaries, where a rounding
    difference decides which layer a sample is in."""
    import lasio
    for p in sorted(inbox.glob("*.las")):
        las = lasio.read(str(p))
        las["DEPT"] = las["DEPT"] + dz
        las.write(str(p), version=2)


def write_raw_field(inbox: Path, **kw) -> None:
    """write_raw, in FIELD units (to_field)."""
    write_raw(inbox, **kw)
    to_field(inbox)


def to_field(inbox: Path) -> None:
    """The study's data written by write_raw, in FIELD units, as a FIELD field hands it over (#156): tops, wellheads,
    perforations and geo.json in ft and psia with no unit said (the study's unit system says it); the surveys as
    Petrel exports a well path (Z negative, and TVD from the KB), the BHP limits and the LAS depths say their units;
    porosity in %; target rates in stb/d; the lab report in the FIELD template (degF, psia)."""
    import json

    import lasio

    from arsnt.data.units import M_PER_FT, PSI, STB
    ft = lambda v: v / M_PER_FT  # noqa: E731
    as_lab_data(write_template(inbox / "PVT lab report WELL-A.xlsx", example=True, unit_system="FIELD"))
    t = pd.read_csv(inbox / "picks.csv")
    t[["EASTING", "NORTHING", "TVDSS"]] = ft(t[["EASTING", "NORTHING", "TVDSS"]])
    t.to_csv(inbox / "picks.csv", index=False)
    for p in sorted(inbox.glob("*.las")):
        las = lasio.read(str(p))
        out = lasio.LASFile()
        out.well.WELL.value = las.well.WELL.value
        out.append_curve("DEPT", ft(las["DEPT"]), unit="ft")
        for c in las.curves[1:]:
            pct = c.mnemonic == "PHIE"
            out.append_curve(c.mnemonic, las[c.mnemonic] * (100 if pct else 1), unit="%" if pct else c.unit)
        out.write(str(p), version=2)
    g = json.loads((inbox / "grid.json").read_text())
    g["areal"] = {k: (ft(v) if k in ("x0", "y0", "dx", "dy") else v) for k, v in g["areal"].items()}
    g["contacts"] = {k: (v / PSI if k == "datum_pressure" else ft(v)) for k, v in g["contacts"].items()}
    (inbox / "grid.json").write_text(json.dumps(g))
    x = pd.read_excel(inbox / "well data.xlsx", sheet_name=None)
    w, s, pf, c = x["Wells"], x["Deviation"], x["Perfs"], x["Controls"]
    w[["Easting", "Northing", "Datum"]] = ft(w[["Easting", "Northing", "Datum"]].astype(float))
    # as Petrel exports a well path: Z, the elevation (negative down), and TVD from the KB, which isn't used
    s = pd.DataFrame({"Well": s["Well"], "MD (ft)": ft(s["MD"].astype(float)), "X (ft)": ft(s["X"].astype(float)),
                      "Y (ft)": ft(s["Y"].astype(float)), "Z (ft)": -ft(s["TVD"].astype(float)),
                      "TVD (ft)": ft(s["TVD"].astype(float) + 25.0)})
    pf[["MD_TOP", "MD_BOTTOM"]] = ft(pf[["MD_TOP", "MD_BOTTOM"]].astype(float))
    c = c.assign(Rate=c["Rate"] / STB, BHP=c["BHP"] / PSI).rename(columns={"Rate": "Rate (stb/d)",
                                                                         "BHP": "BHP (psia)"})
    with pd.ExcelWriter(inbox / "well data.xlsx") as xw:
        for name, df in (("Wells", w), ("Deviation", s), ("Perfs", pf), ("Controls", c)):
            df.to_excel(xw, sheet_name=name, index=False)
