"""A deck's unit system is its geo model's, and a fluid model in the other one is converted (#368): METRIC and FIELD
fluids build into either kind of deck, res and well models in another unit system than the geo's are refused by
name, and the res build says its units."""
import sqlite3

import pytest

from arsnt.core import db, models
from arsnt.core.errors import ToolError
from arsnt.deck import units
from arsnt.deck.build import build_deck
from arsnt.servers.data_server import DataService, wrap


def test_the_factors_are_opm_s():
    f = lambda q, v: v * units.factor(q, "METRIC", "FIELD")  # noqa: E731
    assert f("pressure", 1.0) == pytest.approx(14.503773773)              # psi in a bar
    assert f("density", 1000.0) == pytest.approx(62.427960576)            # lb/ft3 in water's kg/m3
    assert f("rs", 100.0) == pytest.approx(0.5614583333)                  # Mscf/stb
    assert f("bg", 0.005) == pytest.approx(0.890538, rel=1e-6)            # rb/Mscf
    assert f("depth", 2000.0) == pytest.approx(6561.679790)               # ft
    assert f("compressibility", 4.5e-5) == pytest.approx(3.1026e-6, rel=1e-4)
    fl = {"header": {"unit_system": "METRIC"},
          "tables": {"pvto": [{"pvtnum": 1, "rs": 100.0, "pressure": 200.0, "bo": 1.3, "mu_o": 0.8}]}}
    back = units.convert_fluid(units.convert_fluid(fl, "FIELD"), "METRIC")
    assert back["tables"]["pvto"][0] == pytest.approx(fl["tables"]["pvto"][0], rel=1e-12)
    assert units.convert_fluid(fl, "FIELD")["header"] == {"unit_system": "FIELD", "unit_system_stored": "METRIC"}
    with pytest.raises(ValueError):
        units.factor("pressure", "METRIC", "LAB")


def _metric_copy(cfg, fluid_vid: int, qc_file) -> int:
    """SPE1's fluid (FIELD, read from its deck) stored again as a METRIC fluid version, approved."""
    svc = DataService("fluid", cfg)
    D = lambda n, **k: wrap(svc, n)(**k)  # noqa: E731
    m = units.convert_fluid(svc.get_model(kind="fluid", version_id=fluid_vid), "METRIC")
    h = m["header"]
    v = D("create_version", kind="fluid", model_name="SPE1_FLUID_METRIC",
          header={k: h[k] for k in ("model_type", "phases", "has_disgas", "has_vapoil")}
          | {"unit_system": "METRIC", "user_description": "SPE1's fluid in METRIC"})
    assert v["ok"], v
    for t, rows in m["tables"].items():
        if rows:
            r = D("write_tables", kind="fluid", version_id=v["version_id"], table=t,
                  rows=[{k: x for k, x in row.items() if k not in ("id", "version_id")} for row in rows])
            assert r["ok"], r
    fid = D("register_file", path=str(qc_file), kind="qc_report")["file_id"]
    assert D("submit_for_review", kind="fluid", version_id=v["version_id"], qc_report_file_id=fid)["ok"]
    rv = DataService("reviewer", cfg)
    assert wrap(rv, "approve")(kind="fluid", version_id=v["version_id"], qc_report_file_id=fid)["ok"]
    return v["version_id"]


def _run(cfg, deck_id: int) -> str:
    from arsnt.deck.init_review import accept
    from arsnt.servers.sim_server import SimService
    from arsnt.servers.sim_server import wrap as swrap
    accept(cfg, db.connect(cfg.database), deck_id, "tester")
    sim = SimService(cfg)
    a = swrap(sim, "run_simulation")(deck_id=deck_id)
    assert a["ok"], a
    assert swrap(sim, "wait")(run_id=a["run_id"], timeout_s=300)["ok"]
    return db.connect(cfg.database).execute("SELECT smspec_path FROM runs WHERE id = ?", (a["run_id"],)).fetchone()[0]


def test_a_metric_fluid_in_a_field_deck_runs_as_the_field_one(cfg, spe1, qc_file):
    """SPE1's fluid stored in METRIC, built with SPE1's FIELD geo, res and wells: the deck is FIELD, its fluid is
    converted back, and it runs as the same deck with SPE1's own FIELD fluid."""
    from arsnt.deck.roundtrip import compare_summary
    ids = spe1["models"]
    metric = _metric_copy(cfg, ids["fluid"], qc_file)
    con = db.connect(cfg.database)
    assert models.header(con, "fluid", metric)["unit_system"] == "METRIC"
    assert models.header(con, "geo", ids["geo"])["unit_system"] == "FIELD"
    spec = {"start_date": "2015-01-01", "years": 1, "report": "monthly"}
    field_deck = build_deck({"name": "SPE1_FIELDFLUID", **ids, **spec}, cfg)
    mixed = build_deck({"name": "SPE1_METRICFLUID", **ids, "fluid": metric, **spec}, cfg)
    assert field_deck["ok"] and mixed["ok"], mixed
    text = open(con.execute("SELECT f.path FROM decks d JOIN files f ON f.id = d.deck_file_id WHERE d.id = ?",
                            (mixed["deck_id"],)).fetchone()[0]).read()
    assert "\nFIELD\n" in text and "\nMETRIC\n" not in text
    c = compare_summary(_run(cfg, field_deck["deck_id"]), _run(cfg, mixed["deck_id"]))
    assert c["passed"] and c["vectors_compared"] > 10, c


def test_a_fluid_from_a_field_lab_report_joins_field_models(cfg, spe1):
    """The fluid modeler's model from a lab report filled in FIELD is METRIC; with SPE1's FIELD geo, res and wells it
    builds a FIELD deck, its PVT tables in psia (#368's agreed alternative to a FIELD fluid model)."""
    from tests import spe1_models as sm
    fid = sm.build_fluid(cfg, unit_system="FIELD", name="LAB_FIELD")["version_id"]
    rv = DataService("reviewer", cfg)
    assert wrap(rv, "approve")(kind="fluid", version_id=fid, qc_report_file_id=rv.get_qc_report(
        kind="fluid", version_id=fid)["qc_report"]["id"])["ok"]
    con = db.connect(cfg.database)
    assert models.header(con, "fluid", fid)["unit_system"] == "METRIC"
    d = build_deck({"name": "LABFIELD", **spe1["models"], "fluid": fid, "start_date": "2015-01-01", "years": 1}, cfg)
    assert d["ok"], d
    text = open(con.execute("SELECT f.path FROM decks d JOIN files f ON f.id = d.deck_file_id WHERE d.id = ?",
                            (d["deck_id"],)).fetchone()[0]).read()
    assert "\nFIELD\n" in text
    from arsnt.deck.render import _num
    p_max = max(r["pressure"] for r in DataService("deck", cfg).get_model(kind="fluid", version_id=fid)["tables"]["pvto"])
    assert f" {_num(p_max * units.factor('pressure', 'METRIC', 'FIELD'))} " in text     # its top pressure, in psia
    assert f" {_num(p_max)} " not in text


def test_res_and_well_in_another_unit_system_than_the_geo_are_refused_by_name(cfg, spe1):
    """SPE1's geo is FIELD; the res and wells built on SPE1's numbers are METRIC (tests/spe1_models.py)."""
    from tests import spe1_models as sm
    m = sm.build(cfg)["models"]
    with pytest.raises(ToolError) as e:
        build_deck({"name": "MIXED", "fluid": m["fluid"], "geo": spe1["models"]["geo"], "res": m["res"],
                    "well": m["well"]}, cfg)
    assert e.value.code == "CROSS_CHECK_FAILED"
    assert (f"geo SPE1_Geo v1 is FIELD, but res {sm.RES} v1 is METRIC and well {sm.WELLS} v1 is METRIC"
            in e.value.message), e.value.message
    assert "a deck takes its unit system from its geo model" in e.value.message
    assert db.connect(cfg.database).execute("SELECT COUNT(*) FROM decks WHERE name = 'MIXED'").fetchone()[0] == 0


def test_a_field_res_says_feet_and_psia(cfg, spe1):
    from arsnt.res.pipeline import build_res_model
    r = build_res_model(cfg, name="SPE1_RES_COREY", geo_version_id=spe1["models"]["geo"], description="Corey on SPE1",
                        spec={"scal": {"swc": 0.12, "sorw": 0.2, "sorg": 0.1, "sgc": 0.05},
                              "contacts": {"datum_depth": 8400, "datum_pressure": 4800, "owc_depth": 8450}})
    assert r["ok"], r
    assert "datum 8400 ft at 4800 psia" in r["spoken_summary"], r["spoken_summary"]
    assert any("EQLNUM 1 datum 8400 ft at 4800 psia" in a for a in r["assumptions"]), r["assumptions"]
    assert any("(default: datum pressure, 3.1e-06 1/psi)" in a for a in r["assumptions"]), r["assumptions"]
    rock = db.connect(cfg.database).execute("SELECT cr FROM rock WHERE version_id = ?", (r["version_id"],)).fetchone()
    assert rock[0] == pytest.approx(4.5e-5 * units.PSI)


def test_a_database_from_before_takes_the_new_deck_rule(tmp_path):
    """Schema 24's deck trigger, which wanted the fluid's unit system to be the geo's, is replaced on upgrade."""
    path = tmp_path / "opm.db"
    db.init_db(path)
    con = sqlite3.connect(path)
    old = db.schema_sql()
    i = old.index("CREATE TRIGGER decks_require_approved_models")
    con.executescript("DROP TRIGGER decks_require_consistent_models;\n" + old[i:old.index("END;", i) + 4]
                      + f"\nPRAGMA user_version = {db.schema_version() - 1};")
    assert db.pending(con) == ["decks_require_consistent_models"]
    con.isolation_level = None
    assert db.migrate(con) == ["decks_require_consistent_models"]
    names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'decks'")]
    assert "decks_require_consistent_models" in names and "decks_require_approved_models" not in names
    sql = con.execute("SELECT sql FROM sqlite_master WHERE name = 'decks_require_consistent_models'").fetchone()[0]
    assert "fluid and geo unit systems differ" not in sql and "res and geo unit systems differ" in sql
