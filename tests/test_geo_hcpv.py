"""Without an OWC the geo build doesn't call the pore volume hydrocarbon (#111): the zones' HCPV is left out, the
assumptions and the spoken summary give the pore volume and say why, and the QC's HCPV finding is n/a. With an OWC,
as before."""
import pytest

from arsnt.geo.pipeline import build_geo_model
from tests.test_geo_modeler import SPEC, write_inputs

NO_CONTACTS = {k: v for k, v in SPEC.items() if k != "contacts"}


def test_without_an_owc_the_hcpv_is_said_not_computed(cfg, tmp_path):
    tops, logs = write_inputs(tmp_path)
    g = build_geo_model(cfg, tops=tops, logs=logs, spec=NO_CONTACTS, name="NoOwc_Geo")
    assert g["ok"], g
    assert all(z["hcpv_rm3"] is None and z["pore_volume_rm3"] > 0 for z in g["zones"])
    said = [a for a in g["assumptions"] if a.startswith("no OWC in the geo spec")]
    pv = sum(z["pore_volume_rm3"] for z in g["zones"]) / 1e6
    assert said and f"the pore volume is {pv:.1f} million rm3" in said[0], g["assumptions"]
    assert "hydrocarbon pore volume" not in g["spoken_summary"].split(";")[0]
    assert f"pore volume {pv:.1f} million" in g["spoken_summary"] and "no OWC was given" in g["spoken_summary"]


def test_with_an_owc_as_before(cfg, tmp_path):
    tops, logs = write_inputs(tmp_path)
    g = build_geo_model(cfg, tops=tops, logs=logs, spec=SPEC, name="Owc_Geo")
    assert g["ok"] and all(z["hcpv_rm3"] is not None for z in g["zones"])
    assert not [a for a in g["assumptions"] if a.startswith("no OWC")]
    assert "hydrocarbon pore volume" in g["spoken_summary"]


@pytest.mark.qc
def test_the_qc_says_n_a_without_an_owc(cfg, tmp_path):
    import json
    from pathlib import Path
    tops, logs = write_inputs(tmp_path)
    g = build_geo_model(cfg, tops=tops, logs=logs, spec=NO_CONTACTS, name="NoOwcQc_Geo")
    f = json.loads((Path(g["qc_notebook"]).with_name("qc_summary.json")).read_text())["findings"]
    hc = [x for x in f if x["check"] == "Hydrocarbon pore volume"]
    assert hc and hc[0]["status"] == "n/a" and "no OWC in the spec" in hc[0]["detail"], hc
