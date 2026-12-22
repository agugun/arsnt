"""The importer stores ROCKNUM on the res version when the deck selects ROCK records by ROCKNUM (#493); other decks
keep ROCKNUM as a pass-through keyword. The existing region rules apply, and imports record, not refuse, findings."""
import json
from contextlib import closing
from pathlib import Path

import pytest

from arsnt.core import db
from arsnt.deck import build as b
from tests.test_rock_selector import _deck_text, _rocknum_spe1

pytest.importorskip("opm.io")
from arsnt.deck.importer import import_deck  # noqa: E402

ROCKNUM_LINE = "REGIONS\nROCKNUM\n 100*1 100*2 100*2 /\n"


def _variant(tmp_path, name, old, new) -> Path:
    text = _rocknum_spe1(tmp_path).read_text()
    assert text.count(old) == 1, old
    p = tmp_path / f"{name}.DATA"
    p.write_text(text.replace(old, new))
    return p


def _rocknum(imp):
    props = [p for p in imp["res"]["props"] if p["keyword"] == "ROCKNUM"]
    pt = [p for sec in imp["spec"]["passthrough"].values() for p in sec if p["keyword"] == "ROCKNUM"]
    cov = [c["handling"] for c in imp["coverage"]["keywords"] if c["keyword"] == "ROCKNUM"]
    return props, pt, cov


def _values(prop):
    text = Path(prop["file"]).read_text()
    out = []
    for tok in text.split("\n", 1)[1].split("/", 1)[0].split():
        n, _, v = tok.rpartition("*")
        out += [int(v)] * (int(n) if n else 1)
    return out


def test_a_rocknum_selector_deck_stores_its_rocknum(tmp_path):
    imp = import_deck(_rocknum_spe1(tmp_path), tmp_path / "out")
    props, pt, cov = _rocknum(imp)
    assert imp["res"]["header"]["rock_selector"] == "ROCKNUM" and pt == [] and cov == ["mapped"]
    assert len(props) == 1 and props[0].get("file") and _values(props[0]) == [1] * 100 + [2] * 200
    assert not any(p["keyword"] == "ROCKNUM" for p in imp["geo"]["props"])          # the res model's array


def test_a_uniform_rocknum_is_a_constant(tmp_path):
    imp = import_deck(_variant(tmp_path, "UNI", ROCKNUM_LINE, "REGIONS\nROCKNUM\n 300*2 /\n"), tmp_path / "out")
    props, pt, _ = _rocknum(imp)
    assert [(p.get("const_value"), p.get("file")) for p in props] == [(2.0, None)] and pt == []


def test_an_edit_on_rocknum_is_in_the_stored_array(tmp_path):
    deck = _variant(tmp_path, "EQ", ROCKNUM_LINE, ROCKNUM_LINE + "EQUALS\n 'ROCKNUM' 1 1 10 1 10 3 3 /\n/\n")
    props, pt, _ = _rocknum(import_deck(deck, tmp_path / "out"))
    assert _values(props[0]) == [1] * 100 + [2] * 100 + [1] * 100 and pt == []


@pytest.mark.parametrize("name, old, new", [
    ("SATSEL", "ROCKOPTS\n 1* 1* ROCKNUM /", "ROCKOPTS\n 1* 1* SATNUM /"),          # ROCKOPTS ... SATNUM
    ("PVTSEL", "ROCKOPTS\n 1* 1* ROCKNUM /\n", ""),                                # no ROCKOPTS: PVTNUM selects
])
def test_other_decks_keep_rocknum_as_pass_through(tmp_path, name, old, new):
    deck = _variant(tmp_path, name, old, new)
    if name == "PVTSEL":    # one record per PVT region again, so OPM reads the deck
        text = deck.read_text()
        i = text.index("\n 14.7 3E-4 /")
        deck.write_text(text[:i] + text[i + len("\n 14.7 3E-4 /"):])
    imp = import_deck(deck, tmp_path / "out")
    props, pt, cov = _rocknum(imp)
    assert props == [] and len(pt) == 1 and cov == ["passthrough"]
    assert "rock_selector" not in imp["res"]["header"]


def test_a_rockcomp_deck_keeps_rocknum_as_pass_through(tmp_path):
    deck = _variant(tmp_path, "RCOMP", "ROCKOPTS\n 1* 1* ROCKNUM /\n", "")
    text = deck.read_text()
    i = text.index("\n 14.7 3E-4 /")
    text = text[:i] + text[i + len("\n 14.7 3E-4 /"):]
    text = text.replace("\nGRID\n", "\nROCKCOMP\n REVERS 2 /\n\nGRID\n", 1)
    text = text.replace("\nREGIONS\n", "\nROCKTAB\n 1000 1.0 1.0\n 5000 1.01 1.0 /\n 1000 1.0 1.0\n 5000 1.02 1.0 /\n"
                                       "\nREGIONS\n", 1)
    deck.write_text(text)
    imp = import_deck(deck, tmp_path / "out")
    props, pt, cov = _rocknum(imp)
    assert props == [] and len(pt) == 1 and cov == ["passthrough"]


def _approve_all(cfg):
    from arsnt.servers.data_server import DataService
    rv = DataService("reviewer", cfg)
    for p in rv.list_pending_reviews()["pending"]:
        rid = rv.get_qc_report(kind=p["kind"], version_id=p["version_id"])["qc_report"]["id"]
        assert rv.approve(kind=p["kind"], version_id=p["version_id"], qc_report_file_id=rid)["ok"]


def test_the_rebuilt_deck_and_the_dataset(cfg, tmp_path):
    from arsnt.deck.import_pipeline import import_to_drafts
    from arsnt.validators.rock_qc_dataset import read_rock_qc_dataset
    assert import_to_drafts(cfg, str(_rocknum_spe1(tmp_path)), "RNMAP")["ok"]
    _approve_all(cfg)
    spec = json.loads(next((cfg.file_store / "imports" / "RNMAP").glob("**/deck_spec.json")).read_text())
    spec.update({k: f"RNMAP_{k.upper()}" for k in ("fluid", "geo", "res", "well")}, name="RNMAP_REBUILT")
    d = b.build_deck(spec, cfg, origin="built")
    assert d["ok"] and "passed the OPM parser" in d["spoken_summary"], d
    text = _deck_text(cfg, d["deck_id"])
    regions = text.split("\nREGIONS\n", 1)[1]
    assert regions.count("ROCKNUM") == 1 and text.count("ROCKOPTS") == 1
    with closing(db.connect(cfg.database)) as c:
        vid = c.execute("SELECT v.id FROM res_model_versions v JOIN res_models m ON m.id = v.res_model_id "
                        "WHERE m.name = 'RNMAP_RES'").fetchone()[0]
        ds = read_rock_qc_dataset(c, vid)
    cov = ds["rock_record_selection_qc"]["coverage"]
    assert (cov["state"], cov["value_coverage"]["missing_records"], cov["problems"]) == ("evaluated", [], [])
    rocknum = next(r for r in ds["region_sources"] if r["keyword"] == "ROCKNUM")
    assert rocknum["source"] == "file" and rocknum["values_read"]
    assert any(o["scope"].get("keyword") == "ROCKNUM" for o in ds["outcomes"] if isinstance(o.get("scope"), dict))


def test_a_gap_is_reported_and_the_import_still_succeeds(cfg, tmp_path):
    from arsnt.deck.import_pipeline import import_to_drafts
    deck = _variant(tmp_path, "GAP", ROCKNUM_LINE, "REGIONS\nROCKNUM\n 100*1 200*3 /\n")
    text = deck.read_text().replace(" 1* 1* 1* 1* 1* 1* 1* 1* 1* 1* 1* 1* 2 /", " 1* 1* 1* 1* 1* 1* 1* 1* 1* 1* 1* 1* 3 /")
    i = text.index("\n 14.7 3E-4 /")
    deck.write_text(text[:i] + "\n 14.7 3E-4 /\n 14.7 3E-4 /" + text[i + len("\n 14.7 3E-4 /"):])
    r = import_to_drafts(cfg, str(deck), "RNGAP")
    assert r["ok"], r
    assert any("ROCKNUM values must run 1..N without gaps" in e for e in r["validator"]["res"]["errors"]), r


def test_flow_runs_the_rebuilt_deck_like_the_source(cfg, tmp_path):
    pytest.importorskip("opm.simulators")
    from arsnt.deck.import_pipeline import import_to_drafts, verify
    assert import_to_drafts(cfg, str(_rocknum_spe1(tmp_path)), "RNFLOW")["ok"]
    _approve_all(cfg)
    v = verify(cfg, "RNFLOW")
    assert v["ok"], v["spoken_summary"]
