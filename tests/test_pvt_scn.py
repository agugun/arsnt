"""A lab report's composition as labs write it (#68): single carbon numbers C7, C8, C9 ... and a plus fraction at
any carbon number (C10+), with pressures given as gauge. Read, characterised, loaded and read back."""
import pytest
from openpyxl import load_workbook

from arsnt.core import db, studies
from arsnt.data import store
from arsnt.data.load import load
from arsnt.fluid.excel import P_ATM, read_lab_report, write_template
from arsnt.pvt.scn import GENERALIZED_SCN

# A composition in the shape of a 1980s North Sea oil report (C7-C9 with MW only, C10+ with MW and density);
# synthetic numbers, not copied from a report.
COMPOSITION = [("N2", 0.6), ("CO2", 2.0), ("C1", 42.0), ("C2", 7.5), ("C3", 4.9), ("iC4", 0.8), ("nC4", 2.1),
               ("iC5", 0.8), ("nC5", 1.2), ("C6", 1.8), ("C7", 3.6, 91.0), ("C8", 4.0, 104.0), ("C9", 2.8, 118.0),
               ("C10+", 25.9, 285.0, 0.876)]
GAUGE = {"psat": 250.0, "cce": [(390.0, 0.972), (250.0, 1.0), (200.0, 1.09)], "dl": [(250.0, 152.0, 1.53, 692.0),
         (150.0, 95.0, 1.37, 735.0), (50.0, 42.0, 1.21, 795.0)], "visc": [(300.0, 0.39), (250.0, 0.37)]}


def lab_workbook(path, composition=COMPOSITION, reference="gauge"):
    write_template(path)
    wb = load_workbook(path)
    info = {"sample_name": "FMT-4B", "reservoir_temperature_c": 120, "saturation_pressure_bar": GAUGE["psat"],
            "unit_system": "METRIC", "pressure_reference": reference}
    for row in wb["Info"].iter_rows(min_row=2):
        if row[0].value in info:
            row[1].value = info[row[0].value]
    ws = wb["Composition"]
    ws.delete_rows(2, ws.max_row)
    for r in composition:
        ws.append(list(r))
    wb["Separator"].append([1, 0.0, 15.0])          # a single flash to stock tank: 0 barg
    for r in GAUGE["cce"]:
        wb["CCE"].append(list(r))
    for p, rs, bo, d in GAUGE["dl"]:
        wb["DL"].append([p, rs, bo, d])
    for r in GAUGE["visc"]:
        wb["Viscosity"].append(list(r))
    wb.save(path)
    return path


def by_severity(gaps, sev):
    return [g for g in gaps if g["severity"] == sev]


def test_single_carbon_numbers_and_a_c10_plus_read_as_written(tmp_path):
    fi, gaps = read_lab_report(lab_workbook(tmp_path / "lab.xlsx"))
    assert not by_severity(gaps, "required"), gaps
    assert [r["name"] for r in fi["scn_fractions"]] == ["C7", "C8", "C9"]
    assert fi["scn_fractions"][0] == {"name": "C7", "mol_percent": 3.6, "mw_g_mol": 91.0, "sg": None}  # as written
    assert fi["plus_fraction"] == {"name": "C10", "mol_percent": 25.9, "mw_g_mol": 285.0, "sg": 0.876}
    # each generalized value is a gap (an assumption), never silent; the lab's MWs are kept
    rec = [g["message"] for g in by_severity(gaps, "recommended") if g["item"] == "composition"]
    assert rec == [f"C{n} SG not in the lab report: {GENERALIZED_SCN[n][1]:g}, the generalized single carbon "
                   f"number value (Katz-Firoozabadi)" for n in (7, 8, 9)]


def test_gauge_pressures_become_absolute_everywhere(tmp_path):
    fi, gaps = read_lab_report(lab_workbook(tmp_path / "lab.xlsx"))
    assert fi["psat_lab"] == pytest.approx(GAUGE["psat"] + P_ATM)
    assert fi["separator_stages"][0]["pressure"] == pytest.approx(P_ATM)
    assert [r["pressure"] for r in fi["cce"]] == pytest.approx([p + P_ATM for p, _ in GAUGE["cce"]])
    assert [r["pressure"] for r in fi["dl"]] == pytest.approx([r[0] + P_ATM for r in GAUGE["dl"]])
    assert [r["pressure"] for r in fi["viscosity"]] == pytest.approx([p + P_ATM for p, _ in GAUGE["visc"]])
    assert any(g["item"] == "pressure_reference" and g["severity"] == "recommended" for g in gaps)
    fa, ga = read_lab_report(lab_workbook(tmp_path / "abs.xlsx", reference="absolute"))
    assert fa["psat_lab"] == GAUGE["psat"] and not any(g["item"] == "pressure_reference" for g in ga)


@pytest.mark.parametrize("composition, message", [
    ([*COMPOSITION[:-1], ("C10+", 25.9, 285.0, None)], "C10+ needs the lab's MW and SG"),
    ([*COMPOSITION[:10], ("C7", 3.6), ("C9", 6.8), ("C10+", 25.9, 285.0, 0.876)], "every single carbon number"),
    ([*COMPOSITION[:10], ("C7+", 36.3, 240.0, 0.86), ("C8", 0.0001)], "lighter than the plus fraction"),
    ([*COMPOSITION[:10], ("C10+", 36.3, 240.0, 0.86)], "needs the single carbon numbers C7 to C9"),
    ([*COMPOSITION, ("C11+", 1.0, 300.0, 0.88)], "two plus fractions"),
    ([*COMPOSITION[:-1], ("C31+", 25.9, 285.0, 0.876)], "unknown plus fraction"),
    ([*COMPOSITION[:-1], ("Decanes plus", 25.9, 285.0, 0.876)], "unknown component"),
])
def test_a_composition_that_cannot_be_used_as_written_is_a_required_gap(tmp_path, composition, message):
    fi, gaps = read_lab_report(lab_workbook(tmp_path / "lab.xlsx", composition))
    assert any(message in g["message"] for g in by_severity(gaps, "required")), gaps


def test_the_old_c7_plus_template_reads_as_before(tmp_path):
    fi, gaps = read_lab_report(write_template(tmp_path / "t.xlsx", example=True))
    assert fi["scn_fractions"] == [] and fi["plus_fraction"]["name"] == "C7"
    assert not by_severity(gaps, "required") and not any(g["item"] == "pressure_reference" for g in gaps)


def test_characterised_with_the_single_carbon_numbers_ahead_of_the_plus_fraction(tmp_path):
    from arsnt.pvt import engine
    from arsnt.servers.pvt_server import PVTService
    fi, _ = read_lab_report(lab_workbook(tmp_path / "lab.xlsx"))
    r = PVTService().characterize(composition=fi["composition"], plus_fraction=fi["plus_fraction"],
                                  scn_fractions=fi["scn_fractions"], temperature_c=fi["temperature_c"])
    assert r["ok"] and r["psat_bar"] > 0
    assert [f["name"] for f in r["spec"]["tbp_fractions"]] == ["C7", "C8", "C9"]
    assert r["spec"]["tbp_fractions"][1]["mw"] == pytest.approx(0.104)          # the lab's MW, kg/mol
    assert r["spec"]["tbp_fractions"][1]["density"] == GENERALIZED_SCN[8][1]    # generalized SG, and said so
    assert len(r["generalized"]) == 3
    comps = engine.components(engine.FluidSpec(**r["spec"]))
    names = [c["name"] for c in comps]
    assert names.index("C7_PC") < names.index("C8_PC") < names.index("C9_PC") < len(names) - 1
    assert sum(c["mol_percent"] for c in comps) == pytest.approx(100.0, abs=0.01)


def test_loaded_by_the_data_manager_and_read_back_as_the_lab_gave_it(cfg):
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "P1", "a real-shaped PVT report")
    lab_workbook(cfg.studies_dir / "P1" / "inbox" / "PVT FMT-4B.xlsx")
    load(con, "P1")
    rows = {r["component"]: dict(r) for r in con.execute("SELECT * FROM data_pvt_composition")}
    assert rows["C8"]["mw_g_mol"] == 104.0 and rows["C8"]["sg"] is None          # nothing invented in the database
    assert rows["C10+"]["sg"] == 0.876 and len(rows) == len(COMPOSITION)
    warn = [i["message"] for i in store.issues(con, "P1", "fluid") if i["severity"] == "warning"]
    assert any("C9 SG not in the lab report" in m for m in warn) and any("gauge" in m for m in warn)
    fi, gaps = store.fluid_input(con, "P1")
    assert [r["name"] for r in fi["scn_fractions"]] == ["C7", "C8", "C9"]
    assert fi["scn_fractions"][2] == {"name": "C9", "mol_percent": 2.8, "mw_g_mol": 118.0, "sg": None}
    assert fi["plus_fraction"]["name"] == "C10" and fi["psat_lab"] == pytest.approx(GAUGE["psat"] + P_ATM)


def test_the_fluid_modeler_builds_from_it_to_qc_ready(tmp_path, cfg):
    """A 'true' fluid with C7-C9 and C10+; the lab data simulated from it, typed as a lab would (gauge, no C7-C9 SG).
    The model is built, tuned, QC'd and submitted, with the generalized SGs and the gauge conversion in its
    assumptions."""
    from arsnt.fluid.excel import COMPONENT_NAMES
    from arsnt.fluid.pipeline import build_fluid_model
    from arsnt.pvt.engine import FluidSpec, saturation_pressure, simulate_dl, simulate_viscosity
    from arsnt.servers.data_server import DataService
    from arsnt.servers.pvt_server import PVTService
    light = {COMPONENT_NAMES[c[0].upper()]: c[1] for c in COMPOSITION[:10]}
    truth = FluidSpec(composition=light, plus_name="C10", plus_mol=25.9, plus_mw=0.285, plus_density=0.876,
                      tbp_fractions=[{"name": n, "mol": m, "mw": mw / 1000, "density": GENERALIZED_SCN[int(n[1:])][1]}
                                     for n, m, mw in COMPOSITION[10:13]],
                      temperature_c=120.0, kij_c1_plus=0.02)
    psat = saturation_pressure(truth)
    path = lab_workbook(tmp_path / "lab.xlsx")
    wb = load_workbook(path)
    for row in wb["Info"].iter_rows(min_row=2):
        if row[0].value == "saturation_pressure_bar":
            row[1].value = round(psat - P_ATM, 2)
    for name in ("CCE", "DL", "Viscosity"):
        wb[name].delete_rows(2, wb[name].max_row)
    for r in simulate_dl(truth, [0.8 * psat, 0.5 * psat, 0.25 * psat]):
        wb["DL"].append([r["pressure"] - P_ATM, r["rs_d"], r["bo_d"], r["oil_density"]])
    for r in simulate_viscosity(truth, [1.4 * psat, 0.6 * psat]):
        wb["Viscosity"].append([r["pressure"] - P_ATM, r["mu_o"]])
    wb.save(path)
    fi, gaps = read_lab_report(path)
    r = build_fluid_model(fi, "FMT_4B", data=DataService("fluid", cfg), pvt=PVTService(), gaps=gaps, inline_js=False)
    assert r["ok"] and r["status"] == "qc_ready", r
    assert abs(r["metrics"]["psat_error_pct"]) < 0.5
    model = DataService("fluid", cfg).get_model(kind="fluid", version_id=r["version_id"], include_tables=False)
    text = str(model)
    assert "C8 SG not in the lab report" in text and "gauge" in text
    assert "salinity not given; PVTW at 0 ppm" in text and "PVTW from McCain correlations at 0 ppm" in text  # #72
