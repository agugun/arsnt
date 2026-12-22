"""ROCK records selected by ROCKNUM (#485): a res version stores its rock_selector (PVTNUM, OPM's default and every
earlier version's, or ROCKNUM); a ROCKNUM model's deck writes ROCKNUM, ROCKOPTS before ROCK and TABDIMS NTROCC, and
an imported deck that selects by ROCKNUM keeps doing so when rebuilt."""
import json
from contextlib import closing
from pathlib import Path

import pytest

from arsnt.core import db
from arsnt.core.errors import ToolError
from arsnt.deck import build as b
from arsnt.deck.render import rock_selector, rockopts_table_type
from arsnt.servers.data_server import DataService

LAYERS = {"by": "layer", "values": {"1": 1, "2-3": 2}}       # SPE1M has three layers


@pytest.mark.parametrize("raw, table_type", [
    ("ROCKOPTS\n 1* 1* ROCKNUM /\n", "ROCKNUM"),
    ("ROCKOPTS\n 2* 'ROCKNUM' /\n", "ROCKNUM"),
    ("ROCKOPTS\n 'PRESSURE' 'STORE' 'SATNUM' /\n", "SATNUM"),
    ("ROCKOPTS\n -- defaults\n /\n", "PVTNUM"),
    ("ROCKOPTS\n 1* STORE /\n", "PVTNUM"),
])
def test_rockopts_item_3(raw, table_type):
    assert rockopts_table_type(raw) == table_type


def test_a_pass_through_rockopts_governs_the_selector():
    geo = {"res_header": {"rock_selector": "PVTNUM"}}
    assert rock_selector(geo) == "PVTNUM" and rock_selector({}) == "PVTNUM"
    assert rock_selector({"res_header": {"rock_selector": "ROCKNUM"}}) == "ROCKNUM"
    assert rock_selector(geo, {"PROPS": [{"keyword": "ROCKOPTS", "raw_text": "ROCKOPTS\n 2* ROCKNUM /"}]}) == "ROCKNUM"


def test_the_migration_reads_every_earlier_version_as_pvtnum(tmp_path):
    path = tmp_path / "old.db"
    db.init_db(path)
    with closing(db.connect(path)) as con:
        from arsnt.core import models
        geo = models.create_version(con, "geo", "G", dict(unit_system="METRIC", grid_type="cartesian", nx=1, ny=1,
                                                          nz=1, dx=1, dy=1, dz=1, tops=1000))["version_id"]
        vid = models.create_version(con, "res", "R", dict(unit_system="METRIC", geo_version_id=geo))["version_id"]
        con.execute("DROP INDEX res_rock_selector")
        con.execute("ALTER TABLE res_model_versions DROP COLUMN rock_selector")   # a database from before #485
        assert db.pending(con) == ["res_rock_selector"]
        assert db.migrate(con) == ["res_rock_selector"]
        assert con.execute("SELECT rock_selector FROM res_model_versions WHERE id = ?", (vid,)).fetchone()[0] == "PVTNUM"
        with pytest.raises(Exception, match="CHECK"):
            con.execute("UPDATE res_model_versions SET rock_selector = 'SATNUM' WHERE id = ?", (vid,))


# ------------------------------------------------------------------ built models (SPE1M: one PVT region)
@pytest.fixture
def models(cfg):
    pytest.importorskip("opm.io")
    from tests.spe1_models import clone
    return clone(cfg)["models"]


def _rock(*crs):
    from tests import spe1_models as sm
    return [{"region": n, "p_ref": 14.7 * sm.PSI, "cr": cr / sm.PSI} for n, cr in enumerate(crs, start=1)]


def _res(cfg, models, name, **spec):
    from tests import spe1_models as sm
    vid = sm.build_res_model_with(cfg, models["geo"], name=name, **spec)
    rv = DataService("reviewer", cfg)
    rid = rv.get_qc_report(kind="res", version_id=vid)["qc_report"]["id"]
    assert rv.approve(kind="res", version_id=vid, qc_report_file_id=rid)["ok"]
    return vid


def _deck_text(cfg, deck_id):
    with closing(db.connect(cfg.database)) as con:
        return Path(con.execute("SELECT f.path FROM decks d JOIN files f ON f.id = d.deck_file_id WHERE d.id = ?",
                                (deck_id,)).fetchone()[0]).read_text()


def test_a_rocknum_model_writes_rocknum_rockopts_and_ntrocc(cfg, models):
    """Two rock records on a one-PVT-region fluid: refused by PVTNUM (#482), built and parsed by ROCKNUM."""
    vid = _res(cfg, models, "RN_RES", rock=_rock(3e-6, 3e-4), rock_regions="rocknum", regions={"ROCKNUM": LAYERS})
    with closing(db.connect(cfg.database)) as con:
        h = con.execute("SELECT rock_selector, assumptions_json FROM res_model_versions WHERE id = ?", (vid,)).fetchone()
    assert h[0] == "ROCKNUM" and any("selected by ROCKNUM" in a for a in json.loads(h[1]))
    d = b.build_deck({"name": "RNDECK", **models, "res": vid}, cfg)
    assert d["ok"] and "passed the OPM parser" in d["spoken_summary"], d
    text = _deck_text(cfg, d["deck_id"])
    assert "\nTABDIMS\n" in text and " 6* 2 /\n" in text.split("TABDIMS\n", 1)[1].split("\n", 1)[0] + "\n"
    assert text.index("ROCKOPTS\n 1* 1* ROCKNUM /") < text.index("\nROCK\n")
    regions = text.split("\nREGIONS\n", 1)[1].split("\nSOLUTION", 1)[0]
    assert "ROCKNUM" in regions


def test_a_pvtnum_model_with_a_rocknum_array_writes_none_of_it(cfg, models):
    """The default selector: a ROCKNUM array stays out of the deck, as before #485 (no change to any cell's record)."""
    vid = _res(cfg, models, "PN_RES", regions={"ROCKNUM": LAYERS})
    with closing(db.connect(cfg.database)) as con:
        assert con.execute("SELECT rock_selector FROM res_model_versions WHERE id = ?", (vid,)).fetchone()[0] == "PVTNUM"
    d = b.build_deck({"name": "PNDECK", **models, "res": vid}, cfg)
    assert d["ok"], d
    text = _deck_text(cfg, d["deck_id"])
    assert "ROCKOPTS" not in text and "ROCKNUM" not in text
    assert len(text.split("TABDIMS\n", 1)[1].split("\n", 1)[0].split()) == 7   # six items and "/", as before


@pytest.mark.parametrize("spec, says", [
    ({"rock_regions": "satnum"}, 'rock_regions must be "pvtnum" or "rocknum"'),
    ({"rock_regions": "rocknum", "rock": "two"}, None),
    ({"rock_regions": "rocknum"}, "needs a ROCKNUM region array"),
    ({"rock_regions": "rocknum", "regions": {"ROCKNUM": {"by": "layer", "values": {"1": 1, "2-3": 3}}}},
     r"ROCKNUM uses region\(s\) \[1, 3\] but there are 2 rock record\(s\)"),
])
def test_the_res_build_refuses_by_name(cfg, models, spec, says):
    from tests import spe1_models as sm
    if spec.get("rock") == "two":                            # records with a gap: 1 and 3
        spec = dict(spec, rock=[dict(r, region=n) for r, n in zip(_rock(3e-6, 3e-4), (1, 3))],
                    regions={"ROCKNUM": LAYERS})
        says = r"numbered 1\.\.2 without gaps or repeats \(OPM reads ROCK's records in order\), got \[1, 3\]"
    spec = {"rock": _rock(3e-6, 3e-4), **spec}
    with pytest.raises(ToolError, match=says):
        sm.build_res_model_with(cfg, models["geo"], name="BAD_RES", **spec)


def test_the_deck_check_by_selector(cfg, models):
    """The #482 check, per selector: by ROCKNUM the records are 1..n, a ROCKNUM array exists and every value has a
    record; the PVT region count no longer matters."""
    svc = DataService("deck", cfg)
    fluid = svc.get_model(kind="fluid", version_id=models["fluid"])
    well = svc.get_model(kind="well", version_id=models["well"])
    geo = b.combine(svc.get_model(kind="geo", version_id=models["geo"]),
                    svc.get_model(kind="res", version_id=models["res"]))
    rock = geo["tables"]["rock"]
    geo["tables"]["rock"] = rock + [dict(rock[0], region=2)]

    def problems():
        return [p for p in b.cross_checks(fluid, geo, well) if "ROCK" in p]

    assert problems()[0].endswith('or select them by ROCKNUM (rock_regions "rocknum")')
    geo["res_header"] = dict(geo["res_header"], rock_selector="ROCKNUM")
    assert problems() == ["the res model selects ROCK records by ROCKNUM but has no ROCKNUM array"]
    geo["tables"]["geo_properties"].append({"keyword": "ROCKNUM", "const_value": 3.0, "file_id": None})
    assert problems() == ["ROCKNUM uses region 3 but the res model has 2 ROCK record(s): every ROCKNUM value needs one"]
    geo["tables"]["geo_properties"][-1]["const_value"] = 2.0
    assert problems() == []
    geo["tables"]["rock"][1]["region"] = 4
    assert problems() == ["ROCK records selected by ROCKNUM must be numbered 1..2 without gaps or repeats (OPM reads "
                          "them in order), got [1, 4]"]


# ------------------------------------------------------------------ an imported deck that selects by ROCKNUM
def _rocknum_spe1(tmp_path) -> Path:
    """SPE1 with a second ROCK record selected by ROCKNUM (TABDIMS item 13 = 2, one PVT region)."""
    from tests.spe1_template import DECK
    deck = DECK.read_text()
    assert deck.count("TABDIMS\n/") == 1 and deck.count("\nSOLUTION\n") == 1
    deck = deck.replace("TABDIMS\n/", "TABDIMS\n 1* 1* 1* 1* 1* 1* 1* 1* 1* 1* 1* 1* 2 /")
    deck = deck.replace("\nROCK\n", "\nROCKOPTS\n 1* 1* ROCKNUM /\n\nROCK\n", 1)
    i = deck.index("\nROCK\n", deck.index("ROCKOPTS"))
    j = deck.index("/", i)
    deck = deck[:j + 1] + "\n 14.7 3E-4 /" + deck[j + 1:]
    deck = deck.replace("\nSOLUTION\n", "\nREGIONS\nROCKNUM\n 100*1 100*2 100*2 /\n\nSOLUTION\n", 1)
    p = tmp_path / "ROCKNUMSPE1.DATA"
    p.write_text(deck)
    return p


def test_the_importer_keeps_rocknum_selection(tmp_path):
    pytest.importorskip("opm.io")
    from arsnt.deck.importer import import_deck
    from tests.spe1_template import DECK
    imp = import_deck(_rocknum_spe1(tmp_path), tmp_path / "out")
    assert imp["res"]["header"]["rock_selector"] == "ROCKNUM"
    assert [r["cr"] for r in imp["res"]["tables"]["rock"]] == [3e-6, 3e-4]
    assert "rock_selector" not in import_deck(DECK, tmp_path / "plain")["res"]["header"]     # PVTNUM by default


def test_an_imported_rocknum_deck_rebuilds_and_parses(cfg, tmp_path):
    """Before #485 the rebuilt deck lost TABDIMS item 13 and wrote ROCKOPTS after ROCK: OPM then read one ROCK record
    per PVT region and refused the second."""
    pytest.importorskip("opm.io")
    from arsnt.deck.import_pipeline import import_to_drafts
    assert import_to_drafts(cfg, str(_rocknum_spe1(tmp_path)), "RNIMP")["ok"]
    rv = DataService("reviewer", cfg)
    for p in rv.list_pending_reviews()["pending"]:
        rid = rv.get_qc_report(kind=p["kind"], version_id=p["version_id"])["qc_report"]["id"]
        assert rv.approve(kind=p["kind"], version_id=p["version_id"], qc_report_file_id=rid)["ok"]
    with closing(db.connect(cfg.database)) as con:
        assert con.execute("SELECT rock_selector FROM res_model_versions v JOIN res_models m ON m.id = v.res_model_id "
                           "WHERE m.name = 'RNIMP_RES'").fetchone()[0] == "ROCKNUM"
    spec = json.loads(next((cfg.file_store / "imports" / "RNIMP").glob("**/deck_spec.json")).read_text())
    spec.update({k: f"RNIMP_{k.upper()}" for k in ("fluid", "geo", "res", "well")}, name="RNIMP_REBUILT")
    d = b.build_deck(spec, cfg, origin="built")
    assert d["ok"] and "passed the OPM parser" in d["spoken_summary"], d
    text = _deck_text(cfg, d["deck_id"])
    assert text.index("ROCKOPTS") < text.index("\nROCK\n") and text.count("ROCKOPTS") == 1
    assert " 6* 2 /" in text.split("TABDIMS\n", 1)[1].split("\n", 1)[0]


# ------------------------------------------------------------------ Flow selects by ROCKNUM, not by the parser alone
def _run(cfg, deck_id):
    from tests.test_unit_systems import _run as run
    return run(cfg, deck_id)


def test_flow_gives_each_rocknum_region_its_record(cfg, models):
    """Same models (the same SCAL and contacts), three rock set-ups: one record by PVTNUM (base); by ROCKNUM with the same cr in both records
    (the same run); by ROCKNUM with a hundred times the cr in layers 2-3 (a different run). If Flow ignored ROCKNUM,
    the last would match the base."""
    pytest.importorskip("opm.simulators")
    from arsnt.deck.roundtrip import compare_summary
    spec = {"years": 1, "report": "monthly"}
    base = b.build_deck({"name": "RNBASE", **models, **spec, "res": _res(cfg, models, "RN_BASE", rock=_rock(3e-6))},
                        cfg)
    same = b.build_deck({"name": "RNSAME", **models, **spec, "res": _res(
        cfg, models, "RN_SAME", rock=_rock(3e-6, 3e-6), rock_regions="rocknum", regions={"ROCKNUM": LAYERS})}, cfg)
    big = b.build_deck({"name": "RNBIG", **models, **spec, "res": _res(
        cfg, models, "RN_BIG", rock=_rock(3e-6, 3e-4), rock_regions="rocknum", regions={"ROCKNUM": LAYERS})}, cfg)
    assert base["ok"] and same["ok"] and big["ok"]
    runs = {k: _run(cfg, d["deck_id"]) for k, d in (("base", base), ("same", same), ("big", big))}
    assert compare_summary(runs["base"], runs["same"])["passed"]
    assert not compare_summary(runs["base"], runs["big"])["passed"]
