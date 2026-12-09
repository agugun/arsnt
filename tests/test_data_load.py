"""Data manager: raw study inbox -> study data tables, read back the way each modeler reads them."""
import pandas as pd
import pytest

from arsnt.core import db, studies
from arsnt.data import store
from arsnt.data.load import canonical, load
from arsnt.well.ingest import read_inputs

pytest.importorskip("lasio")
from tests.study_data import write_raw  # noqa: E402


@pytest.fixture
def con(cfg):
    return db.connect(cfg.database)


def study(cfg, con, name, **kw):
    studies.init_study(con, cfg.studies_dir, name, "base case")
    write_raw(cfg.studies_dir / name / "inbox", **kw)


def test_load_converts_every_source_into_the_database(cfg, con):
    study(cfg, con, "S1")
    m = load(con, "S1")
    assert m["all_ready"], m["issues"]
    d = m["datasets"]
    assert d["tops"]["rows"] == 12 and d["tops"]["surfaces"] == ["TopRes", "MidRes", "BaseRes"]
    assert d["logs"]["rows"] == 4 and d["logs"]["unit"] == "files"     # LAS stays a file, catalogued
    assert d["logs"]["wells"] == ["A", "B", "C", "D"] and {"PHIE", "PERM", "VSH"} <= set(d["logs"]["curves"])
    assert d["wells"]["rows"] == 2 and d["perforations"]["rows"] == 2 and d["controls"]["rows"] == 2
    assert d["pvt"]["rows"] == 1 and d["geo_spec"]["rows"] == 1 and d["contacts"]["rows"] == 1
    assert d["wells"]["sources"] == ["well data.xlsx[Wells] (2 rows)"]
    assert m["unrecognised"] == ["mystery.bin"]
    # originals are filed as they came, in the study's data folder; the catalog points there
    data = cfg.studies_dir / "S1" / "data"
    assert (data / "logs" / "A.las").read_bytes() == (cfg.studies_dir / "S1" / "inbox" / "A.las").read_bytes()
    assert (data / "documents" / "notes.txt").exists() and (data / "tables" / "well data.xlsx").exists()
    cat = {f["original"]: f for f in store.files(con, "S1")}
    assert cat["A.las"]["format"] == "las" and cat["A.las"]["well_name"] == "A" and cat["A.las"]["status"] == "ok"
    assert cat["A.las"]["path"] == str(data / "logs" / "A.las") and cat["notes.txt"]["category"] == "documents"
    assert con.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'data_log_samples'").fetchone()[0] == 0
    # every row knows its source file
    assert con.execute("SELECT COUNT(*) FROM data_tops t JOIN data_sources s ON s.id = t.source_id "
                       "JOIN files f ON f.id = s.file_id WHERE f.kind = 'tops'").fetchone()[0] == 12
    # read back as the modelers take it
    fi, gaps = store.fluid_input(con, "S1")
    assert fi["psat_lab"] == 131.7 and abs(sum(fi["composition"].values()) + fi["plus_fraction"]["mol_percent"]
                                           - 100) < 1 and fi["source_file"].endswith("WELL-A.xlsx")
    assert not [g for g in gaps if g["severity"] == "required"]
    lg = store.logs(con, "S1")
    assert set(lg["well_name"]) == {"A", "B", "C", "D"} and lg["phi"].notna().all()
    spec = store.geo_spec(con, "S1")
    assert spec["contacts"]["owc_depth"] == 2100.0 and spec["layers"] == [3, 2]
    w = read_inputs(store.well_inputs(con, "S1"))
    assert {x["well_name"] for x in w["wells"]} == {"P1", "I1"} and len(w["well_completions"]) == 2
    st = {c["mnemonic"]: c for c in store.log_stats(con, "S1", "A")}
    assert st["PHIE"]["samples"] == 180 and st["PHIE"]["top"] == 1990.0 and 0.15 < st["PHIE"]["mean"] < 0.2
    assert st["PHIE"]["file"] == "A.las"
    smp = store.log_samples(con, "S1", "A", ["PHIE"], top=2000, base=2001)
    assert [r["depth"] for r in smp] == [2000.0, 2000.5, 2001.0] and set(smp[0]) == {"depth", "PHIE"}
    # a reload replaces, it doesn't add
    load(con, "S1")
    assert con.execute("SELECT COUNT(*) FROM data_tops").fetchone()[0] == 12


def test_missing_items_are_reported_not_invented(cfg, con):
    study(cfg, con, "S2", with_logs=False, with_spec=False)
    m = load(con, "S2", write=False)
    assert not m["all_ready"] and m["ready"] == {"fluid": True, "geo": False, "res": False, "well": True}
    geo = {i["item"]: i["severity"] for i in m["issues"] if i["modeler"] == "geo"}
    assert geo["logs"] == "required" and geo["grid spec"] == "required"
    res = {i["item"]: i["severity"] for i in m["issues"] if i["modeler"] == "res"}
    assert res["contacts"] == "required"          # contacts initialise the model: the res modeler's input
    assert con.execute("SELECT COUNT(*) FROM data_sources").fetchone()[0] == 0   # check only: rolled back
    assert not (cfg.studies_dir / "S2" / "data" / "tables").exists()              # and nothing filed
    assert "item(s) still needed" in m["spoken_summary"] and not m["loaded"]


def test_volve_history_is_loaded_as_production(cfg, con):
    study(cfg, con, "S3")
    inbox = cfg.studies_dir / "S3" / "inbox"
    pd.DataFrame([{"DATEPRD": f"2026-01-{d:02d}", "NPD_WELL_BORE_NAME": "P1", "ON_STREAM_HRS": 24,
                   "BORE_OIL_VOL": 300.0, "BORE_GAS_VOL": 30000.0, "BORE_WAT_VOL": 10.0} for d in (1, 2, 3)]
                 ).to_excel(inbox / "Volve production data.xlsx", index=False)
    m = load(con, "S3")
    assert m["datasets"]["history"]["rows"] == 3 and m["datasets"]["history"]["dates"] == ["2026-01-01", "2026-01-03"]
    ev = [e for e in read_inputs(store.well_inputs(con, "S3"))["well_events"] if e["mode"] == "HISTORY"]
    assert ev and ev[0]["oil_rate"] == pytest.approx(300.0)


def test_a_file_changed_after_loading_is_refused_until_reloaded(cfg, con):
    from arsnt.core.errors import ToolError
    study(cfg, con, "S4")
    load(con, "S4")
    las = cfg.studies_dir / "S4" / "data" / "logs" / "B.las"
    las.write_text(las.read_text().replace("~A", "~A ", 1))   # someone edits the filed copy
    with pytest.raises(ToolError, match="changed since it was loaded"):
        store.logs(con, "S4")
    v = store.verify(con, "S4")
    assert [b["original"] for b in v["not_ok"]] == ["B.las"] and "Load the study again" in v["spoken_summary"]
    # touching a file without changing it is fine
    import os
    a = cfg.studies_dir / "S4" / "data" / "logs" / "A.las"
    os.utime(a, (1, 1))
    assert not store.log_table(con, "S4", "A").empty
    # reloading files the inbox copy again; everything is as loaded
    m = load(con, "S4")
    assert m["datasets"]["files"]["not_ok"] == 0 and not store.verify(con, "S4")["not_ok"]


def test_checks_combine_tables_and_files(cfg, con):
    import lasio
    import numpy as np
    study(cfg, con, "S5")
    inbox = cfg.studies_dir / "S5" / "inbox"
    # well C: porosity log stops halfway through the reservoir; well D: SW says oil below the OWC (2100 m)
    c = lasio.read(str(inbox / "C.las"))
    keep = c.index < 2025
    c2 = lasio.LASFile()
    c2.well.WELL.value = "C"
    c2.append_curve("DEPT", c.index[keep], unit="m")
    c2.append_curve("PHIE", c["PHIE"][keep])
    c2.write(str(inbox / "C.las"), version=2)
    z = np.arange(2050.0, 2120.0, 0.5)
    d = lasio.LASFile()
    d.well.WELL.value = "D"
    d.append_curve("DEPT", z, unit="m")
    d.append_curve("TVD", z, unit="m")
    d.append_curve("PHIE", np.full(z.size, 0.2))
    d.append_curve("SW", np.where(z < 2110, 0.3, 0.9))
    d.write(str(inbox / "D_sw.las"), version=2)
    # P1 perforated below its survey; I1 (injector) reports oil
    with pd.ExcelWriter(inbox / "more wells.xlsx") as x:
        pd.DataFrame([{"WELL": "P1", "Date": "2026-06-01", "MD_TOP": 2150, "MD_BOTTOM": 2300}]).to_excel(
            x, sheet_name="Perfs", index=False)
        pd.DataFrame([{"WELL": "I1", "Date": "2025-01-01", "Oil": 50.0, "Water": 0.0}]).to_excel(
            x, sheet_name="History", index=False)
    m = load(con, "S5")
    msgs = {(i["modeler"], i["item"]): i["message"] for i in m["issues"]}
    assert "porosity covers" in msgs[("geo", "C")]
    assert "below the OWC" in msgs[("res", "D")]   # contacts vs SW logs: the res modeler's concern
    assert "outside its survey" in msgs[("well", "P1")] and not m["ready"]["well"]
    assert "injector but reports oil" in msgs[("well", "I1")]
    assert ("geo", "A") not in msgs and ("geo", "B") not in msgs
    from arsnt.servers.data_server import DataService, wrap
    from dataclasses import replace
    r = wrap(DataService("geo", replace(cfg)), "check_study_data")(name="S5")
    assert r["ok"] and {i["modeler"] for i in r["issues"]} == {"geo"}


def test_canonical_column_names():
    df = canonical(pd.DataFrame(columns=["WELL", "Easting", "Northing", "TVDSS", "MD-Top", "md bottom"]))
    assert list(df.columns) == ["well_name", "x", "y", "tvd", "top_md", "bottom_md"]


def test_curves_are_required_per_well_over_its_files(cfg, con):
    """A well's raw logs and its interpretation in two LAS files: porosity in either is the well's (#188)."""
    import lasio
    study(cfg, con, "PERWELL")
    inbox = cfg.studies_dir / "PERWELL" / "inbox"
    las = lasio.read(inbox / "A.las")
    raw = lasio.LASFile()
    raw.well.WELL.value = las.well.WELL.value
    raw.append_curve("DEPT", las["DEPT"] if "DEPT" in las.keys() else las.index, unit="M")
    raw.append_curve("GR", las.index * 0 + 60.0, unit="API")
    raw.write(str(inbox / "A raw.las"))
    raw.well.WELL.value = "E"                     # a well with raw logs only
    raw.write(str(inbox / "E raw.las"))
    m = load(con, "PERWELL")
    poro = [i for i in m["issues"] if "porosity" in i["message"]]
    assert [i["item"] for i in poro] == ["E"] and "E (E raw.las)" in poro[0]["message"], poro


def test_the_no_prefix_is_the_same_well(cfg, con):
    """Equinor writes 'NO 15/9-F-12' in its picks and 'NO_15/9-F-12' in some LAS files: one well, 15/9-F-12 (#187)."""
    import lasio
    study(cfg, con, "NOPFX")
    inbox = cfg.studies_dir / "NOPFX" / "inbox"
    las = lasio.read(inbox / "A.las")
    las.well.WELL.value = "NO_15/9-A"
    las.write(str(inbox / "A.las"))
    picks = pd.read_csv(inbox / "picks.csv")
    picks.loc[picks["WELL"] == "A", "WELL"] = "NO 15/9-A"
    picks.to_csv(inbox / "picks.csv", index=False)
    m = load(con, "NOPFX")
    wells = lambda t: {w for (w,) in con.execute(f"SELECT DISTINCT well_name FROM {t}")}  # noqa: E731
    assert "15/9-A" in wells("data_tops") and "15/9-A" in wells("data_log_curves")
    assert not {w for w in wells("data_tops") | wells("data_log_curves") if w.startswith("NO")}
    said = [i["message"] for i in m["issues"] if "NO prefix" in i["message"]]
    assert len(said) == 2 and any("NO_15/9-A is read as 15/9-A" in s for s in said), said
    assert {f["well_name"] for f in store.files(con, "NOPFX") if f["original"] == "A.las"} == {"15/9-A"}


def test_well_name():
    from arsnt.data.load import well_name
    assert well_name(" NO 15/9-F-12 ") == "15/9-F-12" and well_name("NO_15/9-F-1 C") == "15/9-F-1 C"
    assert well_name("NORNE-1") == "NORNE-1" and well_name("NO1") == "NO1" and well_name("15/9-F-5") == "15/9-F-5"


def test_equinor_phif_is_porosity(cfg, con):
    """Equinor's interpreted logs (Volve) give effective porosity as PHIF (#186)."""
    study(cfg, con, "PHIF")
    las = cfg.studies_dir / "PHIF" / "inbox" / "A.las"
    assert "PHIE" in las.read_text()
    las.write_text(las.read_text().replace("PHIE", "PHIF"))
    m = load(con, "PHIF")
    assert not [i for i in m["issues"] if "porosity" in i["message"]], m["issues"]
    lg = store.logs(con, "PHIF")
    assert lg[lg["well_name"] == "A"]["phi"].notna().all()


def test_a_well_that_produces_with_no_perforations_is_said(cfg, con):
    """Volve's history names 15/9-F-11 where its perforations name F-11 B (#207): a well that flows with no perforation
    is said, with the perforated wellbores of its well; a perforated well that flows is not."""
    studies.init_study(con, cfg.studies_dir, "NP", "no perforations")
    inbox = cfg.studies_dir / "NP" / "inbox"
    pd.DataFrame([{"Wellbore": w, "Easting": 1000.0, "Northing": 1000.0, "Type": "PRODUCER", "Phase": "OIL"}
                  for w in ("15/9-F-11", "15/9-F-11 B", "15/9-F-12", "15/9-F-14")]).to_csv(inbox / "wells.csv",
                                                                                           index=False)
    with pd.ExcelWriter(inbox / "more wells.xlsx") as x:
        pd.DataFrame([{"WELL": w, "Date": "2013-07-01", "MD_TOP": 3000, "MD_BOTTOM": 3010}
                      for w in ("15/9-F-11 B", "15/9-F-12")]).to_excel(x, sheet_name="Perfs", index=False)
        pd.DataFrame([{"WELL": w, "Date": d, "Oil": o, "Water": 0.0}
                      for w, d, o in (("15/9-F-11", "2013-07-08", 0.0), ("15/9-F-11", "2013-07-09", 50.0),
                                      ("15/9-F-12", "2013-07-09", 80.0), ("15/9-F-14", "2013-07-09", 0.0))]
                     ).to_excel(x, sheet_name="History", index=False)
    m = load(con, "NP")
    said = {i["item"]: i["message"] for i in m["issues"] if "no perforation" in i["message"]}
    assert set(said) == {"15/9-F-11"}, said
    assert said["15/9-F-11"] == ("15/9-F-11 produced or injected from 2013-07-09 but has no perforation: the deck can't "
                                 "flow it; its well's perforated wellbores: 15/9-F-11 B (the same wellbore under "
                                 "another name?)")


def test_volve_well_types_fill_the_wells_table(cfg, con):
    """Wells with no type or phase (EDM's) get them from the Volve workbook's WELL_TYPE, its last; a converted well is
    said; a type the wells table gives is kept (#203)."""
    studies.init_study(con, cfg.studies_dir, "VT", "Volve types")
    inbox = cfg.studies_dir / "VT" / "inbox"
    pd.DataFrame([{"Wellbore": w, "Easting": 1000.0, "Northing": 1000.0, "Type": t}
                  for w, t in (("P1", None), ("I1", None), ("C1", None), ("K1", "INJECTOR"), ("Q1", None))]
                 ).to_csv(inbox / "wells.csv", index=False)
    kinds = {"P1": ["OP"] * 3, "I1": ["WI"] * 3, "C1": ["OP", "WI", "WI"], "K1": ["OP"] * 3}
    pd.DataFrame([{"DATEPRD": f"2026-01-{d + 1:02d}", "NPD_WELL_BORE_NAME": w, "ON_STREAM_HRS": 24,
                   "BORE_OIL_VOL": 300.0 if k == "OP" else 0.0, "BORE_WI_VOL": 500.0 if k == "WI" else 0.0,
                   "WELL_TYPE": k} for w, ks in kinds.items() for d, k in enumerate(ks)]
                 ).to_excel(inbox / "Volve production data.xlsx", index=False)
    m = load(con, "VT")
    w = store.wells(con, "VT").set_index("well_name")
    assert (w.loc["P1", "type"], w.loc["P1", "phase"]) == ("PRODUCER", "OIL")
    assert (w.loc["I1", "type"], w.loc["I1", "phase"]) == ("INJECTOR", "WATER")
    assert w.loc["C1", "type"] == "INJECTOR" and w.loc["K1", "type"] == "INJECTOR" and pd.isna(w.loc["K1", "phase"]) and pd.isna(w.loc["Q1", "type"])
    said = [i["message"] for i in m["issues"] if i["item"] == "C1"]
    assert any("changed 1 time(s) (WI from 2026-01-02): read as INJECTOR, its last" in x for x in said), said
    assert not [i for i in m["issues"] if i["item"] in ("P1", "I1") and "type is not given" in i["message"]]


def test_wells_with_no_type_and_a_history_load(cfg, con):
    """EDM's wellbores come with no type or phase; with a history the load goes on, not KeyError 'type' (#201)."""
    studies.init_study(con, cfg.studies_dir, "NT", "no types")
    inbox = cfg.studies_dir / "NT" / "inbox"
    pd.DataFrame([{"Wellbore": "P1", "Easting": 1000.0, "Northing": 1000.0}]).to_csv(inbox / "wells.csv", index=False)
    pd.DataFrame([{"DATEPRD": f"2026-01-{d:02d}", "NPD_WELL_BORE_NAME": "P1", "ON_STREAM_HRS": 24,
                   "BORE_OIL_VOL": 300.0, "BORE_WAT_VOL": -1.0} for d in (1, 2)]
                 ).to_excel(inbox / "Volve production data.xlsx", index=False)
    m = load(con, "NT")
    assert m["datasets"]["history"]["rows"] == 2 and m["datasets"]["wells"]["rows"] == 1
    assert any("negative water volumes for P1" in i["message"] for i in m["issues"])


def test_the_templates_example_is_never_a_studys_data(cfg, con):
    """`arsnt fluid template --example` (or the SCAL one) put in a study's inbox, as an AI tool did when asked to
    make up PVT data (#252): demo values, so the load refuses them and the fluid stays without PVT."""
    from arsnt.fluid.excel import is_template_example, write_template
    from arsnt.res.scal_excel import write_template as scal_template
    study(cfg, con, "S9")
    inbox = cfg.studies_dir / "S9" / "inbox"
    pvt = write_template(inbox / "PVT lab report WELL-A.xlsx", example=True)     # over the fixture's lab report
    scal_template(inbox / "synthetic SCAL.xlsx", example=True)
    assert is_template_example(pvt) and not is_template_example(write_template(cfg.file_store / "empty.xlsx"))
    m = load(con, "S9")
    said = [i for i in m["issues"] if "template's example" in i["message"]]
    assert {i["modeler"] for i in said} == {"fluid", "res"} and all(i["severity"] == "required" for i in said)
    assert con.execute("SELECT COUNT(*) FROM data_pvt_samples").fetchone()[0] == 0
