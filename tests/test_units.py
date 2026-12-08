"""A study's data in FIELD units (#156): converted to METRIC on loading, so FIELD inputs give the same models as their
METRIC equivalents; what can't be converted is refused, and what was converted is said."""
import math
import re
import shutil
from pathlib import Path

import pandas as pd
import pytest

from arsnt.data.load import canonical
from arsnt.data.units import M_PER_FT, PSI, SCF, STB, las_to_metric, scal_to_metric, spec_to_metric, to_metric
from arsnt.fluid.excel import read_lab_report, write_template
from tests.study_start import start_study


def test_columns_convert_by_their_unit_or_the_study_s():
    df = canonical(pd.DataFrame({"Well": ["A"], "MD (ft)": [1000.0], "TVD_m": [300.0], "X": [3280.84], "Y": [0.0]}))
    out, notes, problems = to_metric(df, "FIELD", "dev.csv")
    assert not problems
    assert out["md"][0] == pytest.approx(304.8) and out["tvd"][0] == 300.0          # tvd_m says metres
    assert out["x"][0] == pytest.approx(1000.0, rel=1e-6)                           # no unit: the study's ft
    assert any("md in ft" in n for n in notes) and any("the study's FIELD" in n for n in notes)
    same, notes, _ = to_metric(df.drop(columns="md"), "METRIC", "dev.csv")
    assert same["x"][0] == 3280.84 and not notes                                    # METRIC: nothing to convert


def test_production_and_pressures():
    df = canonical(pd.DataFrame({"Well": ["A"], "Date": ["2026-01"], "Oil (stb)": [1000.0], "Gas (Mscf)": [500.0],
                                 "BHP (psig)": [100.0]}))
    out, _, problems = to_metric(df, "METRIC", "prod.xlsx")
    assert not problems
    assert out["oil"][0] == pytest.approx(1000 * STB) and out["gas"][0] == pytest.approx(500e3 * SCF)
    assert out["bhp"][0] == pytest.approx(100 * PSI + 1.01325)                      # gauge -> absolute
    out, _, _ = to_metric(canonical(pd.DataFrame({"Well": ["A"], "Oil": [1.0], "Gas": [1.0]})), "FIELD", "p")
    assert out["oil"][0] == pytest.approx(STB) and out["gas"][0] == pytest.approx(1e3 * SCF)   # stb, Mscf


def test_unknown_and_wrong_units_are_refused():
    _, _, problems = to_metric(canonical(pd.DataFrame({"Well": ["A"], "Oil (kbbl)": [1.0]})), "METRIC", "p.csv")
    assert problems and "kbbl" in problems[0]
    _, _, problems = to_metric(canonical(pd.DataFrame({"Well": ["A"], "Gas (stb)": [1.0]})), "METRIC", "p.csv")
    assert problems and "not a unit of gas" in problems[0]


def test_control_rates_by_phase():
    ctl = canonical(pd.DataFrame({"Well": ["P", "G", "I"], "Date": ["2026-01-01"] * 3,
                                  "Control": ["ORAT", "GRAT", "RATE"], "Rate": [100.0, 1000.0, 50.0]}))
    out, _, problems = to_metric(ctl, "FIELD", "ctl", phases={"I": "GAS"})
    assert not problems
    assert list(out["rate"]) == pytest.approx([100 * STB, 1000e3 * SCF, 50e3 * SCF])   # stb/d, Mscf/d, Mscf/d
    ctl = canonical(pd.DataFrame({"Well": ["P", "G"], "Date": ["2026-01-01"] * 2, "Control": ["ORAT", "GRAT"],
                                  "Rate (stb/d)": [100.0, 1000.0]}))
    _, _, problems = to_metric(ctl, "METRIC", "ctl")
    assert problems and "1 row(s) are gas rates" in problems[0]


def test_las_depth_and_porosity_percent():
    df = pd.DataFrame({"DEPT": [1000.0], "PHIE": [25.0], "PERM": [100.0]})
    out, notes = las_to_metric(df, {"DEPT": "FT", "PHIE": "%", "PERM": "mD"})
    assert out["DEPT"][0] == pytest.approx(304.8) and out["PHIE"][0] == 0.25 and out["PERM"][0] == 100.0
    assert len(notes) == 2
    same, notes = las_to_metric(df, {"DEPT": "M", "PHIE": "v/v"})
    assert same.equals(df) and not notes


def test_geo_spec_and_scal():
    spec = {"areal": {"x0": 1000.0, "dx": 100.0, "nx": 10}, "contacts": {"datum_depth": 6000.0, "datum_pressure": 3000.0},
            "rock": {"p_ref": 3000.0, "cr": 4e-6}}
    out, notes = spec_to_metric(spec, "FIELD")
    assert out["areal"] == {"x0": pytest.approx(304.8), "dx": pytest.approx(30.48), "nx": 10}
    assert out["contacts"]["datum_pressure"] == pytest.approx(3000 * PSI) and notes
    assert out["rock"]["cr"] == pytest.approx(4e-6 / PSI)
    metric, notes = spec_to_metric({**spec, "units": "METRIC"}, "FIELD")          # its own units win
    assert metric["areal"]["x0"] == 1000.0 and not notes and "units" not in metric
    t = scal_to_metric([{"satnum": 1, "swof": [{"sw": 0.2, "krw": 0, "krow": 1, "pcow": 10.0}, {"sw": 1, "krw": 1,
                                                                                               "krow": 0}]}])
    assert t[0]["swof"][0]["pcow"] == pytest.approx(10 * PSI) and "pcow" not in t[0]["swof"][1]


def test_field_lab_report_reads_as_the_metric_one(tmp_path):
    m, gm = read_lab_report(write_template(tmp_path / "m.xlsx", example=True))
    f, gf = read_lab_report(write_template(tmp_path / "f.xlsx", example=True, unit_system="FIELD"))
    assert [g for g in gf if g["item"] != "unit_system"] == gm
    assert any(g["item"] == "unit_system" and "FIELD" in g["message"] for g in gf)
    for k in ("temperature_c", "psat_lab", "p_min", "p_max"):
        assert f[k] == pytest.approx(m[k], rel=1e-9), k
    for a, b in zip(f["separator_stages"], m["separator_stages"]):
        assert a == pytest.approx(b, rel=1e-9)


# ---------------------------------------------------------------- the same study, METRIC and FIELD
_NUM = re.compile(r"^(\d+\*)?(-?\d+(\.\d*)?([eE][-+]?\d+)?)$")


def _deck_tokens(path: Path) -> list[str]:
    """The deck's words with its INCLUDEs read in (their paths differ between the workspaces)."""
    out = []
    lines = iter(path.read_text().splitlines())
    for line in lines:
        if line.strip() == "INCLUDE":
            inc = next(lines).strip().split("'")[1]
            out += _deck_tokens(Path(inc))
            continue
        out += line.split("--")[0].split()
    return out


def _same(a: list[str], b: list[str]) -> list[str]:
    diff = []
    for i, (x, y) in enumerate(zip(a, b)):
        mx, my = _NUM.match(x), _NUM.match(y)
        if mx and my and mx.group(1) == my.group(1):
            if not math.isclose(float(mx.group(2)), float(my.group(2)), rel_tol=1e-5, abs_tol=1e-6):
                diff.append(f"token {i}: {x} != {y}")
        elif x != y:
            diff.append(f"token {i}: {x} != {y}")
    return diff + ([f"{len(a)} tokens != {len(b)}"] if len(a) != len(b) else [])


def _study(cfg, root: Path, unit_system: str, writer) -> tuple[Path, list[dict]]:
    from dataclasses import replace

    from arsnt.cli import _study_build
    from arsnt.core import db
    from arsnt.data import store
    from arsnt.servers.data_server import DataService, wrap
    t = replace(cfg, database=root / "opm.db", file_store=root / "files", auto_approve=True)
    db.init_db(t.database)
    for sub in ("inbox", "qc"):
        (t.file_store / sub).mkdir(parents=True, exist_ok=True)
    call = lambda prof, tool, **k: wrap(DataService(prof, t), tool)(**k)  # noqa: E731
    con = db.connect(t.database)
    st = start_study(t, name="UNITS", requirement="FIELD and METRIC give one model", years=1,
              report="monthly", start_date="2026-01-01", unit_system=unit_system)
    writer(Path(st["study"]["folder"]) / "inbox")
    call("data", "start_task", name="UNITS")
    assert call("data", "load_study_data", name="UNITS")["all_ready"]
    issues = store.issues(con, "UNITS")
    call("data", "complete_task", name="UNITS", result={})
    for kind in ("geo", "res", "fluid", "well"):
        call(kind, "start_task", name="UNITS")
        r = _study_build(t, con, kind, "UNITS")
        assert r["ok"], r
        call(kind, "complete_task", name="UNITS", result={"version_id": r["version_id"]})
    d = _study_build(t, con, "deck", "UNITS")
    assert d["ok"], d.get("validation_log")
    return Path(d["path"]), issues


def test_field_inputs_give_the_metric_models(cfg, tmp_path):
    """The study's data in METRIC and the same data in FIELD (#156): the decks built from them are the same."""
    pytest.importorskip("opm.simulators")
    pytest.importorskip("lasio")
    from tests.study_data import shift_logs, to_field, write_raw

    def metric_data(inbox):
        write_raw(inbox)
        shift_logs(inbox, 0.1)           # no sample on a zone boundary, where rounding decides its layer
    metric, _ = _study(cfg, tmp_path / "metric", "METRIC", metric_data)
    field, said = _study(cfg, tmp_path / "field", "FIELD", lambda inbox: (metric_data(inbox), to_field(inbox)))
    assert not _same(_deck_tokens(metric), _deck_tokens(field)), _same(_deck_tokens(metric), _deck_tokens(field))[:10]
    said = " ".join(i["message"] for i in said)
    for words in ("x, y, tvd in ft", "md, x, y, tvd in ft", "bhp in psia", "liquid rates", "geo.json in FIELD",
                  "Z (ft) is negative throughout", "TVD (ft) is not used: Z (ft) is read as tvd"):
        assert words in said, words
    shutil.rmtree(tmp_path, ignore_errors=True)
