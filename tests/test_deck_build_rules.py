"""The deck builder's rules on four approved models (those built on SPE1's numbers, tests/spe1_models.py): demo and
real data never mix, a well pressure outside the fluid's PVT range is refused, and the res model must be the deck's
geo's (from test_deck_hello.py, #356)."""
import pytest

from arsnt.core.errors import ToolError
from arsnt.deck import build as b
from arsnt.deck.build import build_deck
from arsnt.servers.data_server import DataService

pytest.importorskip("opm.io")


@pytest.fixture
def models(cfg):
    from tests.spe1_models import clone
    return clone(cfg)["models"]


def test_demo_cannot_mix_with_real(cfg, models):
    with pytest.raises(ToolError, match="demo and non-demo"):
        build_deck({"name": "MIX", **models}, cfg, origin="demo")


def test_cross_check_pressure_outside_pvt(cfg, models):
    svc = DataService("deck", cfg)
    fluid = svc.get_model(kind="fluid", version_id=models["fluid"])
    geo = b.combine(svc.get_model(kind="geo", version_id=models["geo"]),
                    svc.get_model(kind="res", version_id=models["res"]))
    well = svc.get_model(kind="well", version_id=models["well"])
    assert not any("outside the PVT range" in p for p in b.cross_checks(fluid, geo, well))
    well["tables"]["well_events"][0]["bhp"] = 900.0          # bar: far above the PVT table
    assert any("outside the PVT range" in p for p in b.cross_checks(fluid, geo, well))


def test_deck_needs_the_res_model_of_its_geo(cfg, models):
    """A deck takes four approved models; the res version must be defined on the deck's geo version."""
    from tests import spe1_models as sm
    with pytest.raises(ToolError, match="spec.res is missing"):
        build_deck({"name": "NORES", **{k: v for k, v in models.items() if k != "res"}}, cfg)
    g2 = sm.build_geo(cfg)["version_id"]                      # a second geo version: the res is not defined on it
    rv = DataService("reviewer", cfg)
    rid = rv.get_qc_report(kind="geo", version_id=g2)["qc_report"]["id"]
    assert rv.approve(kind="geo", version_id=g2, qc_report_file_id=rid)["ok"]
    with pytest.raises(ToolError, match="defined on geo version"):
        build_deck({"name": "OTHERGEO", **models, "geo": g2}, cfg)


def _three(cfg, models):
    svc = DataService("deck", cfg)
    fluid = svc.get_model(kind="fluid", version_id=models["fluid"])
    geo = b.combine(svc.get_model(kind="geo", version_id=models["geo"]),
                    svc.get_model(kind="res", version_id=models["res"]))
    return fluid, geo, svc.get_model(kind="well", version_id=models["well"])


def _rock_problems(fluid, geo, well, passthrough=None):
    return [p for p in b.cross_checks(fluid, geo, well, passthrough) if p.startswith("ROCK has")]


def test_rock_records_must_be_one_per_pvt_region(cfg, models):
    """Without ROCKOPTS, OPM reads one ROCK record per PVTNUM region (TABDIMS NTPVT); a deck with another count
    fails its parser, so the build names the counts first (#482)."""
    fluid, geo, well = _three(cfg, models)
    assert len(geo["tables"]["rock"]) == 1 and b.pvt_regions(fluid["tables"]) == 1
    assert _rock_problems(fluid, geo, well) == []
    geo["tables"]["rock"].append(dict(geo["tables"]["rock"][0], region=2, cr=geo["tables"]["rock"][0]["cr"] * 2))
    [p] = _rock_problems(fluid, geo, well)
    assert p.startswith("ROCK has 2 record(s) but the fluid has 1 PVT region(s): without ROCKOPTS, Flow reads one "
                        "ROCK record per PVTNUM region")
    for t in ("pvto", "pvdg", "pvtw"):                     # the same fluid as two PVT regions: the counts agree
        fluid["tables"][t] += [dict(r, pvtnum=2) for r in fluid["tables"][t]]
    assert b.pvt_regions(fluid["tables"]) == 2 and _rock_problems(fluid, geo, well) == []
    geo["tables"]["rock"].pop()                            # one record, two PVT regions
    [p] = _rock_problems(fluid, geo, well)
    assert p.startswith("ROCK has 1 record(s) but the fluid has 2 PVT region(s)")


def test_a_rockopts_passthrough_lifts_the_rock_count_check(cfg, models):
    """A deck read back from its data may carry ROCKOPTS, which changes how many ROCK records OPM reads."""
    fluid, geo, well = _three(cfg, models)
    geo["tables"]["rock"].append(dict(geo["tables"]["rock"][0], region=2))
    assert _rock_problems(fluid, geo, well, {"PROPS": [{"raw_text": "PVTW\n 1 1 1 1 1 /\n"}]})
    assert _rock_problems(fluid, geo, well, {"PROPS": [{"raw_text": "ROCKOPTS\n 1* 1* ROCKNUM /\n"}]}) == []


def test_a_deck_with_one_rock_record_per_rock_region_is_refused_before_it_is_written(cfg, models):
    """An approved res model with two ROCK records on a one-PVT-region fluid: refused by name, no deck written; the
    same parser refusal it pre-empts is OPM's (#482)."""
    from arsnt.core import db
    from tests import spe1_models as sm
    rock = {"p_ref": 14.7 * sm.PSI, "cr": 3e-6 / sm.PSI}
    r = sm.build_res_model_with(cfg, models["geo"], rock=[dict(rock, region=1), dict(rock, region=2, cr=6e-6 / sm.PSI)])
    rv = DataService("reviewer", cfg)
    rid = rv.get_qc_report(kind="res", version_id=r)["qc_report"]["id"]
    assert rv.approve(kind="res", version_id=r, qc_report_file_id=rid)["ok"]
    con = db.connect(cfg.database)
    before = con.execute("SELECT COUNT(*) FROM decks").fetchone()[0]
    with pytest.raises(ToolError, match=r"ROCK has 2 record\(s\) but the fluid has 1 PVT region\(s\)") as e:
        build_deck({"name": "TWOROCK", **models, "res": r}, cfg)
    assert e.value.code == "CROSS_CHECK_FAILED"
    assert con.execute("SELECT COUNT(*) FROM decks").fetchone()[0] == before
    assert not (cfg.file_store / "decks" / "TWOROCK").exists()


def test_opm_refuses_a_rock_count_other_than_ntpvt():
    """The parser refusal the cross-check pre-empts (opm-common keyword ROCK: NTPVT records without ROCKOPTS)."""
    from opm.io.parser import ParseContext, Parser
    deck = ("RUNSPEC\nDIMENS\n 1 1 1 /\nOIL\nWATER\nMETRIC\nTABDIMS\n 1 {ntpvt} /\nGRID\nPROPS\nROCK\n{rock}\n")
    two = " 200 1e-4 /\n 250 5e-5 /"
    with pytest.raises(Exception, match="ROCK"):
        Parser().parse_string(deck.format(ntpvt=1, rock=two), ParseContext())
    assert len(Parser().parse_string(deck.format(ntpvt=2, rock=two), ParseContext())["ROCK"]) == 2
