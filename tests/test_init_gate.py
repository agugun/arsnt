"""The initialisation gate: a deck's full run waits for a person to accept its initial state."""
import json
import shutil
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from arsnt.core import db, studies
from arsnt.core.errors import ToolError
from arsnt.deck import init_review as ir

pytestmark = pytest.mark.skipif(not shutil.which("flow"), reason="the initialisation view needs the OPM Flow binary")


def _hello_deck(cfg):
    from tests.test_init_view import hello_deck
    return hello_deck(cfg)          # the four hello models approved; the HELLO deck built and initialised


def test_full_run_waits_for_acceptance(cfg):
    from arsnt.servers.sim_server import SimService, wrap
    d = _hello_deck(cfg)
    con = db.connect(cfg.database)
    assert d["init_review"] == "waiting" and "accept-init" in d["spoken_summary"]
    assert ir.pending(con)[0]["id"] == d["deck_id"]
    r = wrap(SimService(cfg), "run_simulation")(deck_id=d["deck_id"])
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED and "accept-init" in r["message"]

    a = ir.accept(cfg, con, d["deck_id"], "tester")
    assert a["review"]["decision"] == "accepted" and a["review"]["init_view_sha256"]
    assert ir.pending(con) == [] and ir.state(con, d["deck_id"]) == "accepted"
    with pytest.raises(ToolError, match="already accepted"):
        ir.accept(cfg, con, d["deck_id"], "someone else")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        con.execute("DELETE FROM init_reviews")
    r = wrap(SimService(cfg), "run_simulation")(deck_id=d["deck_id"])
    assert r["ok"], r


def test_rejection_goes_to_the_model(cfg):
    from arsnt.servers.data_server import DataService, wrap
    d = _hello_deck(cfg)
    con = db.connect(cfg.database)
    with pytest.raises(ToolError, match="needs a comment"):
        ir.reject(cfg, con, d["deck_id"], "tester", " ")
    r = wrap(DataService("reviewer", cfg), "reject_init_view")(deck_id=d["deck_id"], comment="OWC too deep", to="res")
    assert r["ok"] and r["feedback"]["model_kind"] == "res" and "OWC too deep" in r["feedback"]["comment"]
    with pytest.raises(ToolError, match="was rejected by"):
        ir.require(cfg, con, d["deck_id"])
    v = wrap(DataService("run", cfg), "init_view")(deck_id=d["deck_id"])
    assert v["init_review"]["decision"] == "rejected"
    # agents can't accept: the tools are on the reviewer profile only
    from arsnt.servers.data_server import TOOLS
    assert all("accept_init_view" not in TOOLS[p] for p in TOOLS if p != "reviewer")


def test_auto_accept_only_when_every_check_passes(cfg):
    from arsnt.deck.build import build_deck
    _hello_deck(cfg)
    con = db.connect(cfg.database)
    auto = replace(cfg, auto_approve=True)
    ids = {k: con.execute(f"SELECT id FROM {k}_model_versions WHERE status = 'approved'").fetchone()[0]
           for k in ("fluid", "geo", "res", "well")}
    d = build_deck({"name": "HELLO2", **ids, "years": 1}, auto, origin="demo")
    assert d["init_review"] == "accepted" and "accepted automatically" in d["spoken_summary"]
    assert ir.latest(con, d["deck_id"])["reviewer"] == ir.AUTO_REVIEWER
    ir.require(auto, con, d["deck_id"])          # accepted automatically on its own view: it runs (#341)
    assert ir.auto_accept(auto, con, 0, {"checks": [{"check": "water below OWC", "status": "warn"}]}) == \
        {"auto": False, "reason": "water below OWC"}
    assert ir.auto_accept(cfg, con, 0, {"checks": []}) is None          # auto-approve off


def test_study_deck_task_needs_acceptance(cfg):
    d = _hello_deck(cfg)
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "GATE", "init gate", actor="t")
    for t in ("data", "fluid", "geo", "res", "well"):
        con.execute("UPDATE study_tasks SET status = 'done' WHERE task = ?", (t,))
    con.execute("UPDATE study_tasks SET status = 'in_progress' WHERE task = 'deck'")
    with pytest.raises(ToolError, match="hasn't been accepted"):
        studies.complete_task(con, "GATE", "deck", {"deck_id": d["deck_id"]}, cfg=cfg)
    ir.accept(cfg, con, d["deck_id"], "tester")
    r = studies.complete_task(con, "GATE", "deck", {"deck_id": d["deck_id"]}, cfg=cfg)
    assert r["unlocked"] == ["run"]


def test_cli_needs_a_person(cfg, monkeypatch, capsys, tmp_path):
    from arsnt.cli import main
    d = _hello_deck(cfg)
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(SystemExit, match="interactive terminal"):
        main(["--config", str(toml), "review", "accept-init", str(d["deck_id"])])
    out = capsys.readouterr().out
    assert "oil in place" in out and "results open --deck" in out
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "accept")
    main(["--config", str(toml), "review", "accept-init", str(d["deck_id"])])
    assert ir.state(db.connect(cfg.database), d["deck_id"]) == "accepted"


# ---------------------------------------------------------------- #341: the acceptance is still the deck's

def _accepted(cfg):
    d = _hello_deck(cfg)
    con = db.connect(cfg.database)
    ir.accept(cfg, con, d["deck_id"], "tester")
    ir.require(cfg, con, d["deck_id"])
    from arsnt.deck.init_view import folder_of
    return con, d["deck_id"], folder_of(cfg, con, d["deck_id"])


def _runs(cfg, deck_id):
    from arsnt.servers.sim_server import SimService, wrap
    return wrap(SimService(cfg), "run_simulation")(deck_id=deck_id)


def test_a_view_made_again_with_other_results_stops_the_run_until_accepted_again(cfg, monkeypatch, capsys, tmp_path):
    con, deck, folder = _accepted(cfg)
    view = json.loads((folder / "init_view.json").read_text())
    view["in_place"]["FOIP"] *= 1.5                                    # as if made again with other results
    (folder / "init_view.json").write_text(json.dumps(view, indent=1))
    r = _runs(cfg, deck)
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED and "made again, with other results" in r["message"]
    assert "accept-init" in r["message"] and "deck init" not in r["message"]
    with pytest.raises(ToolError, match="made again"):
        studies._check_result(con, "S", "deck", {"deck_id": deck}, False, cfg)
    # the terminal records a new decision, on the view as it is now
    from arsnt.cli import main
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "accept")
    main(["--config", str(toml), "review", "accept-init", str(deck)])
    assert ir.latest(con, deck)["view_json"] and json.loads(ir.latest(con, deck)["view_json"])["in_place"] == \
        view["in_place"]
    ir.require(cfg, con, deck)
    with pytest.raises(SystemExit, match="already accepted"):        # a standing acceptance stays the only one
        main(["--config", str(toml), "review", "accept-init", str(deck)])
    assert con.execute("SELECT COUNT(*) FROM init_reviews WHERE deck_id = ?", (deck,)).fetchone()[0] == 2


def test_a_changed_initial_state_with_the_same_summary_stops_the_run(cfg):
    con, deck, folder = _accepted(cfg)
    unrst = next(folder.glob("*.UNRST"))
    b = bytearray(unrst.read_bytes())
    b[-9] ^= 0xFF                                                       # one value of the 3D state, view untouched
    unrst.write_bytes(bytes(b))
    with pytest.raises(ToolError, match=r"initial-state files changed \(INIT_.*\.UNRST\)") as e:
        ir.require(cfg, con, deck)
    assert "arsnt deck init" in e.value.message
    with pytest.raises(ToolError, match="nothing was recorded"):       # nor accepted again on the old view
        ir.accept(cfg, con, deck, "tester")


def test_a_replaced_or_changed_deck_file_stops_the_run(cfg):
    from arsnt.core import models
    from arsnt.core.files import register_file
    con, deck, folder = _accepted(cfg)
    path = Path(con.execute("SELECT f.path FROM decks d JOIN files f ON f.id = d.deck_file_id WHERE d.id = ?",
                            (deck,)).fetchone()[0])
    before = path.read_bytes()
    path.write_bytes(before + b"\n-- a change\n")                       # changed bytes, the same file
    with pytest.raises(ToolError, match="its deck file changed"):
        ir.require(cfg, con, deck)
    path.write_bytes(before)
    ir.require(cfg, con, deck)                                          # the same bytes again: it runs
    other = path.with_name("OTHER.DATA")
    other.write_bytes(before)
    old_id = con.execute("SELECT deck_file_id FROM decks WHERE id = ?", (deck,)).fetchone()[0]
    fid = register_file(con, other, "deck")
    models.add_deck_file(con, deck, fid, "DATA2", main=True)            # replaced, even by the same bytes
    with pytest.raises(ToolError, match=rf"deck file was replaced \(file {old_id}, now file {fid}\)"):
        ir.require(cfg, con, deck)


def test_a_view_made_again_the_same_still_runs(cfg):
    from arsnt.deck.init_view import build_init_view
    con, deck, folder = _accepted(cfg)
    before = (folder / "init_view.json").read_bytes()
    v = build_init_view(cfg, con, deck)                                 # Flow again, the same deck
    assert (folder / "init_view.json").read_bytes() == before and v["view_sha256"] == ir.latest(con, deck)[
        "init_view_sha256"]
    assert set(v["made_from"]["case"]) == {f"{next(folder.glob('*.UNRST')).stem}.{x}" for x in ("EGRID", "INIT",
                                                                                              "UNRST")}
    ir.require(cfg, con, deck)
    assert _runs(cfg, deck)["ok"]


def test_a_decision_on_a_view_replaced_while_it_waits_is_refused(cfg, monkeypatch):
    """The view is checked again where the decision is recorded (#341), not only when it is read."""
    d = _hello_deck(cfg)
    con = db.connect(cfg.database)
    from arsnt.deck.init_view import folder_of
    p = folder_of(cfg, con, d["deck_id"]) / "init_view.json"
    shown = ir._shown

    def rebuilt_meanwhile(*a):
        shown(*a)
        p.write_text(p.read_text().replace('"FOIP": ', '"FOIP": 1'))  # arsnt deck init, between the read and the write
    monkeypatch.setattr(ir, "_shown", rebuilt_meanwhile)
    with pytest.raises(ToolError, match="made again.*nothing was recorded"):
        ir.accept(cfg, con, d["deck_id"], "tester")
    assert ir.state(con, d["deck_id"]) == "waiting"


def test_an_acceptance_from_before_records_only_its_view(cfg):
    """A view made before #341 records nothing it was made from: the gate compares its sha256 only."""
    con, deck, folder = _accepted(cfg)
    p = folder / "init_view.json"
    view = json.loads(p.read_text())
    view.pop("made_from")
    text = json.dumps(view, indent=1)
    p.write_text(text)
    import hashlib
    con.execute("INSERT INTO init_reviews(deck_id, decision, reviewer, init_view_sha256, view_json) "
                "VALUES (?, 'accepted', 'before', ?, ?)", (deck, hashlib.sha256(text.encode()).hexdigest(), text))
    con.commit()
    ir.require(cfg, con, deck)
    p.write_text(json.dumps({**view, "made_from": {"deck_file_id": 1}}, indent=1))     # made again by this version
    ir.require(cfg, con, deck)                                       # the same results: it still runs
    p.write_text(json.dumps({**view, "in_place": {**view["in_place"], "FOIP": 1.0}}, indent=1))   # other results
    with pytest.raises(ToolError, match="made again"):
        ir.require(cfg, con, deck)
    p.write_text("{")                                                # unreadable: not the view accepted
    with pytest.raises(ToolError, match="made again"):
        ir.require(cfg, con, deck)
