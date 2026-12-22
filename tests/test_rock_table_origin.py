"""Per-SATNUM table origin in the rock dataset (#489): Corey parameters given or defaulted, measured tables with their
source and the stored rows whose Pc was not given, imported, not recorded and invalid. Evidence only."""
import json

import pytest

from arsnt.contract import COMMANDS
from arsnt.res.corey import COREY_DEFAULTS
from arsnt.validators import rock_qc_dataset as dataset
from arsnt.validators.rock_qc_dataset import read_rock_qc_dataset
from tests.test_rock_endpoints import con, insert, sgof, swof, version  # noqa: F401  (con is a fixture)

SWOF = [(0.2, 0.0, 1.0, None), (0.5, 0.1, 0.3, 0.4), (0.8, 0.4, 0.0, None)]
SGOF = [(0.0, 0.0, 1.0, None), (0.5, 0.6, 0.0, None)]


def _spec_rows(rows, sat, pc):
    return [{sat: s, "krw" if sat == "sw" else "krg": a, "krow" if sat == "sw" else "krog": b, pc: p}
            for s, a, b, p in rows]


def _v(con, name, scal=None, satnums=(1,), origin=None, spec_json=...):
    vid = version(con, name)
    if spec_json is ...:
        spec_json = None if scal is None else json.dumps({"res_spec": {"scal": scal}})
    con.execute("UPDATE res_model_versions SET spec_json = ?, origin = COALESCE(?, origin) WHERE id = ?",
                (spec_json, origin, vid))
    for s in satnums:                                   # what scal_tables stores: a blank Pc as 0
        swof(con, vid, [(a, b, c, p or 0.0) for a, b, c, p in SWOF], satnum=s)
        sgof(con, vid, [(a, b, c, p or 0.0) for a, b, c, p in SGOF], satnum=s)
    return vid


def _origin(con, vid):
    ds = read_rock_qc_dataset(con, vid)
    json.dumps(ds, allow_nan=False)
    return ds["rock_table_origin"]


def _params(entry):
    return {p["parameter"]: (p["state"], p["value"]["value"], p["default"]["value"]) for p in entry["corey"]}


def test_corey_given_and_defaulted(con):
    given = {k: v + 0.01 for k, v in COREY_DEFAULTS.items()}
    o = _origin(con, _v(con, "CA", [dict(given, satnum=1, name="Good sand", source="lab report 7"),
                                    {"satnum": 2, "swc": 0.15, "nw": 3}], satnums=(1, 2)))
    assert [(e["satnum"]["value"], e["origin"]) for e in o] == [("1", "corey"), ("2", "corey")]
    assert all(s == "given" for s, _, _ in _params(o[0]).values()) and list(_params(o[0])) == list(COREY_DEFAULTS)
    assert (o[0]["name"], o[0]["source"]) == ({"state": "given", "value": "Good sand"},
                                              {"state": "given", "value": "lab report 7"})
    p2 = _params(o[1])
    assert p2["swc"] == ("given", "0.15", "0.2") and p2["nw"][0] == "given"
    assert p2["sorw"] == ("defaulted", "0.2", "0.2") and p2["krg_max"] == ("defaulted", "0.8", "0.8")
    assert o[1]["source"] == {"state": "not_given", "value": None} and o[1]["pc_not_given"] is None


def test_one_rock_type_as_a_dict_is_satnum_1(con):
    o = _origin(con, _v(con, "CD", {"swc": 0.1}))
    assert o[0]["origin"] == "corey" and _params(o[0])["swc"][0] == "given"


def test_measured_tables_and_pc_not_given(con):
    t = {"satnum": 1, "source": "SCAL report", "swof": _spec_rows(SWOF, "sw", "pcow"),
         "sgof": _spec_rows(SGOF, "sg", "pcog")}
    o = _origin(con, _v(con, "M", [t]))[0]
    assert (o["origin"], o["corey"], o["source"]["value"]) == ("measured_tables", None, "SCAL report")
    refs = [(r["table"], r["key"][-1]["value"]) for r in o["pc_not_given"]]
    assert refs == [("swof", "0.2"), ("swof", "0.8"), ("sgof", "0.0"), ("sgof", "0.5")]   # not the measured 0.4
    assert o["pc_not_given_unmatched"] == []
    no_source = dict(t, source=None)
    assert _origin(con, _v(con, "MN", [no_source]))[0]["source"] == {"state": "not_given", "value": None}


def test_mixed_rock_types(con):
    t = {"satnum": 2, "swof": _spec_rows(SWOF, "sw", "pcow"), "sgof": _spec_rows(SGOF, "sg", "pcog")}
    o = _origin(con, _v(con, "X", [{"satnum": 1, "nw": 2.5}, t], satnums=(1, 2)))
    assert [e["origin"] for e in o] == ["corey", "measured_tables"]


@pytest.mark.parametrize("kw, expect", [
    (dict(origin="imported", scal=None, spec_json=json.dumps({"data_source": {"deck": "X.DATA"}})), "imported_deck"),
    (dict(spec_json=None), "not_recorded"),
    (dict(spec_json=json.dumps({"res_spec": {}})), "not_recorded"),
    (dict(spec_json="{broken"), "invalid"),
    (dict(spec_json=json.dumps({"res_spec": {"scal": 7}})), "invalid"),
    (dict(spec_json=json.dumps({"res_spec": {"scal": [{"satnum": "one"}]}})), "invalid"),
])
def test_whole_version_states(con, kw, expect):
    o = _origin(con, _v(con, f"W{expect}{len(str(kw))}", satnums=(1, 2), **kw))
    assert [e["origin"] for e in o] == [expect, expect] and all(e["reason"] for e in o)


def test_per_satnum_states(con):
    scal = [{"satnum": 1, "nw": "high"}, {"satnum": 3, "swc": 0.1}, {"satnum": 3, "swc": 0.2}, "junk"]
    o = _origin(con, _v(con, "PS", scal, satnums=(1, 2, 3, 4)))
    assert [(e["satnum"]["value"], e["origin"]) for e in o] == [
        ("1", "invalid"), ("2", "not_recorded"), ("3", "invalid"), ("4", "invalid")]
    assert "not finite" in o[0]["reason"] and "more than once" in o[2]["reason"]


def test_the_rest_of_the_dataset_is_unchanged(con, monkeypatch):
    vid = _v(con, "U", [{"satnum": 1, "nw": 2.5}])
    ds = read_rock_qc_dataset(con, vid)
    assert ds.pop("rock_table_origin")[0]["origin"] == "corey"
    monkeypatch.setattr(dataset.origin_mod, "evaluate", lambda *a: None)
    before = read_rock_qc_dataset(con, vid)
    before.pop("rock_table_origin")
    assert ds == before            # outcomes, counts, catalog, fingerprint (v2) and eligibility as without it
    assert ds["stored_source_fingerprint"]["format"] == "arsnt.rock_qc_source.v2"
    monkeypatch.undo()
    # the spec isn't fingerprinted (#489 decision 1): another spec on the same rows leaves the fingerprint as it was
    con.execute("UPDATE res_model_versions SET spec_json = ? WHERE id = ?",
                (json.dumps({"res_spec": {"scal": [{"satnum": 1, "nw": 3.5}]}}), vid))
    after = read_rock_qc_dataset(con, vid)
    assert after["stored_source_fingerprint"] == ds["stored_source_fingerprint"]
    assert _params(after["rock_table_origin"][0])["nw"][1] == "3.5"


def test_built_versions_from_the_res_build(cfg):
    """Through build_res_model, as every built version: a Corey rock type partly defaulted, and measured tables whose
    blank Pc rows are stored as 0."""
    from contextlib import closing

    from arsnt.core import db
    from tests import spe1_models as m
    geo = m.build_geo(cfg)["version_id"]
    corey = m.build_res_model_with(cfg, geo, "OC_COREY")
    swof_rows = [{"sw": 0.12, "krw": 0.0, "krow": 1.0}, {"sw": 0.5, "krw": 0.1, "krow": 0.3, "pcow": 0.2},
                 {"sw": 0.8, "krw": 0.4, "krow": 0.0}]
    sgof_rows = [{"sg": 0.0, "krg": 0.0, "krog": 1.0}, {"sg": 0.6, "krg": 0.6, "krog": 0.0}]
    tab = m.build_res_model_with(cfg, geo, "OC_TABLES", scal=[{"satnum": 1, "source": "lab", "swof": swof_rows,
                                                               "sgof": sgof_rows}])
    with closing(db.connect(cfg.database)) as c:
        oc = read_rock_qc_dataset(c, corey)["rock_table_origin"]
        ot = read_rock_qc_dataset(c, tab)
    assert oc[0]["origin"] == "corey" and _params(oc[0])["swc"] == ("given", "0.12", "0.2")
    assert _params(oc[0])["nw"][0] == "defaulted"
    o = ot["rock_table_origin"][0]
    assert o["origin"] == "measured_tables" and o["source"]["value"] == "lab"
    refs = {(r["table"], r["key"][-1]["value"]) for r in o["pc_not_given"]}
    assert refs == {("swof", "0.12"), ("swof", "0.8"), ("sgof", "0.0"), ("sgof", "0.6")}
    swof_stored = next(t for t in ot["tables"] if t["table"] == "swof")["rows"]
    zero = {r["ref"]["key"][-1]["value"]: r["values"]["pcow"]["value"] for r in swof_stored}
    assert {sw: float(zero[sw]) for sw in ("0.12", "0.8")} == {"0.12": 0.0, "0.8": 0.0}   # the stored stand-in 0


def test_contract_and_transport(cfg, con, tmp_path, capsys):
    from tests.test_rock_qc_contract import _command
    keys = COMMANDS["res qc-data"]["json"]
    assert keys.index("rock_table_origin") == keys.index("rock_record_selection_qc") + 1
    vid = _v(con, "T", [{"satnum": 1, "nw": 2.5}])
    con.commit()
    code, out, err = _command(capsys, cfg, tmp_path, vid)
    assert code == 0, err
    ds = json.loads(out)
    assert list(ds) == keys and ds == json.loads(json.dumps(read_rock_qc_dataset(con, vid)))
    assert ds["rock_table_origin"][0]["origin"] == "corey"
