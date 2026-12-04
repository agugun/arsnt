"""A WAG injector's history keeps both phases (#124): each month's water and gas injection are their own events, a month
that took both is two (the continuing phase first, the other from mid-month, each at volume / its days), and the deck
writes each with its phase."""
import re

import pandas as pd
import pytest

from arsnt.well.ingest import monthly_history
from tests.test_well_modeler import approve, write_inputs

WELLS = {"I1": {"well_type": "INJECTOR", "preferred_phase": "WATER"}}


def history():
    """Monthly volumes: Jan water, Feb gas, Mar both (WAG switch mid-month), Apr nothing."""
    return pd.DataFrame([{"well_name": "I1", "date": d, "water_inj": wi, "gas_inj": gi} for d, wi, gi in (
        ("2026-01-01", 31_000.0, 0.0), ("2026-02-01", 0.0, 2_800_000.0), ("2026-03-01", 15_000.0, 1_600_000.0),
        ("2026-04-01", 0.0, 0.0))])


def test_each_phase_keeps_its_volume():
    ev = monthly_history(history(), WELLS)
    got = [(e["event_date"], e.get("inj_phase"), e["status"], round(e.get("inj_rate") or 0, 3)) for e in ev]
    # March continues with gas (February's phase) to the 15th, then water from the 16th: 15 and 16 days
    assert got == [("2026-01-01", "WATER", "OPEN", 1000.0), ("2026-02-01", "GAS", "OPEN", 100_000.0),
                   ("2026-03-01", "GAS", "OPEN", round(1_600_000 / 15, 3)),
                   ("2026-03-16", "WATER", "OPEN", round(15_000 / 16, 3)), ("2026-04-01", None, "SHUT", 0.0)]


@pytest.mark.skipif(pytest.importorskip("opm.io") is None, reason="needs opm")
def test_the_deck_writes_each_phase(cfg, tmp_path):
    from arsnt.deck.build import build_deck
    from arsnt.hello import models as hm
    from arsnt.well.pipeline import build_well_model
    files = write_inputs(tmp_path)
    h = pd.read_csv(files["history"])
    h = h[h["well_name"] == "P1"]
    i1 = history().assign(date=lambda d: d["date"])
    pd.concat([h, i1]).to_csv(files["history"], index=False)
    r = build_well_model(cfg, {k: str(v) for k, v in files.items()}, "WagT_Wells")
    assert r["ok"], r
    approve(cfg, "well", r["version_id"])
    f = hm.build_fluid(cfg, origin="built", name="WagT_Oil")
    g = hm.build_geo(cfg, origin="built", name="WagT_Geo")
    approve(cfg, "fluid", f["version_id"])
    approve(cfg, "geo", g["version_id"])
    r_ = hm.build_res(cfg, g["version_id"], origin="built", name="WagT_Res")
    approve(cfg, "res", r_["version_id"])
    d = build_deck({"name": "WagT", "fluid": "WagT_Oil", "geo": "WagT_Geo", "res": "WagT_Res", "well": "WagT_Wells",
                    "start_date": "2026-01-01", "end_date": "2026-08-01", "report": "monthly"}, cfg)
    assert d["ok"], d["validation_log"]
    text = open(d["path"]).read()
    inj = re.findall(r" 'I1' '(WATER|GAS)' 'OPEN' ([0-9.eE+]+)", text)
    assert [p for p, _ in inj] == ["WATER", "GAS", "GAS", "WATER"], inj
