"""OpenWorks horizons and faults, as Equinor gives Volve's (#191): filed as surfaces and faults with their domain and
CRS, and a depth horizon taken as a surface of the geo model (geo.json 'horizons')."""
import json

import numpy as np
import pytest

from arsnt.core import db, studies
from arsnt.data import horizons, store
from arsnt.data.load import load

lasio = pytest.importorskip("lasio")
from tests.study_data import write_raw  # noqa: E402

HEADER = """#
# Export file created May/03/2018 09:24:33 PM CEST
#
# Source cartographic system name: ST_ED50_UTM31N_P23031_T1133
#
#   > Section name:3DHorizon
#     Item:horizonName               line number: 4 delimiter field number: 1
#     Item:z                         line number: 8 delimiter field number: 5
#
"""


def horizon_file(path, domain="DEPTH", depth=lambda x, y: 1995.0 + 0.01 * x):
    """A horizon on the test field (tests/test_geo_modeler.py): 0..2000 m both ways, every 50 m."""
    xs, ys = np.meshgrid(np.arange(0.0, 2001.0, 50.0), np.arange(0.0, 2001.0, 50.0))
    rows = [f"{1000 + i},{2000 + j},{x:.3f},{y:.3f},{depth(x, y):.4f}"
            for (j, i), x, y in zip(np.ndindex(xs.shape), xs.ravel(), ys.ravel())]
    path.write_text(HEADER + f"ST10010\nTopRes+ST10010+STAT+{domain}\nSTAT\n{domain}\n\n" + "\n".join(rows) + "\n")
    return path


STICKS = ("  435539.323 6479337.382    2602.036  0 153   0  1 1ST10010_2013b_171013_a_update                     "
          "UNKNOWN             STAT TIME\n"
          "  435586.080 6479383.795    2711.715  0 153   0  1 2ST10010_2013b_171013_a_update                     "
          "UNKNOWN             STAT TIME\n"
          "  435090.369 6480955.780    2793.133163 129 237  1 1Volve_F19_2011                                    "
          "UNKNOWN             STAT TIME\n")

POLYGONS = """!
! Export cartographic reference system:
!
!  name            : ST_ED50_UTM31N_P23031_T1133
!
New Mapping Polygon Set, version 1.1
UNKNOWN                                   2014_Volve_Hugin_Top                       STAT    0           TIME
431859.66           439020.41           6475448.50          6481522.50

Mapping Polygon    UNKNOWN                                              78
0         TIME           2                      EXCLUSIVE   FAULT
           434570.84          6479042.50        2644.8750000
           434505.62          6478986.50        2644.1955566
Mapping Polygon    UNKNOWN                                              78
0         TIME           1                      EXCLUSIVE   FAULT
           434500.00          6478900.00        2640.0000000
"""


def test_readers(tmp_path):
    h = horizon_file(tmp_path / "h.dat")
    assert horizons.is_horizon(h) and not horizons.is_fault_sticks(h) and not horizons.is_fault_polygons(h)
    m = horizons.horizon_inspect(h)
    assert m["domain"] == "DEPTH" and m["crs"] == "ST_ED50_UTM31N_P23031_T1133" and m["points"] == 41 * 41
    assert m["name"] == "TopRes+ST10010+STAT+DEPTH" and m["z"] == [1995.0, 2015.0]
    (tmp_path / "f.dat").write_text(STICKS)
    (tmp_path / "p.dat").write_text(POLYGONS)
    assert horizons.is_fault_sticks(tmp_path / "f.dat") and horizons.is_fault_polygons(tmp_path / "p.dat")
    assert horizons.fault_sticks_inspect(tmp_path / "f.dat")["faults"] == 2
    p = horizons.fault_polygons_inspect(tmp_path / "p.dat")
    assert p["polygons"] == 2 and p["points"] == 3 and p["domain"] == "TIME"
    z = horizons.surface_at(horizons.read_horizon(h), np.array([100.0, 5000.0]), np.array([100.0, 100.0]))
    assert z[0] == pytest.approx(1996.0) and z[1] == pytest.approx(2015.0)     # outside: the nearest point


def test_filed_and_taken_by_the_geo_modeler(cfg):
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "HZ", "horizons")
    inbox = cfg.studies_dir / "HZ" / "inbox"
    write_raw(inbox)
    (inbox / "Horizons").mkdir()
    horizon_file(inbox / "Horizons" / "TopRes+ST10010+STAT+DEPTH.dat", depth=lambda x, y: 1998.0 + 0.01 * x)
    horizon_file(inbox / "Horizons" / "TopRes+ST10010+STAT+TIME.dat", domain="TIME")
    (inbox / "Faults.dat").write_text(STICKS)
    (inbox / "Polygons.dat").write_text(POLYGONS)
    spec = json.loads((inbox / "grid.json").read_text())
    spec["horizons"] = {"TopRes": "TopRes+ST10010+STAT+DEPTH.dat"}
    (inbox / "grid.json").write_text(json.dumps(spec))
    m = load(con, "HZ")
    assert not [u for u in m["unrecognised"] if u.endswith(".dat")], m["unrecognised"]
    f = {x["original"]: x for x in store.files(con, "HZ")}
    assert f["Horizons/TopRes+ST10010+STAT+DEPTH.dat"]["category"] == "surfaces"
    assert f["Horizons/TopRes+ST10010+STAT+DEPTH.dat"]["format"] == "ow_horizon"
    assert f["Faults.dat"]["format"] == "ow_fault_sticks" and f["Polygons.dat"]["category"] == "faults"

    from arsnt.geo.pipeline import build_geo_model
    g = store.geo_spec(con, "HZ")
    src = store.source_file_ids(con, "HZ", store.FOR["geo"])
    r = build_geo_model(cfg, tops=store.tops(con, "HZ"), logs=store.logs(con, "HZ"), spec=g, name="HZ_Geo",
                        data_source={"study": "HZ"}, source_file_ids=src)
    assert r.get("version_id"), r
    said = " ".join(r.get("assumptions") or [])
    assert "TopRes from TopRes+ST10010+STAT+DEPTH" in said and "-2.0 m from its 4 tops on average, 2.0 m at most" in said, said
    nodes = np.load(r["layer_nodes_file"] if "layer_nodes_file" in r else
                    next(p for p in (cfg.file_store / "models" / "geo").rglob("layer_nodes.npy")))
    assert nodes[0][0, 0] == pytest.approx(1998.0, abs=0.01)       # the grid's top is the horizon, not the tops

    g["horizons"] = {"TopRes": "TopRes+ST10010+STAT+TIME.dat"}
    with pytest.raises(Exception, match="not depth: a time horizon needs depth conversion first"):
        build_geo_model(cfg, tops=store.tops(con, "HZ"), logs=store.logs(con, "HZ"), spec=g, name="HZ_Geo2",
                        data_source={"study": "HZ"}, source_file_ids=src)


def test_an_export_holding_two_horizons(cfg, tmp_path):
    """Volve's Seabed+VelBuild file holds two horizons one after the other (#202): both are read and inspected, and
    geo.json 'horizons' takes either by its name; the file's name alone takes its first."""
    t = horizon_file(tmp_path / "t.dat", domain="TIME").read_text()
    d = horizon_file(tmp_path / "d.dat", depth=lambda x, y: 1998.0 + 0.01 * x).read_text()
    body = d.split("\nST10010\n", 1)[1].replace("TopRes+ST10010+STAT+DEPTH", "TopRes depth")
    two = tmp_path / "two.dat"
    two.write_text(t + "ST10010\n" + body)
    hs = horizons.read_horizons(two)
    assert [h.attrs["name"] for h in hs] == ["TopRes+ST10010+STAT+TIME", "TopRes depth"]
    assert [h.attrs["domain"] for h in hs] == ["TIME", "DEPTH"] and len(hs[1]) == 41 * 41
    m = horizons.horizon_inspect(two)
    assert m["name"] == "TopRes+ST10010+STAT+TIME" and [h["domain"] for h in m["horizons"]] == ["TIME", "DEPTH"]
    assert horizons.read_horizon(two, "TopRes depth").z.min() == pytest.approx(1998.0)
    with pytest.raises(ValueError, match="holds TopRes"):
        horizons.read_horizon(two, "Base")

    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "HZ2", "two horizons")
    inbox = cfg.studies_dir / "HZ2" / "inbox"
    write_raw(inbox)
    (inbox / "Seabed+Hod.dat").write_bytes(two.read_bytes())
    m = load(con, "HZ2")
    f = {x["original"]: x for x in store.files(con, "HZ2")}["Seabed+Hod.dat"]
    assert f["format"] == "ow_horizon" and len(f["meta"]["horizons"]) == 2, f
    from arsnt.geo.pipeline import build_geo_model
    g = store.geo_spec(con, "HZ2")
    src = store.source_file_ids(con, "HZ2", store.FOR["geo"])
    run = lambda ref, name: build_geo_model(  # noqa: E731
        cfg, tops=store.tops(con, "HZ2"), logs=store.logs(con, "HZ2"), spec={**g, "horizons": {"TopRes": ref}},
        name=name, data_source={"study": "HZ2"}, source_file_ids=src)
    r = run("TopRes depth", "HZ2_a")
    assert "TopRes from TopRes depth" in " ".join(r.get("assumptions") or []), r
    with pytest.raises(Exception, match="TopRes\\+ST10010\\+STAT\\+TIME .* not depth"):
        run("Seabed+Hod.dat", "HZ2_b")
