"""ROCK record selection QA/QC evidence in the rock dataset (#490): selector provenance, ROCKNUM coverage that mirrors
the deck build's checks (#485), PVTNUM not determined, and deck behaviour stated, not guessed. Evidence only."""
import json

import pytest

from arsnt.contract import COMMANDS
from arsnt.validators import rock_qc_dataset as dataset
from arsnt.validators.rock_qc_dataset import read_rock_qc_dataset
from tests.test_rock_endpoints import con, swof, version  # noqa: F401  (con is a fixture)
from tests.test_rock_regions_diagnostics import array, constant, rock


def _v(con, name, selector="PVTNUM", records=(1, 2), origin=None, spec=None):
    vid = version(con, name)
    con.execute("UPDATE res_model_versions SET rock_selector = ?, origin = COALESCE(?, origin), spec_json = ? "
                "WHERE id = ?", (selector, origin, None if spec is None else
                                 (spec if isinstance(spec, str) else json.dumps(spec)), vid))
    swof(con, vid)
    for r in records:
        rock(con, vid, region=r)
    return vid


def _sel(con, vid):
    ds = read_rock_qc_dataset(con, vid)
    json.dumps(ds, allow_nan=False)
    return ds["rock_record_selection_qc"]


@pytest.mark.parametrize("selector, origin, spec, basis", [
    ("ROCKNUM", None, {"res_spec": {"rock_regions": "rocknum"}}, "res_spec_rock_regions"),
    ("PVTNUM", None, {"res_spec": {"rock_regions": "pvtnum"}}, "res_spec_rock_regions"),
    ("PVTNUM", None, {"res_spec": {}}, "default_pvtnum"),
    ("PVTNUM", None, None, "default_pvtnum"),
    ("ROCKNUM", "imported", {"data_source": {"deck": "X.DATA"}}, "imported_deck_rockopts"),
    ("PVTNUM", "imported", {"data_source": {"deck": "X.DATA"}}, "default_pvtnum"),
    ("ROCKNUM", None, {"res_spec": {}}, "not_determined"),               # column and spec disagree
    ("PVTNUM", None, {"res_spec": {"rock_regions": "rocknum"}}, "not_determined"),
    ("PVTNUM", None, "{not json", "not_determined"),
])
def test_provenance(con, selector, origin, spec, basis):
    s = _sel(con, _v(con, f"P{selector}{origin}{basis}{len(str(spec))}", selector, origin=origin, spec=spec))
    assert s["stored_selector"] == selector and s["provenance"]["basis"] == basis and s["provenance"]["reason"]


def test_pvtnum_coverage_is_not_determined(con, tmp_path):
    vid = _v(con, "PV", records=(1, 2, 3))
    array(con, vid, tmp_path, "ROCKNUM", "ROCKNUM\n4*1 4*7 /\n")      # a ROCKNUM array alone doesn't select records
    c = _sel(con, vid)["coverage"]
    assert (c["selected_array"], c["state"], c["problems"], c["value_coverage"]) == ("PVTNUM", "not_determined", [],
                                                                                      None)
    assert "NTPVT" in c["reason"] and len(c["records"]) == 3


def _codes(c):
    return [p["code"] for p in c["problems"]]


def test_rocknum_complete(con, tmp_path):
    vid = _v(con, "RC", "ROCKNUM", records=(1, 2, 3))
    array(con, vid, tmp_path, "ROCKNUM", "ROCKNUM\n4*1 4*2 /\n")
    c = _sel(con, vid)["coverage"]
    assert (c["state"], c["numbering"], _codes(c)) == ("evaluated", "contiguous_from_1", [])
    vc = c["value_coverage"]
    assert (vc["region_values"], vc["missing_records"], vc["records_not_referenced"]) == ([1, 2], [], [3])
    assert c["array"]["state"] == "verified"


def test_rocknum_value_without_record_and_gap(con, tmp_path):
    vid = _v(con, "RM", "ROCKNUM", records=(1, 3))
    array(con, vid, tmp_path, "ROCKNUM", "ROCKNUM\n4*1 2*2 2*3 /\n")
    c = _sel(con, vid)["coverage"]
    assert c["numbering"] == "gaps_or_repeats" and c["value_coverage"]["missing_records"] == [2]
    assert _codes(c) == ["records_not_numbered_1_to_n", "rocknum_value_without_record"]


def test_rocknum_constant(con):
    vid = _v(con, "RK", "ROCKNUM", records=(1,))
    constant(con, vid, "ROCKNUM", 2)
    c = _sel(con, vid)["coverage"]
    assert c["array"]["source"] == "constant" and c["value_coverage"]["missing_records"] == [2]
    assert _codes(c) == ["rocknum_value_without_record"]


def test_rocknum_without_an_array(con):
    c = _sel(con, _v(con, "RN", "ROCKNUM"))["coverage"]
    assert (c["state"], _codes(c)) == ("evaluated", ["no_rocknum_array"])
    assert c["value_coverage"]["state"] == "not_evaluated" and c["value_coverage"]["missing_records"] is None
    imp = _sel(con, _v(con, "RNI", "ROCKNUM", origin="imported"))["coverage"]   # kept as pass-through, not absent
    assert (imp["state"], _codes(imp)) == ("not_evaluated", []) and imp["reason"].startswith("imported:")


def test_rocknum_array_not_read_or_mismatched(con, tmp_path):
    vid = _v(con, "RR", "ROCKNUM")
    path = array(con, vid, tmp_path, "ROCKNUM", "ROCKNUM\n8*1 /\n")
    header, props, tables = dataset._capture(con, vid)
    unread = dataset.build(header, props, tables)["rock_record_selection_qc"]["coverage"]   # arrays not supplied
    assert (unread["state"], unread["reason"], unread["value_coverage"]["region_values"]) == \
        ("not_evaluated", "not_read", None)
    path.write_text("ROCKNUM\n8*9 /\n")                                  # bytes no longer match the registry
    c = _sel(con, vid)["coverage"]
    assert c["state"] == "not_evaluated" and c["array"]["state"] != "verified" and c["reason"] == c["array"]["reason"]
    assert c["numbering"] == "contiguous_from_1" and _codes(c) == []


def test_invalid_region_values_are_left_to_the_region_rules(con, tmp_path):
    vid = _v(con, "RI", "ROCKNUM")
    array(con, vid, tmp_path, "ROCKNUM", "ROCKNUM\n4*1 4*0 /\n")
    vc = _sel(con, vid)["coverage"]["value_coverage"]
    assert vc["state"] == "not_evaluated" and vc["reason"].startswith("invalid_region_values")


@pytest.mark.parametrize("origin, applies", [(None, "built_models"), ("imported", "imported_models")])
def test_deck_behaviour_is_stated_not_guessed(con, origin, applies):
    d = _sel(con, _v(con, f"D{origin}", origin=origin))["deck_behaviour"]
    assert d["state"] == "not_determined" and "ROCKOPTS" in d["rockopts"] and "ROCKCOMP" in d["rockcomp"]
    assert d["deck_build_checks"]["applies_to_this_version"] == applies
    assert ("this version is imported" in d["rockopts"]) == (origin == "imported")


def test_evidence_only_everything_else_unchanged(con, tmp_path, monkeypatch):
    vid = _v(con, "EV", "ROCKNUM", records=(1,))
    array(con, vid, tmp_path, "ROCKNUM", "ROCKNUM\n4*1 4*2 /\n")             # a value without a record
    ds = read_rock_qc_dataset(con, vid)
    sel = ds.pop("rock_record_selection_qc")
    assert sel["rule"] is None and _codes(sel["coverage"]) == ["rocknum_value_without_record"]
    monkeypatch.setattr(dataset.selection_mod, "evaluate", lambda *a: None)
    before = read_rock_qc_dataset(con, vid)
    before.pop("rock_record_selection_qc")
    assert ds == before                     # outcomes, counts, catalog, fingerprint and eligibility as without it
    assert not any("selection" in o["rule_id"] for o in ds["outcomes"])


def test_contract_and_transport(cfg, con, tmp_path, capsys):
    from tests.test_rock_qc_contract import _command
    keys = COMMANDS["res qc-data"]["json"]
    assert keys.index("rock_record_selection_qc") == keys.index("rock_pore_volume") + 1
    vid = _v(con, "T", "ROCKNUM", records=(1, 2), spec={"res_spec": {"rock_regions": "rocknum"}})
    array(con, vid, tmp_path, "ROCKNUM", "ROCKNUM\n4*1 4*2 /\n")
    con.commit()
    code, out, err = _command(capsys, cfg, tmp_path, vid)
    assert code == 0, err
    ds = json.loads(out)
    assert list(ds) == keys and ds == json.loads(json.dumps(read_rock_qc_dataset(con, vid)))
    assert ds["rock_record_selection_qc"]["provenance"]["basis"] == "res_spec_rock_regions"


def test_an_imported_rocknum_deck(cfg, tmp_path):
    """The importer stores ROCKNUM from the source deck's ROCKOPTS (#485): the block says so and reads its ROCKNUM."""
    pytest.importorskip("opm.io")
    from contextlib import closing

    from arsnt.core import db
    from arsnt.deck.import_pipeline import import_to_drafts
    from tests.test_rock_selector import _rocknum_spe1
    assert import_to_drafts(cfg, str(_rocknum_spe1(tmp_path)), "RNSEL")["ok"]
    with closing(db.connect(cfg.database)) as c:
        vid = c.execute("SELECT v.id FROM res_model_versions v JOIN res_models m ON m.id = v.res_model_id "
                        "WHERE m.name = 'RNSEL_RES'").fetchone()[0]
        s = read_rock_qc_dataset(c, vid)["rock_record_selection_qc"]
    assert s["provenance"]["basis"] == "imported_deck_rockopts"
    # its ROCKNUM stays a pass-through REGIONS keyword: not seen, so not evaluated, and no "no ROCKNUM array" problem
    c = s["coverage"]
    assert (c["state"], c["numbering"], c["problems"]) == ("not_evaluated", "contiguous_from_1", [])
    assert c["reason"].startswith("imported: the source deck's ROCKNUM is kept as a pass-through")
    assert s["deck_behaviour"]["deck_build_checks"]["applies_to_this_version"] == "imported_models"
