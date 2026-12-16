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
