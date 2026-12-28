"""The initialisation gate: a deck's full run waits for a person to accept its initial state."""
import json
import os
import re
from types import SimpleNamespace
import shutil
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from arsnt.core import db, studies
from arsnt.core.errors import ToolError
from arsnt.deck import init_review as ir

pytestmark = pytest.mark.skipif(not shutil.which("flow"), reason="the initialisation view needs the OPM Flow binary")


def _spe1(cfg):
    from tests.test_init_view import spe1
    return spe1(cfg)          # SPE1's four models approved; its deck built and initialised, waiting


def test_full_run_waits_for_acceptance(cfg):
    from arsnt.servers.sim_server import SimService, wrap
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    assert d["init_review"] == "waiting" and "accept-init" in d["spoken_summary"]
    assert ir.pending(cfg, con)[0]["id"] == d["deck_id"]
    r = wrap(SimService(cfg), "run_simulation")(deck_id=d["deck_id"])
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED and "accept-init" in r["message"]

    a = ir.accept(cfg, con, d["deck_id"], "tester")
    assert a["review"]["decision"] == "accepted" and a["review"]["init_view_sha256"]
    assert ir.pending(cfg, con) == [] and ir.state(con, d["deck_id"]) == "accepted"
    with pytest.raises(ToolError, match="already accepted"):
        ir.accept(cfg, con, d["deck_id"], "someone else")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        con.execute("DELETE FROM init_reviews")
    r = wrap(SimService(cfg), "run_simulation")(deck_id=d["deck_id"])
    assert r["ok"], r


def test_rejection_goes_to_the_model(cfg):
    from arsnt.servers.data_server import DataService, wrap
    d = _spe1(cfg)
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
    _spe1(cfg)
    con = db.connect(cfg.database)
    auto = replace(cfg, auto_approve=True)
    ids = {k: con.execute(f"SELECT id FROM {k}_model_versions WHERE status = 'approved'").fetchone()[0]
           for k in ("fluid", "geo", "res", "well")}
    d = build_deck({"name": "SPE1_2", **ids, "years": 1}, auto)
    assert d["init_review"] == "accepted" and "accepted automatically" in d["spoken_summary"]
    assert ir.latest(con, d["deck_id"])["reviewer"] == ir.AUTO_REVIEWER
    ir.require(auto, con, d["deck_id"])          # accepted automatically on its own view: it runs (#341)
    assert ir.auto_accept(auto, con, 0, {"checks": [{"check": "water below OWC", "status": "warn"}]}) == \
        {"auto": False, "reason": "water below OWC"}
    assert ir.auto_accept(cfg, con, 0, {"checks": []}) is None          # auto-approve off


def test_study_deck_task_needs_acceptance(cfg):
    d = _spe1(cfg)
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
    d = _spe1(cfg)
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
    d = _spe1(cfg)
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


def test_a_replaced_or_changed_deck_file_stops_the_run(cfg, tmp_path):
    from arsnt.core import models
    from arsnt.core.files import register_file
    from arsnt.servers.sim_server import SimService
    con, deck, folder = _accepted(cfg)
    run = models.run_file(con, deck)
    assert SimService(cfg)._deck(deck)["data_path"] == run["path"]     # the run starts from the file checked
    path = Path(run["path"])
    before = path.read_bytes()
    path.write_bytes(before + b"\n-- a change\n")                       # changed bytes, the same file
    with pytest.raises(ToolError, match="its deck file changed"):
        ir.require(cfg, con, deck)
    path.write_bytes(before)
    ir.require(cfg, con, deck)                                          # the same bytes again: it runs
    # another main file that runs don't start from (#341 review): the run, and so the gate, are unchanged
    elsewhere = tmp_path / "x" / "OTHER.DATA"
    elsewhere.parent.mkdir()
    elsewhere.write_bytes(before + b"\n-- not run\n")
    models.add_deck_file(con, deck, register_file(con, elsewhere, "deck"), "DATA2", main=True)
    assert SimService(cfg)._deck(deck)["data_path"] == run["path"]
    from arsnt.deck.init_view import _deck_row
    assert _deck_row(con, deck)["path"] == run["path"]                  # and the view is made from it
    ir.require(cfg, con, deck)
    # the file runs start from replaced, even by the same bytes
    other = tmp_path / "y" / path.name
    other.parent.mkdir()
    other.write_bytes(before)
    fid = register_file(con, other, "deck")
    con.execute("DELETE FROM deck_files WHERE deck_id = ? AND role = 'DATA'", (deck,))
    models.add_deck_file(con, deck, fid, "DATA", main=True)
    assert SimService(cfg)._deck(deck)["data_path"] == str(other)
    with pytest.raises(ToolError, match=rf"file it runs from was replaced \(file {run['id']}, now file {fid}\)"):
        ir.require(cfg, con, deck)


def test_an_include_or_flow_options_changed_stop_the_run(cfg, monkeypatch):
    from arsnt.core import models, studies as st
    con, deck, folder = _accepted(cfg)
    inc = Path(models.run_file(con, deck)["path"]).parent / "include" / "PORO.INC"
    inc.parent.mkdir()
    inc.write_text("PORO\n 0.2 /\n")                                   # a file runs can read beside the deck
    with pytest.raises(ToolError, match=r"files its runs read changed \(include/PORO.INC\)"):
        ir.require(cfg, con, deck)
    inc.unlink(); inc.parent.rmdir()
    (inc.parent.parent / "RUN.PRT").write_text("output")                # simulation output isn't an input
    ir.require(cfg, con, deck)
    monkeypatch.setattr(st, "deck_flow_options", lambda con, d: ["--ignore-keywords=SWATINIT"])
    with pytest.raises(ToolError, match=r"Flow options changed \(none -> --ignore-keywords=SWATINIT\)"):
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
    d = _spe1(cfg)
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


def test_an_acceptance_from_before_341_is_made_again_before_the_deck_runs(cfg):
    """A view made before #341 records nothing it was made from, its includes outside the deck's folder neither: the
    deck runs only once its view is made again and decided again (#352 review)."""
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
    with pytest.raises(ToolError, match="made before ARSNT recorded what a view is made from"):
        ir.require(cfg, con, deck)
    assert [d["id"] for d in ir.pending(cfg, con)] == [deck]
    assert ir.not_the_decks(cfg, con, deck, view, hashlib.sha256(text.encode()).hexdigest()) == ir.OLD
    from arsnt.deck.init_view import build_init_view
    build_init_view(cfg, con, deck)                                   # made again, decided again: it runs
    ir.accept(cfg, con, deck, "tester")
    ir.require(cfg, con, deck)


def test_the_check_inside_the_transaction(cfg, monkeypatch):
    """_ready hashes the files before the transaction; inside it, the view is compared again (#341 review)."""
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    from arsnt.deck.init_view import folder_of
    p = folder_of(cfg, con, d["deck_id"]) / "init_view.json"
    ready = ir._ready

    def remade_after_the_check(*a):
        out = ready(*a)
        p.write_text(p.read_text().replace('"deck_id"', '"deck_id" ', 1))
        return out
    monkeypatch.setattr(ir, "_ready", remade_after_the_check)
    with pytest.raises(ToolError, match="made again.*nothing was recorded"):
        ir.accept(cfg, con, d["deck_id"], "tester")
    assert ir.latest(con, d["deck_id"]) is None


def test_the_viewer_opens_the_case_the_gate_checks(cfg):
    from arsnt.deck.init_view import case_stem, init_case
    con, deck, folder = _accepted(cfg)
    (folder / "A.EGRID").write_bytes(b"unrelated")
    assert init_case(cfg, con, deck).name == f"{case_stem(folder)}.EGRID" and case_stem(folder).startswith("INIT_")
    from arsnt.deck.init_view import case_files
    gone = next(folder.glob("INIT_*.INIT"))
    gone.unlink()                                                       # a case file missing: a change
    assert case_files(folder)[gone.name] is None                        # recorded as missing, never left out
    with pytest.raises(ToolError, match=r"initial-state files changed \(INIT_.*\.INIT\)"):
        ir.require(cfg, con, deck)


def test_auto_accept_gets_the_digest_of_the_view_it_checked(cfg):
    from arsnt.deck.init_view import after_build
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    iv = after_build(cfg, con, d["deck_id"])["init_view"]
    assert len(iv["view_sha256"]) == 64
    auto = replace(cfg, auto_approve=True)
    assert ir.auto_accept(auto, con, d["deck_id"], {**iv, "view_sha256": "0" * 64}) == \
        {"auto": False, "reason": "the initialisation view changed after its checks were read"}
    no_digest = {k: v for k, v in iv.items() if k != "view_sha256"}
    assert ir.auto_accept(auto, con, d["deck_id"], no_digest)["auto"] is False     # nothing to tell it's this view
    assert ir.auto_accept(auto, con, d["deck_id"], iv) == {"auto": True}


def test_the_reviewer_server_and_verify_see_a_stale_acceptance(cfg):
    from arsnt.core import models
    from arsnt.servers.data_server import DataService, wrap
    con, deck, folder = _accepted(cfg)
    inc = Path(models.run_file(con, deck)["path"]).parent / "EXTRA.INC"
    inc.write_text("-- read by runs\n")
    v = wrap(DataService("run", cfg), "init_view")(deck_id=deck)        # made again: it records the new file
    assert v["init_review"]["decision"] == "waiting" and v["init_review"]["was"] == "accepted"
    assert "accepts it again" in v["spoken_summary"]
    r = ir.reference_accept(replace(cfg, verify_workspace=True), con, deck, {})
    assert r == {"accepted": False, "say": "not accepted: no reference off the reference"}


# ---------------------------------------------------------------- #345: a stale acceptance is listed as waiting

def test_a_stale_acceptance_is_listed_as_waiting(cfg, capsys, tmp_path):
    from arsnt.cli import main
    from arsnt.core import models
    from arsnt.doctor import _work
    con, deck, folder = _accepted(cfg)
    assert ir.pending(cfg, con) == []                                   # accepted, and still the deck's
    Path(models.run_file(con, deck)["path"]).with_name("PORO.INC").write_text("PORO\n 0.2 /\n")
    p = ir.pending(cfg, con)
    assert [(x["id"], x["was"]) for x in p] == [(deck, "tester")] and "files its runs read changed" in p[0]["since"]
    assert ir.pending(None, con) == []                                  # without the files, only no decision
    assert _work(con, "run-agent", cfg)[0]["waiting_init"] == p         # what doctor shows the agents
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    main(["--config", str(toml), "review", "list"])
    out = capsys.readouterr().out
    assert f"id={deck}" in out and "accepted by tester, but since then files its runs read changed (PORO.INC)" in out
    assert (f"waiting again: make its initialisation view again (arsnt deck init {deck}): files its runs read changed "
            f"(PORO.INC); then look at it") in out and f"(arsnt review accept-init {deck})" in out
    # accept-init alone would refuse: the same step decidable gives (#349)
    assert p[0]["decidable"] is False and p[0]["next"] in out
    assert "No model version is waiting for review." in out and "Nothing is waiting" not in out


def test_a_deck_that_cant_be_checked_never_hides_the_list(cfg, monkeypatch):
    import os
    con, deck, folder = _accepted(cfg)
    init = next(folder.glob("INIT_*.INIT"))
    os.chmod(init, 0)                                                   # a case file that can't be read
    try:
        if os.access(init, os.R_OK):
            pytest.skip("running as a user who reads any file")
        assert ir.pending(cfg, con)[0]["since"] == "its initial-state files can't be read"
    finally:
        os.chmod(init, 0o644)

    def broken(*a):
        raise FileNotFoundError("gone meanwhile")
    monkeypatch.setattr(ir, "_stale", broken)
    p = ir.pending(cfg, con)
    assert [x["id"] for x in p] == [deck] and p[0]["since"].startswith("it can't be checked (FileNotFoundError")


def test_the_study_and_scenario_runs_keep_the_gates_code(cfg, monkeypatch):
    from arsnt import cli
    from arsnt.forecast import scenarios as sc
    from arsnt.servers import sim_server
    con, deck, folder = _accepted(cfg)
    (folder / "init_view.json").write_text("{}")                        # made again, not accepted
    monkeypatch.setattr(sc, "_scenario", lambda con, study, name: {"id": 1, "deck_id": deck, "status": "ready",
                                                                     "run_id": None})
    r = sc.start(cfg, con, sim_server.wrap(sim_server.SimService(cfg), "run_simulation"), "S", "base")
    assert r["code"] == ir.NOT_ACCEPTED and "made again" in r["spoken_summary"]
    monkeypatch.setattr(studies, "status", lambda con, name: {"tasks": [{"task": "deck", "result": {"deck_id": deck}}]})
    started = []
    monkeypatch.setattr(studies, "start_task", lambda *a, **k: started.append(a))
    r = cli._study_run(cfg, con, "S")
    assert r["code"] == ir.NOT_ACCEPTED and "made again" in r["spoken_summary"]
    assert started == []                                                # refused before the run task starts
    toml = cfg.database.parent / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    import contextlib
    import io
    out = io.StringIO()
    with contextlib.redirect_stdout(out), pytest.raises(SystemExit) as e:
        cli.main(["--config", str(toml), "study", "run", "S"])
    assert e.value.code == 2 and out.getvalue().rstrip().endswith("[INIT_NOT_ACCEPTED]") and started == []


# ---------------------------------------------------------------- #347: what offers a run follows the gate

def test_study_status_shows_the_run_waiting_while_the_gate_refuses(cfg):
    from arsnt.cli import main
    con, deck, folder = _accepted(cfg)
    studies.init_study(con, cfg.studies_dir, "GATE", "init gate", actor="t")
    for t in ("data", "fluid", "geo", "res", "well"):
        con.execute("UPDATE study_tasks SET status = 'done' WHERE task = ?", (t,))
    con.execute("UPDATE study_tasks SET status = 'in_progress' WHERE task = 'deck'")
    studies.complete_task(con, "GATE", "deck", {"deck_id": deck}, cfg=cfg)
    run = lambda st: next(t for t in st["tasks"] if t["task"] == "run")       # noqa: E731
    assert run(studies.status(con, "GATE", cfg))["status"] == "ready"
    (folder / "init_view.json").write_text("{}")                         # made again, not accepted
    st = studies.status(con, "GATE", cfg)
    assert run(st)["status"] == "waiting" and "made again" in run(st)["note"]
    assert "run" not in [n["task"] for n in st["next"]] and "the run waits: deck" in st["spoken_summary"]
    assert run(studies.status(con, "GATE"))["status"] == "ready"         # without the workspace: the stored status
    from arsnt.servers.data_server import DataService, wrap
    st = wrap(DataService("run", cfg), "study_status")(name="GATE")
    assert run(st)["status"] == "waiting"
    import contextlib
    import io
    toml = cfg.database.parent / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        main(["--config", str(toml), "study", "status", "GATE"])
    assert "the run waits: deck" in out.getvalue() and "waiting" in next(
        line for line in out.getvalue().splitlines() if line.strip().startswith("run "))
    # the run task doesn't start while the gate refuses (#347 review), for the agent or the terminal
    r = wrap(DataService("run", cfg), "start_task")(name="GATE")
    assert not r["ok"] and "run can't start: deck" in r["message"]
    assert next(t for t in studies.status(con, "GATE")["tasks"] if t["task"] == "run")["status"] == "ready"
    # doctor: the run agent's task, waiting
    from arsnt.doctor import _work
    t = next(t for t in _work(con, "run-agent", cfg)[0]["tasks"] if t["study"] == "GATE")
    assert t["status"] == "waiting" and "made again" in t["note"]
    from arsnt.reports.study_report import build
    doc = build(cfg, con, "GATE")
    tasks_line = next(b[1][0] for b in doc.blocks if b[0] == "p" and str(b[1][0]).startswith("Tasks: "))
    assert "run waiting" in tasks_line and "run ready" not in tasks_line


def test_the_reviewer_lists_and_studio_reads_the_waiting_decks(cfg, capsys, tmp_path):
    from arsnt.cli import main
    from arsnt.contract import COMMANDS
    from arsnt.servers.data_server import DataService, wrap
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    r = wrap(DataService("reviewer", cfg), "list_pending_reviews")()
    assert [x["id"] for x in r["decks"]] == [d["deck_id"]] and r["decks"][0]["since"] is None
    assert r["decks"][0]["was"] is None
    from arsnt.deck.init_view import folder_of
    view = folder_of(cfg, con, d["deck_id"]) / "init_view.json"
    kept = view.read_bytes()
    view.unlink()                                                       # no view: accept-init can't work yet
    assert ir.what_next(cfg, con, d["deck_id"]).startswith(f"make deck {d['deck_id']}'s initialisation view")
    view.write_bytes(kept)
    assert ir.what_next(cfg, con, d["deck_id"]).startswith(f"accept deck {d['deck_id']}'s initial state")
    assert "deck SPE1's initial state" in r["spoken_summary"]
    ir.accept(cfg, con, d["deck_id"], "tester")
    assert wrap(DataService("reviewer", cfg), "list_pending_reviews")()["spoken_summary"] == \
        "Nothing is waiting for review."
    from arsnt.deck.init_view import folder_of
    (folder_of(cfg, con, d["deck_id"]) / "init_view.json").write_text("{}")
    r = wrap(DataService("reviewer", cfg), "list_pending_reviews")()
    assert "deck SPE1's initial state again (its initialisation view was made again" in r["spoken_summary"]
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    capsys.readouterr()
    main(["--config", str(toml), "review", "list", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert set(out) == set(COMMANDS["review list"]["json"]) and out["versions"] == []
    from arsnt.core import models
    from tests.test_decision_rules import waiting
    qc = cfg.file_store / "qc" / "report.html"
    qc.parent.mkdir(parents=True, exist_ok=True)
    qc.write_text("<html>qc</html>")
    _, vid, fid = waiting(cfg, qc)                                       # a version waiting too
    main(["--config", str(toml), "review", "list", "--json"])
    v = json.loads(capsys.readouterr().out)["versions"]
    submitted = models.header(con, "fluid", vid)["qc_ready_at"]
    assert [(x["kind"], x["version_id"], x["qc_ready_at"]) for x in v] == [("fluid", vid, submitted)] and submitted
    assert v[0]["qc_report"] and v[0]["model_name"] and v[0]["version"]
    assert out["decks"][0]["id"] == d["deck_id"] and out["decks"][0]["was"] == "tester"
    assert "made again" in out["decks"][0]["since"]
    assert out["decks"][0]["decidable"] is False                         # "{}" records nothing it was made from
    assert f"make its initialisation view again (arsnt deck init {d['deck_id']})" in out["decks"][0]["next"]


def _row(cfg, con, deck):
    return next(r for r in ir.pending(cfg, con) if r["id"] == deck)


def test_each_waiting_deck_says_whether_a_decision_would_be_recorded(cfg, monkeypatch):
    """decidable and next (#349): by the checks _ready makes, so a client offers only what Core records."""
    from arsnt.core import studies as st
    from arsnt.deck.init_view import folder_of
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck = d["deck_id"]
    view = folder_of(cfg, con, deck) / "init_view.json"
    r = _row(cfg, con, deck)
    assert r["decidable"] is True and f"arsnt review accept-init {deck}" in r["next"]          # no decision yet
    with monkeypatch.context() as m:
        m.setattr(st, "deck_flow_options", lambda con, d: ["--x"])     # its view no longer made from the deck
        assert _row(cfg, con, deck)["decidable"] is False
        assert ir.what_next(cfg, con, deck).startswith(f"deck {deck}'s initial state waits for a decision: make "
                                                       f"its initialisation view again (arsnt deck init {deck})")
    kept = view.read_bytes()
    view.unlink()
    r = _row(cfg, con, deck)
    assert r["decidable"] is False and r["next"].startswith(f"make its initialisation view (arsnt deck init {deck}")
    view.write_bytes(kept)
    ir.accept(cfg, con, deck, "tester")
    remade = json.loads(kept)
    remade["in_place"]["FOIP"] *= 1.5                                   # made again with other results
    view.write_text(json.dumps(remade))
    r = _row(cfg, con, deck)
    assert r["since"] == ir.REMADE and r["decidable"] is True               # Core records a decision on it
    monkeypatch.setattr(st, "deck_flow_options", lambda con, d: ["--ignore-keywords=SWATINIT"])
    r = _row(cfg, con, deck)                                            # then the options changed (Codex, #74)
    assert r["since"] == ir.REMADE and r["decidable"] is False
    assert "Flow options changed" in r["next"] and f"arsnt deck init {deck}" in r["next"]
    with pytest.raises(ToolError, match="Flow options changed"):         # as Core refuses it
        ir.accept(cfg, con, deck, "tester")


def test_a_rejection_recorded_while_an_acceptance_is_checked_stands(cfg, monkeypatch):
    """The decision _ready checks is the baseline _record compares (#349): another recorded meanwhile is refused."""
    con, deck, folder = _accepted(cfg)
    view = json.loads((folder / "init_view.json").read_text())
    view["in_place"]["FOIP"] *= 1.5
    (folder / "init_view.json").write_text(json.dumps(view))            # the acceptance no longer the deck's
    other = db.connect(cfg.database)
    check = ir.not_the_decks

    def rejected_meanwhile(*a, **k):
        out = check(*a, **k)
        if not k.get("before_341"):                                     # the check of the view decided on
            other.execute("INSERT INTO init_reviews(deck_id, decision, reviewer, comment, init_view_sha256, "
                          "view_json) VALUES (?, 'rejected', 'someone else', 'wrong contact', 'x', '{}')", (deck,))
            other.commit()
        return out
    monkeypatch.setattr(ir, "not_the_decks", rejected_meanwhile)
    with pytest.raises(ToolError, match="rejected by someone else meanwhile; nothing was recorded"):
        ir.accept(cfg, con, deck, "tester")
    assert ir.latest(con, deck)["decision"] == "rejected"


@pytest.mark.parametrize("change", ["include", "same size", "flow options"])
def test_a_change_after_the_files_were_hashed_records_nothing(cfg, monkeypatch, change):
    """_ready hashes the deck's files; they are rescanned just before the write transaction (#349)."""
    import os
    from arsnt.core import models, studies as st
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck = d["deck_id"]
    deck_file = Path(models.run_file(con, deck)["path"])
    inc = deck_file.parent / "PORO.INC"
    if change == "same size":                                           # a file beside the deck, in its view
        from arsnt.deck.init_view import build_init_view
        inc.write_text("PORO\n 0.2 /\n")
        build_init_view(cfg, con, deck)
    ready = ir._ready

    def changed_after_the_check(*a):
        out = ready(*a)
        if change == "include":
            inc.write_text("PORO\n 0.3 /\n")
        elif change == "same size":                                   # an edit that keeps the size: its time differs
            t = inc.stat().st_mtime_ns
            inc.write_text("PORO\n 0.3 /\n")
            os.utime(inc, ns=(t + 10**9, t + 10**9))
        else:
            monkeypatch.setattr(st, "deck_flow_options", lambda con, d: ["--ignore-keywords=SWATINIT"])
        return out
    monkeypatch.setattr(ir, "_ready", changed_after_the_check)
    with pytest.raises(ToolError, match="files or Flow options changed: make its initialisation view again"):
        ir.accept(cfg, con, deck, "tester")
    assert ir.latest(con, deck) is None


def test_a_change_while_the_files_are_hashed_records_nothing(cfg, monkeypatch):
    from arsnt.core import models
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck = d["deck_id"]
    from arsnt.deck import init_view
    deck_file = Path(models.run_file(con, deck)["path"])
    inc = deck_file.parent / "PORO.INC"
    inc.write_text("PORO\n 0.2 /\n")                                   # a file beside the deck, in its view
    init_view.build_init_view(cfg, con, deck)
    sha256_of = init_view.sha256_of

    def changed_while_hashed(path):                                      # just after its own hash
        out = sha256_of(path)
        if Path(path).name == inc.name and "0.2" in inc.read_text():
            inc.write_text("PORO\n 0.3 /\n")
        return out
    monkeypatch.setattr(init_view, "sha256_of", changed_while_hashed)
    with pytest.raises(ToolError, match="changed while they were checked"):
        ir.accept(cfg, con, deck, "tester")
    assert ir.latest(con, deck) is None


def test_a_linked_case_files_target_changed_after_the_check_records_nothing(cfg, monkeypatch):
    """case_files hashes where a link points: the stamp follows a case file's link too (#349 review)."""
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck = d["deck_id"]
    from arsnt.deck.init_view import folder_of
    unrst = next(folder_of(cfg, con, deck).glob("*.UNRST"))
    target = cfg.file_store / "elsewhere.UNRST"
    target.write_bytes(unrst.read_bytes())
    unrst.unlink()
    unrst.symlink_to(target)                                            # the same bytes, through a link
    ready = ir._ready

    def target_changed(*a):
        out = ready(*a)
        target.write_bytes(target.read_bytes() + b"\0")
        return out
    monkeypatch.setattr(ir, "_ready", target_changed)
    with pytest.raises(ToolError, match="files or Flow options changed"):
        ir.accept(cfg, con, deck, "tester")
    assert ir.latest(con, deck) is None


def test_options_put_back_while_a_standing_acceptance_is_checked_record_nothing(cfg, monkeypatch):
    """The stamp is taken before the standing decision is checked (#349 review): a rejection never lands on an
    acceptance that is the deck's again by then."""
    from arsnt.core import studies as st
    con, deck, folder = _accepted(cfg)
    opts = [["--x"]]
    monkeypatch.setattr(st, "deck_flow_options", lambda con, d: opts[0])
    stale = ir._stale

    def put_back(*a, **k):
        out = stale(*a, **k)
        opts[0] = []                                                    # as accepted, once the check saw it changed
        return out
    monkeypatch.setattr(ir, "_stale", put_back)
    with pytest.raises(ToolError, match="nothing was recorded"):    # checked on the options read with the stamp
        ir.reject(cfg, con, deck, "tester", "wrong contact")
    assert ir.latest(con, deck)["decision"] == "accepted"


def test_options_changed_only_while_the_acceptance_is_checked_change_nothing(cfg, monkeypatch):
    """Every check of a decision uses the options read once with the stamp (#349 review): options that differ only
    while the standing acceptance is checked never make it look stale."""
    from arsnt.core import studies as st
    con, deck, folder = _accepted(cfg)
    reads = iter([[], ["--x"]])                                         # changed for the second read only
    monkeypatch.setattr(st, "deck_flow_options", lambda con, d: next(reads, []))
    with pytest.raises(ToolError, match="already accepted"):
        ir.reject(cfg, con, deck, "tester", "wrong contact")
    assert ir.latest(con, deck)["decision"] == "accepted"


@pytest.mark.parametrize("decide", ["accept", "reject"])
def test_the_run_file_is_compared_under_the_write_lock(cfg, monkeypatch, decide):
    from arsnt.core import models
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck = d["deck_id"]
    from contextlib import contextmanager
    atomic, run_file = ir.atomic, models.run_file

    @contextmanager
    def another_registered_first(c):                                    # once the write transaction has begun
        with atomic(c):
            assert c.in_transaction
            monkeypatch.setattr(models, "run_file", lambda con, d: {**run_file(con, d), "id": 999})
            yield
    monkeypatch.setattr(ir, "atomic", another_registered_first)
    with pytest.raises(ToolError, match="files or Flow options changed"):
        ir.accept(cfg, con, deck, "tester") if decide == "accept" else ir.reject(cfg, con, deck, "tester", "x")
    assert ir.latest(con, deck) is None


def test_a_growing_run_log_doesnt_refuse_a_decidable_deck(cfg, monkeypatch):
    """The stamp holds only what the checks read: the view and its case files, not run.log (#349 review)."""
    from arsnt.deck.init_view import folder_of
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck = d["deck_id"]
    log = folder_of(cfg, con, deck) / "run.log"
    check = ir.not_the_decks

    def log_grows(*a, **k):
        with open(log, "a") as fh:
            fh.write("more\n")
        return check(*a, **k)
    monkeypatch.setattr(ir, "not_the_decks", log_grows)
    assert _row(cfg, con, deck)["decidable"] is True
    assert ir.accept(cfg, con, deck, "tester")["review"]["decision"] == "accepted"


@pytest.mark.parametrize("decide", ["accept", "reject"])
def test_no_folder_is_walked_under_the_write_lock(cfg, monkeypatch, decide):
    from arsnt.core import studies as st
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck = d["deck_id"]
    stamp, options = ir._stamp, st.deck_flow_options
    walked, read = [], []
    monkeypatch.setattr(ir, "_stamp", lambda *a: walked.append(con.in_transaction) or stamp(*a))
    monkeypatch.setattr(st, "deck_flow_options", lambda c, i: read.append(con.in_transaction) or options(c, i))
    r = ir.accept(cfg, con, deck, "tester") if decide == "accept" else ir.reject(cfg, con, deck, "tester", "x")
    assert r["review"]["decision"] == ("accepted" if decide == "accept" else "rejected")
    assert walked and not any(walked)                                   # every rescan before the transaction
    assert any(read)                                                    # the options read again under its lock


def test_no_folder_is_walked_under_the_write_lock_and_the_options_are_read_there(cfg, monkeypatch):
    """The files are rescanned before the write transaction; inside it, the Flow options are compared (#349 review)."""
    from arsnt.core import studies as st
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck = d["deck_id"]
    stamp = ir._stamp
    locked = []
    monkeypatch.setattr(ir, "_stamp", lambda *a: locked.append(con.in_transaction) or stamp(*a))
    atomic = ir.atomic
    opts = [[]]
    monkeypatch.setattr(st, "deck_flow_options", lambda con, d: opts[0])

    def options_changed_on_entry(c):
        opts[0] = ["--x"]                                              # after the rescan, before the write
        return atomic(c)
    monkeypatch.setattr(ir, "atomic", options_changed_on_entry)
    with pytest.raises(ToolError, match="files or Flow options changed"):
        ir.accept(cfg, con, deck, "tester")
    assert locked and not any(locked) and ir.latest(con, deck) is None
    monkeypatch.setattr(ir, "atomic", atomic)
    opts[0] = []
    assert ir.accept(cfg, con, deck, "tester")["review"]["decision"] == "accepted"
    assert locked and not any(locked)


def test_a_remade_view_that_is_decidable_is_recorded_and_status_follows_the_options(cfg, monkeypatch):
    from arsnt.core import studies as st
    con, deck, folder = _accepted(cfg)
    view = json.loads((folder / "init_view.json").read_text())
    view["in_place"]["FOIP"] *= 1.5
    (folder / "init_view.json").write_text(json.dumps(view))
    with monkeypatch.context() as m:
        m.setattr(st, "deck_flow_options", lambda con, d: ["--x"])       # then the options changed (#349)
        assert ir.what_next(cfg, con, deck).startswith(f"deck {deck}'s initial state was accepted, but since then "
                                                       f"{ir.REMADE}: make its initialisation view again (arsnt "
                                                       f"deck init {deck}): its study's Flow options changed")
    r = _row(cfg, con, deck)
    assert r["decidable"] is True and "look at it" in ir.what_next(cfg, con, deck)
    assert ir.accept(cfg, con, deck, "tester")["review"]["decision"] == "accepted"   # what decidable promised
    ir.require(cfg, con, deck)


def test_a_rejection_after_the_files_changed_records_nothing(cfg, monkeypatch):
    """reject() rescans the deck's files before its own transaction (#349 review), as accept() does."""
    from arsnt.core import models
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck = d["deck_id"]
    inc = Path(models.run_file(con, deck)["path"]).parent / "PORO.INC"
    ready = ir._ready

    def changed_after_the_check(*a):
        out = ready(*a)
        inc.write_text("PORO\n 0.3 /\n")
        return out
    monkeypatch.setattr(ir, "_ready", changed_after_the_check)
    with pytest.raises(ToolError, match="files or Flow options changed"):
        ir.reject(cfg, con, deck, "tester", "wrong contact")
    assert ir.latest(con, deck) is None


def _switch_during_the_standing_check(monkeypatch, change, restore, *, first_only=False):
    """change() while _stale checks the standing acceptance, restore() right after: a transient state."""
    stale, calls = ir._stale, []

    def checked(*a, **k):
        calls.append(1)
        if first_only and len(calls) > 1:
            return stale(*a, **k)
        change()
        try:
            return stale(*a, **k)
        finally:
            restore()
    monkeypatch.setattr(ir, "_stale", checked)


def test_a_run_file_switched_only_while_the_acceptance_is_checked_changes_nothing(cfg, monkeypatch):
    """The view's folder is the one read with the first stamp (#349 review): no other run-file lookup."""
    from arsnt.core import models
    con, deck, folder = _accepted(cfg)
    run_file, missing = models.run_file, [False]
    monkeypatch.setattr(models, "run_file", lambda c, d: {**run_file(c, d), "path": "/gone/SPE1.DATA"}
                        if missing[0] else run_file(c, d))
    _switch_during_the_standing_check(monkeypatch, lambda: missing.__setitem__(0, True),
                                      lambda: missing.__setitem__(0, False))
    with pytest.raises(ToolError, match="already accepted"):
        ir.reject(cfg, con, deck, "tester", "wrong contact")
    assert ir.latest(con, deck)["decision"] == "accepted"


def test_a_view_moved_aside_while_the_acceptance_is_checked_changes_nothing(cfg, monkeypatch):
    """An acceptance that looked out of date is checked again after the second stamp (#349 review)."""
    con, deck, folder = _accepted(cfg)
    view, aside = folder / "init_view.json", folder / "init_view.aside"
    _switch_during_the_standing_check(monkeypatch, lambda: view.rename(aside), lambda: aside.rename(view),
                                      first_only=True)
    with pytest.raises(ToolError, match="it is the deck's again; nothing was recorded"):
        ir.reject(cfg, con, deck, "tester", "wrong contact")
    assert ir.latest(con, deck)["decision"] == "accepted"


def test_another_case_in_the_view_folder_doesnt_refuse_a_decidable_deck(cfg, monkeypatch):
    """The stamp holds the selected case's files, as case_files hashes them (#349 review)."""
    from arsnt.deck.init_view import folder_of
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck = d["deck_id"]
    other = folder_of(cfg, con, deck) / "BACKUP.INIT"
    other.write_bytes(b"x")
    check = ir.not_the_decks

    def grows(*a, **k):
        with open(other, "ab") as fh:
            fh.write(b"x")
        return check(*a, **k)
    monkeypatch.setattr(ir, "not_the_decks", grows)
    assert _row(cfg, con, deck)["decidable"] is True
    assert ir.accept(cfg, con, deck, "tester")["review"]["decision"] == "accepted"


def test_a_view_check_without_a_status_is_shown_not_a_crash(cfg):
    """decidable says a decision would be recorded; the terminal shows the view it decides on (#349 review)."""
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    view, _ = ir._view(cfg, con, d["deck_id"])
    view["checks"] = [{"check": "water below the OWC"}, {"status": "pass"}]
    lines = ir.summary_lines(view)
    assert "[no status] water below the OWC" in lines and "[pass] a check" in lines



def _with_include(cfg):
    """An accepted deck that reads a file beside it (EXTRA.INC, comments only), its view made on it."""
    from arsnt.core import models
    from arsnt.deck.init_view import build_init_view
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck = d["deck_id"]
    deck_file = Path(models.run_file(con, deck)["path"])
    inc = deck_file.parent / "EXTRA.INC"
    inc.write_text("-- read by the deck: version 1\n")
    text = deck_file.read_text()
    assert text.count("RUNSPEC\n") == 1
    deck_file.write_text(text.replace("RUNSPEC\n", "RUNSPEC\nINCLUDE\n 'EXTRA.INC' /\n"))
    build_init_view(cfg, con, deck)
    ir.accept(cfg, con, deck, "tester")
    ir.require(cfg, con, deck)
    return con, deck, deck_file, inc


def _no_flow(monkeypatch) -> list:
    """Flow never starts (a test fails if it does); other programs (the CLI's own checks) do."""
    from arsnt.sim import runner
    popen, started = runner.subprocess.Popen, []

    def only_not_flow(cmd, *a, **k):
        line = " ".join(map(str, cmd))
        if "--output-dir=" in line or "opm.simulators" in line:          # runner.command's two forms
            started.append(cmd)
            pytest.fail("Flow started")
        return popen(cmd, *a, **k)
    monkeypatch.setattr(runner.subprocess, "Popen", only_not_flow)
    return started


def _after_prepare(monkeypatch, change):
    """change(run's deck copy) once prepare has made the run's folder: what the run is given, not its source."""
    from arsnt.sim import runner
    prepare = runner.prepare

    def prepared_then_changed(*a, **k):
        copy = prepare(*a, **k)
        change(copy)
        return copy
    monkeypatch.setattr(runner, "prepare", prepared_then_changed)


def _toml(cfg, tmp_path):
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    return str(toml)


@pytest.mark.parametrize("what", ["source deck file", "source include", "copied deck file", "linked include"])
def test_what_the_run_is_given_is_checked(cfg, monkeypatch, tmp_path, what):
    """The run's own folder is checked: a change made there after prepare, with the source untouched, is refused,
    as is one made to the source between the gate and the copy (#343)."""
    con, deck, deck_file, inc = _with_include(cfg)
    started = _no_flow(monkeypatch)
    other = tmp_path / "OTHER.INC"
    other.write_text("-- read by the deck: version 2\n")

    def change(copy):
        if what == "source deck file":
            deck_file.write_text(deck_file.read_text() + "\n-- replaced\n")
        elif what == "source include":
            inc.write_text("-- read by the deck: version 2\n")
        elif what == "copied deck file":
            copy.write_text(copy.read_text() + "\n-- replaced\n")
        else:
            (copy.parent / inc.name).unlink()
            (copy.parent / inc.name).symlink_to(other)
    if what.startswith("source"):
        from arsnt.sim import runner
        prepare = runner.prepare
        monkeypatch.setattr(runner, "prepare", lambda *a, **k: (change(None), prepare(*a, **k))[1])
    else:
        _after_prepare(monkeypatch, change)
    r = _runs(cfg, deck)
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED and "nothing was run" in r["message"]
    assert {"source deck file": "its deck file", "copied deck file": "its deck file",
            "source include": "files it reads (EXTRA.INC)", "linked include": "its run folder (EXTRA.INC)"}[what] in r["message"]
    assert started == []
    row = con.execute("SELECT status, note FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    assert row["status"] == "failed" and "isn't what its initial state was accepted on" in row["note"]


def test_a_rejection_recorded_after_the_gate_refuses_the_run(cfg, monkeypatch):
    con, deck, deck_file, inc = _with_include(cfg)
    _no_flow(monkeypatch)
    require = ir.require

    def then_rejected(c, k, d):
        require(c, k, d)
        k.execute("INSERT INTO init_reviews(deck_id, decision, reviewer, comment, init_view_sha256, view_json) "
                  "VALUES (?, 'rejected', 'someone', 'OWC too deep', ?, ?)",
                  (d, ir.latest(k, d)["init_view_sha256"], ir.latest(k, d)["view_json"]))
    monkeypatch.setattr(ir, "require", then_rejected)
    r = _runs(cfg, deck)
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED and "no longer accepted: it was rejected" in r["message"]


def test_flow_options_changed_between_the_gate_and_the_run_are_refused(cfg, monkeypatch):
    from arsnt.core import studies as st
    con, deck, deck_file, inc = _with_include(cfg)
    _no_flow(monkeypatch)
    require = ir.require

    def then_changed(*a, **k):
        require(*a, **k)
        monkeypatch.setattr(st, "deck_flow_options", lambda c, d: ["--enable-tuning=true"])
    monkeypatch.setattr(ir, "require", then_changed)
    r = _runs(cfg, deck)
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED
    assert "its Flow options (none accepted, --enable-tuning=true given)" in r["message"]


@pytest.mark.parametrize("engine", ["flow", "opm.simulators (Python)"])
def test_the_options_checked_are_those_flow_is_given(tmp_path, monkeypatch, engine):
    """The Python bindings take no options: a run on them is checked with none (#343 review). Options given once
    (an iterator) reach both the check and Flow."""
    from arsnt.sim import runner
    deck = tmp_path / "deck" / "D.DATA"
    deck.parent.mkdir()
    deck.write_text("RUNSPEC\n")
    py = [runner.sys.executable, "-c", runner._PY_RUN]
    monkeypatch.setattr(runner, "command", lambda d, o, f, opts: (
        ["/usr/bin/flow", str(d), f"--output-dir={o}", *opts], "flow") if engine == "flow" else ([*py, str(d)], engine))
    seen, ran = [], []
    monkeypatch.setattr(runner.subprocess, "Popen", lambda cmd, **k: ran.append((cmd, k)) or object())
    runner.start(deck, tmp_path / "run", options=iter(["--enable-tuning=true"]), check=lambda d, c, o: seen.append(o))
    if engine == "flow":
        assert seen == [["--enable-tuning=true"]] and "--enable-tuning=true" in ran[0][0]
    else:
        assert seen == [[]]


def test_a_checked_run_needs_a_new_folder(tmp_path, monkeypatch):
    """Nothing left in a folder is read, and no other run writes in it (#343 review)."""
    from arsnt.sim import runner
    deck = tmp_path / "deck" / "D.DATA"
    deck.parent.mkdir()
    deck.write_text("RUNSPEC\n")
    out = tmp_path / "run"
    out.mkdir()
    (out / "results.txt").write_text("kept")
    r = runner.run_deck(deck, out, check=lambda d, c, o: pytest.fail("checked"))
    assert not r["ok"] and "already exists" in r["message"]
    assert [p.name for p in out.iterdir()] == ["results.txt"]                   # nothing copied, nothing deleted
    monkeypatch.setattr(runner.subprocess, "Popen", lambda cmd, **k: object())
    runner.start(deck, out)                                                     # an unchecked run may reuse it


def test_arsnt_run_refuses_what_changed_in_its_folder(cfg, monkeypatch, tmp_path):
    from arsnt.cli import main
    con, deck, deck_file, inc = _with_include(cfg)
    _no_flow(monkeypatch)
    _after_prepare(monkeypatch, lambda copy: (copy.parent / inc.name).unlink() or
                   (copy.parent / inc.name).write_text("-- read by the deck: version 2\n"))
    with pytest.raises(SystemExit, match=r"its run folder \(EXTRA.INC\) changed since the gate checked them"):
        main(["--config", _toml(cfg, tmp_path), "run", "--deck", "SPE1"])


# a file or folder made unreadable is read anyway by root, as the apt check runs the tests (a container)
not_as_root = pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0,
                                 reason="root reads files whatever their permissions")


@not_as_root
def test_an_unreadable_file_refuses_the_run_and_marks_it_failed(cfg, monkeypatch):
    con, deck, deck_file, inc = _with_include(cfg)
    _no_flow(monkeypatch)
    _after_prepare(monkeypatch, lambda copy: inc.chmod(0))
    try:
        r = _runs(cfg, deck)
    finally:
        inc.chmod(0o644)
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED and "can't be read (EXTRA.INC)" in r["message"]
    assert con.execute("SELECT status FROM runs ORDER BY id DESC LIMIT 1").fetchone()["status"] == "failed"


def test_arsnt_run_takes_a_new_folder_each_time(cfg, tmp_path):
    """What an earlier run left is kept, and not read (#343 review)."""
    from arsnt.cli import main
    con, deck, deck_file, inc = _with_include(cfg)
    first = cfg.file_store / "runs" / f"SPE1_deck{deck}"
    first.mkdir(parents=True)
    (first / inc.name).write_text("-- read by the deck: an old copy\n")
    with pytest.raises(SystemExit) as e:
        main(["--config", _toml(cfg, tmp_path), "run", "--deck", "SPE1"])
    assert e.value.code == 0
    second = first.with_name(first.name + "_2")
    assert (second / inc.name).is_symlink() and (second / inc.name).resolve() == inc.resolve()
    assert (first / inc.name).read_text() == "-- read by the deck: an old copy\n"


def test_something_else_in_the_run_folder_refuses_the_run(cfg, monkeypatch):
    con, deck, deck_file, inc = _with_include(cfg)
    _no_flow(monkeypatch)
    _after_prepare(monkeypatch, lambda copy: (copy.parent / "SCHED.INC").write_text("WCONPROD\n/\n"))
    r = _runs(cfg, deck)
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED and "its run folder (SCHED.INC)" in r["message"]


def test_a_decision_recorded_while_the_run_is_checked_refuses_it(cfg, monkeypatch):
    from arsnt.deck import init_view
    con, deck, deck_file, inc = _with_include(cfg)
    _no_flow(monkeypatch)
    inputs, require, armed = init_view.inputs, ir.require, []

    def then_armed(*a, **k):
        require(*a, **k)
        armed.append(True)
    monkeypatch.setattr(ir, "require", then_armed)

    def rejected_meanwhile(path, *recorded):                            # while the run's check hashes the files
        out = inputs(path, *recorded)
        if not armed:
            return out
        r = ir.latest(con, deck)
        con.execute("INSERT INTO init_reviews(deck_id, decision, reviewer, comment, init_view_sha256, view_json) "
                    "VALUES (?, 'rejected', 'someone', 'OWC too deep', ?, ?)", (deck, r["init_view_sha256"], r["view_json"]))
        return out
    monkeypatch.setattr(init_view, "inputs", rejected_meanwhile)
    r = _runs(cfg, deck)
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED and "recorded while its run was checked" in r["message"]


@not_as_root
def test_a_folder_that_cant_be_listed_refuses_the_run(cfg, monkeypatch):
    con, deck, deck_file, inc = _with_include(cfg)
    _no_flow(monkeypatch)
    grid = deck_file.parent / "grid"
    _after_prepare(monkeypatch, lambda copy: grid.mkdir() or grid.chmod(0o111))   # Flow could open a known name
    try:
        r = _runs(cfg, deck)
    finally:
        grid.chmod(0o755) if grid.exists() else None
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED and "can't be read (grid)" in r["message"]


def test_the_walk_records_where_links_point(tmp_path):
    """A link pointed elsewhere changes the record, whatever path a run takes through it; each real folder is walked
    once (#343 review)."""
    from arsnt.deck.init_view import inputs
    deck = tmp_path / "D.DATA"
    deck.write_text("RUNSPEC\n")
    sub = tmp_path / "grid" / "sub"
    sub.mkdir(parents=True)
    (tmp_path / "grid" / "PORO.INC").write_text("grid")
    (sub / "PORO.INC").write_text("sub")
    (sub / "up").symlink_to(tmp_path / "grid")                                  # a link to a folder above
    (tmp_path / "grid" / "PORO.INIT").write_text("read through the link")
    (tmp_path / "D.INIT").write_text("an output")
    (tmp_path / "run.log").write_text("a log")
    before = inputs(deck)
    assert before["grid/sub/up/"] == str(tmp_path / "grid") and "grid/PORO.INIT" in before
    assert "D.INIT" not in before and "run.log" not in before
    (sub / "up").unlink()
    (sub / "up").symlink_to(sub)                                                # grid/sub/up/PORO.INC: other bytes
    assert inputs(deck)["grid/sub/up/"] == str(sub) and inputs(deck) != before
    (tmp_path / "z ->").write_text("a file named like a link's record")         # can't take the link's key
    (tmp_path / "z").symlink_to("grid")
    one = inputs(deck)
    (tmp_path / "z").unlink()
    (tmp_path / "z").symlink_to("grid/sub")
    assert one["z/"] == "grid" and inputs(deck)["z/"] == "grid/sub"


def test_folders_linked_into_themselves_are_walked_once(tmp_path):
    from arsnt.deck.init_view import inputs
    deck = tmp_path / "D.DATA"
    deck.write_text("RUNSPEC\n")
    level = tmp_path
    for i in range(45):                     # each level: a folder, and a relative link to it that sorts first
        (level / "d").mkdir()
        (level / "a").symlink_to("d")
        level = level / "d"
    (level / "PORO.INC").write_text("bottom")
    got = inputs(deck)
    assert sum(1 for k in got if k.endswith("PORO.INC")) == 1 and len(got) < 60


def test_a_link_back_to_the_decks_folder_runs(cfg, monkeypatch):
    """The run folder isn't walked: a link up to the deck's folder doesn't refuse an unchanged deck (#343 review)."""
    from arsnt.deck.init_view import build_init_view
    from arsnt.sim import runner
    con, deck, deck_file, inc = _with_include(cfg)
    (deck_file.parent / "grid").mkdir()
    (deck_file.parent / "grid" / "up").symlink_to(deck_file.parent)
    build_init_view(cfg, con, deck)
    ir.accept(cfg, con, deck, "tester")                                  # on the view made with the link
    made = json.loads(ir.latest(con, deck)["view_json"])["made_from"]["inputs"]
    assert made["grid/up/"] == str(deck_file.parent) and not any(k.startswith("grid/up/") and k != "grid/up/"
                                                                   for k in made)
    started = []
    monkeypatch.setattr(runner.subprocess, "Popen", lambda cmd, **k: started.append(cmd) or SimpleNamespace(pid=0))
    r = _runs(cfg, deck)
    assert r["ok"], r
    assert len(started) == 1


def test_the_run_check_refuses_an_acceptance_from_before_341(cfg, tmp_path):
    con, deck, deck_file, inc = _with_include(cfg)
    copy = tmp_path / deck_file.name
    copy.write_text("anything")
    old = dict(ir.latest(con, deck))
    view = json.loads(old["view_json"])
    view.pop("made_from")
    con.execute("INSERT INTO init_reviews(deck_id, decision, reviewer, comment, init_view_sha256, view_json) "
                "VALUES (?, 'accepted', 'before', NULL, ?, ?)", (deck, old["init_view_sha256"], json.dumps(view)))
    with pytest.raises(ToolError, match="made before ARSNT recorded"):
        ir.given(cfg, con, deck, deck_file, copy, [])


def test_any_error_before_flow_starts_marks_the_run_failed(cfg, monkeypatch):
    """Not left queued (#343 review)."""
    from arsnt.sim import runner
    con, deck, deck_file, inc = _with_include(cfg)

    def full(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(runner, "start", full)
    with pytest.raises(OSError, match="No space left"):                  # the tool's error, as before
        _runs(cfg, deck)
    row = con.execute("SELECT status, note FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    assert row["status"] == "failed" and "No space left on device" in row["note"]


def test_a_run_log_beside_the_deck_isnt_written_by_its_run(tmp_path, monkeypatch):
    """The run's own log would be written through a link to it (#343 review)."""
    from arsnt.sim import runner
    deck = tmp_path / "deck" / "D.DATA"
    deck.parent.mkdir()
    deck.write_text("RUNSPEC\n")
    (deck.parent / "run.log").write_text("the engineer's notes")
    monkeypatch.setattr(runner.subprocess, "Popen", lambda cmd, **k: SimpleNamespace(pid=0))
    monkeypatch.setattr(runner, "command", lambda d, o, f, opts: (["/usr/bin/flow", str(d), f"--output-dir={o}"], "flow"))
    runner.start(deck, tmp_path / "run", check=lambda d, c, o: None)
    assert not (tmp_path / "run" / "run.log").is_symlink()
    assert (deck.parent / "run.log").read_text() == "the engineer's notes"


def test_a_link_missing_from_the_run_folder_refuses_the_run(cfg, monkeypatch):
    con, deck, deck_file, inc = _with_include(cfg)
    _no_flow(monkeypatch)
    _after_prepare(monkeypatch, lambda copy: (copy.parent / inc.name).unlink())
    r = _runs(cfg, deck)
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED and "its run folder (EXTRA.INC)" in r["message"]


def test_a_link_back_to_the_decks_folder_records_what_its_top_leaves_out(tmp_path):
    """grid/up/D.INIT reads the output file the top of the folder leaves out (#343 review)."""
    from arsnt.deck.init_view import inputs
    deck = tmp_path / "D.DATA"
    deck.write_text("RUNSPEC\n")
    (tmp_path / "D.INIT").write_text("an output, read through the link")
    assert "D.INIT" not in inputs(deck)
    (tmp_path / "grid").mkdir()
    (tmp_path / "grid" / "up").symlink_to("..")
    before = inputs(deck)
    assert "D.INIT" in before
    (tmp_path / "D.INIT").write_text("replaced")
    assert inputs(deck) != before


def test_the_copy_changed_while_the_decks_folder_is_hashed_is_refused(cfg, monkeypatch):
    from arsnt.deck import init_view
    con, deck, deck_file, inc = _with_include(cfg)
    _no_flow(monkeypatch)
    inputs, require, armed = init_view.inputs, ir.require, []
    monkeypatch.setattr(ir, "require", lambda *a, **k: (require(*a, **k), armed.append(True)))

    def copy_changed_meanwhile(path, *recorded):
        out = inputs(path, *recorded)
        if armed:
            run = sorted((cfg.file_store / "runs").iterdir())[-1]
            (run / deck_file.name).write_text("-- replaced while the folder was hashed\n")
        return out
    monkeypatch.setattr(init_view, "inputs", copy_changed_meanwhile)
    r = _runs(cfg, deck)
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED and "its deck file" in r["message"]


def test_a_run_folder_beside_its_deck_is_refused(tmp_path):
    from arsnt.sim import runner
    deck = tmp_path / "D.DATA"
    deck.write_text("RUNSPEC\n")
    r = runner.run_deck(deck, tmp_path / "run1", check=lambda d, c, o: pytest.fail("checked"))
    assert not r["ok"] and "beside its deck file" in r["message"] and not (tmp_path / "run1").exists()


def test_files_changed_while_the_view_is_made_make_no_view(cfg, monkeypatch):
    """Flow may have read either version: the view would be of neither (#343 review)."""
    from arsnt.deck import init_view
    con, deck, deck_file, inc = _with_include(cfg)
    run = init_view._run

    def changed_while_made(*a, **k):
        out = run(*a, **k)
        inc.write_text("-- read by the deck: version 2\n")
        return out
    monkeypatch.setattr(init_view, "_run", changed_while_made)
    with pytest.raises(ToolError, match=r"changed while its initial state was made \(EXTRA.INC\)"):
        init_view.build_init_view(cfg, con, deck)


def _with_outside_include(cfg, tmp_path, include_line=None, accept=True):
    """An accepted deck that INCLUDEs a file outside its folder by absolute path (as Core's own decks include their
    registered grid and property files), and that file includes another by a path relative to the deck (#352)."""
    from arsnt.core import models
    from arsnt.deck.init_view import build_init_view
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck = d["deck_id"]
    deck_file = Path(models.run_file(con, deck)["path"])
    shared = tmp_path / "shared"
    shared.mkdir()
    outer = shared / "OUTER.INC"
    outer.write_text("-- outside: version 1\nINCLUDE\n 'NESTED.INC' /\n")
    nested = deck_file.parent / "NESTED.INC"               # Flow reads it against the deck's folder
    nested.write_text("-- nested\nINCLUDE\n '" + str(shared / "DEEP.INC") + "' /\n")
    deep = shared / "DEEP.INC"
    deep.write_text("-- deep: version 1\n")
    line = include_line or f"INCLUDE\n '{outer}' /\n"
    deck_file.write_text(deck_file.read_text().replace("RUNSPEC\n", "RUNSPEC\n" + line, 1))
    build_init_view(cfg, con, deck)
    if accept:
        ir.accept(cfg, con, deck, "tester")
        ir.require(cfg, con, deck)
    return con, deck, deck_file, outer, deep


def test_core_decks_record_their_registered_include_files(tmp_path):
    """The issue's case: Core's decks INCLUDE registered grid and property files by absolute path (deck.render's
    grid section, as the deck builder writes it) (#352)."""
    from arsnt.deck.init_view import _written, inputs
    from arsnt.deck.render import grid_section
    store = tmp_path / "files"
    store.mkdir()
    (store / "GRID.GRDECL").write_text("-- COORD and ZCORN\n")
    (store / "PORO.GRDECL").write_text("PORO\n 8*0.2 /\n")
    gh = {"nx": 2, "ny": 2, "nz": 2, "grid_type": "corner_point", "grid_file_id": 1}
    gt = {"geo_properties": [{"keyword": "PORO", "const_value": None, "path": str(store / "PORO.GRDECL")}],
          "faults": [], "fault_multipliers": []}
    deck = tmp_path / "deck" / "D.DATA"
    deck.parent.mkdir()
    deck.write_text("RUNSPEC\nGRID\n" + "".join(grid_section(gh, gt, {1: str(store / "GRID.GRDECL")})))
    keys = dict(_written(deck))
    assert {str(store / "GRID.GRDECL"), str(store / "PORO.GRDECL")} <= set(keys)
    before = inputs(deck, list(keys))
    (store / "PORO.GRDECL").write_text("PORO\n 8*0.3 /\n")
    assert inputs(deck, list(keys))[str(store / "PORO.GRDECL")] != before[str(store / "PORO.GRDECL")]

@pytest.mark.parametrize("which", ["outside", "nested outside"])
@pytest.mark.parametrize("how", ["rewritten", "replaced", "a link re-pointed"])
def test_an_include_outside_the_folder_changed_after_acceptance_stops_the_run(cfg, tmp_path, monkeypatch, which, how):
    con, deck, deck_file, outer, deep = _with_outside_include(cfg, tmp_path)
    f = outer if which == "outside" else deep
    text = "-- version 2\n" + ("INCLUDE\n 'NESTED.INC' /\n" if which == "outside" else "")
    if how == "rewritten":
        f.write_text(text)
    else:
        new = tmp_path / f"{f.name}.new"
        new.write_text(text)
        if how == "replaced":                      # as an exporter writes it: a new file renamed over the old
            os.replace(new, f)
        else:
            link = tmp_path / "link"
            link.symlink_to(new)
            os.replace(link, f)
    r = _runs(cfg, deck)
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED
    assert (outer if which == "outside" else deep).name in r["message"]
    assert [p["id"] for p in ir.pending(cfg, con)] == [deck]          # the deck waits again


def test_an_include_outside_the_folder_replaced_after_the_gate_is_refused(cfg, tmp_path, monkeypatch):
    con, deck, deck_file, outer, deep = _with_outside_include(cfg, tmp_path)
    _no_flow(monkeypatch)
    _after_prepare(monkeypatch, lambda copy: deep.write_text("-- deep: version 2\n"))
    r = _runs(cfg, deck)
    assert not r["ok"] and r["code"] == ir.NOT_ACCEPTED and "DEEP.INC" in r["message"]


def test_a_paths_alias_is_followed(cfg, tmp_path):
    con, deck, deck_file, outer, deep = _with_outside_include(
        cfg, tmp_path, include_line=f"PATHS\n 'SHARED' '{tmp_path / 'shared'}' /\n/\nINCLUDE\n '$SHARED/OUTER.INC' /\n")
    got = json.loads(ir.latest(con, deck)["view_json"])["made_from"]["inputs"]
    assert str(tmp_path / "shared" / "OUTER.INC") in got and str(deep) in got
    deep.write_text("-- deep: version 2\n")
    assert _runs(cfg, deck)["code"] == ir.NOT_ACCEPTED


@pytest.mark.parametrize("which", ["relative outside", "missing"])
def test_an_include_that_cant_be_checked_makes_no_view(cfg, which):
    """One reached by a relative path that leaves the deck's folder (runs would read another file), and a missing one
    (Flow can't read the deck), make no view (#352)."""
    from arsnt.core import models
    from arsnt.deck.init_view import build_init_view, folder_of
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck_file = Path(models.run_file(con, d["deck_id"])["path"])
    if which == "relative outside":
        for where in (deck_file.parent.parent, folder_of(cfg, con, d["deck_id"]).parent):
            where.mkdir(parents=True, exist_ok=True)
            (where / "ELSEWHERE.INC").write_text("NOECHO\n")
        line, match = "INCLUDE\n '../ELSEWHERE.INC' /\n", "outside its folder by a relative path"
    else:
        line, match = "INCLUDE\n '/nowhere/GONE.INC' /\n", "could not read the whole deck"
    deck_file.write_text(deck_file.read_text().replace("RUNSPEC\n", "RUNSPEC\n" + line, 1))
    with pytest.raises(ToolError, match=match):
        build_init_view(cfg, con, d["deck_id"])

def test_a_commented_out_include_isnt_followed(tmp_path):
    from arsnt.deck.init_view import _written
    shared = tmp_path / "shared"
    shared.mkdir()
    for n in ("OLD.INC", "NEW.INC"):
        (shared / n).write_text("NOECHO\n")
    deck = _deck(tmp_path, f"RUNSPEC\n-- INCLUDE\n--  '{shared}/OLD.INC' /\nINCLUDE\n-- its file:\n '{shared}/NEW.INC' /\n")
    got = dict(_written(deck))
    assert str(shared / "NEW.INC") in got and str(shared / "OLD.INC") not in got


def test_an_include_outside_the_folder_changed_while_a_decision_is_checked_records_nothing(cfg, tmp_path, monkeypatch):
    """Its size and time are read again before the decision's transaction, as the files beside the deck are (#352)."""
    con, deck, deck_file, outer, deep = _with_outside_include(cfg, tmp_path, accept=False)
    check = ir.not_the_decks

    def changed_after_its_hash(*a, **k):
        out = check(*a, **k)
        deep.write_text("-- deep: version 2, longer\n")
        return out
    monkeypatch.setattr(ir, "not_the_decks", changed_after_its_hash)
    with pytest.raises(ToolError, match="changed while they were checked"):
        ir.accept(cfg, con, deck, "tester")
    assert ir.latest(con, deck) is None


def _deck(tmp_path, text, name="D.DATA"):
    deck = tmp_path / "deck" / name
    deck.parent.mkdir(exist_ok=True)
    deck.write_text(text)
    return deck


def test_include_paths_are_read_as_opm_reads_them(tmp_path):
    """Keywords case ignored; a quoted path trimmed, its backslashes made slashes (#352 review)."""
    from arsnt.deck.init_view import _written
    shared = tmp_path / "shared"
    shared.mkdir()
    for n in ("A.INC", "B.INC", "C.INC"):
        (shared / n).write_text(f"-- {n}\n")
    deck = _deck(tmp_path, f"RUNSPEC\ninclude\n '{shared}/A.INC' /\nInclude -- the next one\n '  {shared}/B.INC  ' /\n"
                           f"INCLUDE\n '{str(shared).replace('/', chr(92))}{chr(92)}C.INC' /\n")
    got = dict(_written(deck))
    assert {str(shared / n) for n in ("A.INC", "B.INC", "C.INC")} <= set(got)


def test_paths_aliases_are_read_in_flows_order(tmp_path):
    """An alias defined in an included file counts from there; unquoted names; the first definition is kept, its
    name's case too (#352 review)."""
    from arsnt.deck.init_view import _written
    one, two = tmp_path / "one", tmp_path / "two"
    for d in (one, two):
        d.mkdir()
        (d / "PORO.INC").write_text(f"-- {d.name}\n")
    deck = _deck(tmp_path, "RUNSPEC\nINCLUDE\n 'ALIASES.INC' /\nINCLUDE\n '$SHARED/PORO.INC' /\n"
                           "INCLUDE\n '$shared/PORO.INC' /\n")
    (deck.parent / "ALIASES.INC").write_text(f"PATHS\n SHARED '{one}' /\n 'SHARED' '{two}' -- not kept\n /\n"
                                             f" shared '{two}' /\n/\n")
    got = dict(_written(deck))
    assert str(one / "PORO.INC") in got and str(two / "PORO.INC") in got


def test_an_include_reaching_outside_through_a_link_is_recorded(tmp_path):
    from arsnt.deck.init_view import _written
    (tmp_path / "shared" / "grid").mkdir(parents=True)
    (tmp_path / "shared" / "PORO.INC").write_text("-- outside\n")
    deck = _deck(tmp_path, "RUNSPEC\nINCLUDE\n 'grid/../PORO.INC' /\n")
    (deck.parent / "grid").symlink_to(tmp_path / "shared" / "grid")
    assert str(tmp_path / "shared" / "PORO.INC") in dict(_written(deck))


def test_a_link_outside_the_folder_re_pointed_inside_it_is_seen(tmp_path):
    """/shared/current.inc -> deck/A.INC, then -> deck/B.INC: the path written is recorded (#352 review)."""
    from arsnt.deck.init_view import _written, inputs
    deck = _deck(tmp_path, "")
    (tmp_path / "shared").mkdir()
    link = tmp_path / "shared" / "current.inc"
    deck.write_text(f"RUNSPEC\nINCLUDE\n '{link}' /\n")
    (deck.parent / "A.INC").write_text("PORO\n 0.2 /\n")
    (deck.parent / "B.INC").write_text("PORO\n 0.3 /\n")
    link.symlink_to(deck.parent / "A.INC")
    keys = list(dict(_written(deck)))
    assert keys == [str(link)]
    before = inputs(deck, keys)
    link.unlink()
    link.symlink_to(deck.parent / "B.INC")
    assert inputs(deck, keys) != before


@pytest.mark.parametrize("flags, files", [("", ["BASE.X0004"]), ("UNIFIN\n", ["BASE.UNRST"]),
                                          ("FMTIN\n", ["BASE.F0004"]), ("UNIFIN\nFMTIN\n", ["BASE.FUNRST"])])
def test_the_restart_file_flow_selects_is_recorded(tmp_path, flags, files):
    """The file RESTART reads, as Flow selects it from UNIFIN, FMTIN and the report step; not another one beside
    it. The last GDFILE, as written; each IMPORT (#352 review)."""
    from arsnt.deck.init_view import _written
    data = tmp_path / "data"
    data.mkdir()
    for n in ("PERM.bin", "OLD.EGRID", "GRID.EGRID", "BASE.UNRST", "BASE.FUNRST", "BASE.X0004", "BASE.F0004",
              "BASE.X0005"):
        (data / n).write_text(n)
    deck = _deck(tmp_path, f"RUNSPEC\n{flags}GRID\nGDFILE\n '{data}/OLD.EGRID' /\nGDFILE\n '{data}/GRID.EGRID' /\n"
                           f"IMPORT\n '{data}/PERM.bin' /\nSOLUTION\nRESTART\n '{data}/BASE' 4 /\n")
    got = set(dict(_written(deck)))
    assert got == {str(data / n) for n in ("PERM.bin", "GRID.EGRID", *files)}


def test_the_scan_only_adds(tmp_path):
    """It refuses nothing: a relative path leaving the folder is the dry run's (Flow may skip it), a well named
    INCLUDE in WELSPECS names no file, a sibling named ..grid.inc is the walk's (#352 review)."""
    from arsnt.deck.init_view import _written
    (tmp_path / "ELSEWHERE.INC").write_text("-- beside the folder\n")
    deck = _deck(tmp_path, "RUNSPEC\nINCLUDE\n '../ELSEWHERE.INC' /\nINCLUDE\n '..grid.inc' /\n"
                           "SCHEDULE\nWELSPECS\nINCLUDE\n'G' 1 1 1 OIL /\n/\n")
    (deck.parent / "..grid.inc").write_text("-- beside the deck\n")
    assert dict(_written(deck)) == {}


def test_what_flow_doesnt_read_refuses_no_view(cfg):
    """A relative include leaving the folder in a SKIP block, or after END: Flow doesn't read it, the view is made
    (#352 review)."""
    from arsnt.core import models
    from arsnt.deck.init_view import build_init_view
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck_file = Path(models.run_file(con, d["deck_id"])["path"])
    gone = "INCLUDE\n '../GONE.INC' /\n"
    deck_file.write_text(deck_file.read_text().replace("RUNSPEC\n", f"RUNSPEC\nSKIP\n{gone}ENDSKIP\n", 1)
                         + f"\nEND\n{gone}")
    build_init_view(cfg, con, d["deck_id"])
    assert ir.state(con, d["deck_id"]) == "waiting"


def test_the_checks_read_no_deck_text(cfg, tmp_path, monkeypatch):
    """The decision's checks, its stamps and the run's check hash the recorded files: no scan, no dry run
    (#352 review)."""
    from arsnt.deck import init_view
    from arsnt.sim import runner
    con, deck, deck_file, outer, deep = _with_outside_include(cfg, tmp_path, accept=False)

    def no(*a, **k):
        pytest.fail("the deck was read again")
    for name in ("_events", "_written", "_flow_reads", "_names_files"):
        monkeypatch.setattr(init_view, name, no)
    ir.accept(cfg, con, deck, "tester")
    ir.require(cfg, con, deck)
    monkeypatch.setattr(runner.subprocess, "Popen", lambda cmd, **k: SimpleNamespace(pid=0))
    assert _runs(cfg, deck)["ok"]


def test_files_inside_the_folder_are_the_walks_and_grids_arent_parsed(tmp_path, monkeypatch):
    """An absolute path straight into the deck's folder: the walk hashes it. A file naming no file-reading keyword
    (a grid) isn't parsed (#352 review)."""
    from arsnt.deck import init_view
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "GRID.INC").write_text("COORD\n 1 2 3 /\n")
    deck = _deck(tmp_path, f"RUNSPEC\nINCLUDE\n '{shared}/GRID.INC' /\nINCLUDE\n '{tmp_path}/deck/PORO.INC' /\n")
    (deck.parent / "PORO.INC").write_text("PORO\n 0.2 /\n")
    read = []
    events = init_view._events
    monkeypatch.setattr(init_view, "_events", lambda f: read.append(Path(f).name) or events(f))
    assert list(dict(init_view._written(deck))) == [str(shared / "GRID.INC")]
    assert read == ["D.DATA"]


def test_flow_lists_what_the_deck_reads(cfg, tmp_path):
    """OPM's own list, from Flow's dry run on the whole deck: an include outside the folder read in SCHEDULE (the
    view's run doesn't read it) is recorded (#352 review)."""
    from arsnt.core import models
    from arsnt.deck.init_view import _flow_reads, folder_of
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck_file = Path(models.run_file(con, d["deck_id"])["path"])
    folder = folder_of(cfg, con, d["deck_id"])
    before = _flow_reads(deck_file, folder, cfg.flow_bin, [], 300)
    assert {Path(k).name for k in before} == {"DZ.INC", "PERMX.INC", "PERMY.INC", "PERMZ.INC"}   # SPE1's own (#352)
    sched = tmp_path / "SCHED.INC"
    sched.write_text("NOECHO\n")
    text = deck_file.read_text()
    i = text.index("\nSCHEDULE")
    j = text.index("\n", i + 1)
    deck_file.write_text(text[:j + 1] + f"include -- in any case\n '{sched}' /\n" + text[j + 1:])
    assert _flow_reads(deck_file, folder, cfg.flow_bin, [], 300) == sorted([*before, str(sched)])


def test_an_unchanged_deck_with_includes_outside_its_folder_runs(cfg, tmp_path, monkeypatch):
    from arsnt.sim import runner
    con, deck, deck_file, outer, deep = _with_outside_include(cfg, tmp_path)
    started = []
    monkeypatch.setattr(runner.subprocess, "Popen", lambda cmd, **k: started.append(cmd) or SimpleNamespace(pid=0))
    r = _runs(cfg, deck)
    assert r["ok"], r
    assert len(started) == 1


def test_flow_lists_a_relative_include_leaving_the_folder_the_scan_misses(cfg):
    """'INCLUDE grid properties': OPM reads the keyword, the scan doesn't. The dry run still sees the file land
    beside its folder (#352 review)."""
    from arsnt.core import models
    from arsnt.deck.init_view import build_init_view, folder_of
    d = _spe1(cfg)
    con = db.connect(cfg.database)
    deck_file = Path(models.run_file(con, d["deck_id"])["path"])
    for where in (deck_file.parent.parent, folder_of(cfg, con, d["deck_id"]).parent):
        where.mkdir(parents=True, exist_ok=True)
        (where / "ELSEWHERE.INC").write_text("NOECHO\n")
    deck_file.write_text(deck_file.read_text().replace(
        "RUNSPEC\n", "RUNSPEC\nINCLUDE grid properties\n '../ELSEWHERE.INC' /\n", 1))
    with pytest.raises(ToolError, match=r"outside its folder by a relative path \(ELSEWHERE.INC\)"):
        build_init_view(cfg, con, d["deck_id"])


# ---------------------------------------------------------------- time zero (#394)
def _hide_step_zero(monkeypatch):
    """Restart files as OPM Flow 2024.10 wrote a view's before #394: beginning after the first step."""
    from arsnt.deck import roundtrip
    real = roundtrip._restart

    class Later:
        def __init__(self, rst):
            self.rst, self.report_steps = rst, [s for s in rst.report_steps if s != 0]

        def has(self, *a):
            return self.rst.has(*a)

        def __getitem__(self, key):
            return self.rst[key]
    monkeypatch.setattr(roundtrip, "_restart", lambda path: Later(real(path)))


def test_an_acceptance_of_a_view_without_time_zero_waits_again(cfg, monkeypatch):
    """An initial state accepted from a view whose restart file began after its first step was never the initial
    state: the deck waits for a person again. With step 0 there, the same acceptance stands."""
    con, deck, _folder = _accepted(cfg)
    _hide_step_zero(monkeypatch)
    with pytest.raises(ToolError) as e:
        ir.require(cfg, con, deck)
    # the day of the first step is Flow's: 1e-4 on 2026.04, about 8 s (9.25926e-05) on 2024.10 (#398)
    m = re.search(r"made from the state after its first step, not time zero \(its restart file begins at report "
                  r"step (\d+) \(day ([0-9.eE+-]+)\), not at time zero\): make it again", e.value.message)
    assert m, e.value.message
    from arsnt.deck.init_view import STEP_DAYS
    assert int(m.group(1)) == 1 and 0 < float(m.group(2)) <= STEP_DAYS
    assert [p["id"] for p in ir.pending(cfg, con)] == [deck]
    monkeypatch.undo()
    ir.require(cfg, con, deck)
    assert _runs(cfg, deck)["ok"]


def test_initial_state_is_never_read_at_a_later_step(cfg, monkeypatch):
    from arsnt.deck.init_view import initial_state
    _con, _deck, folder = _accepted(cfg)
    assert initial_state(folder)["state"]["PRESSURE"].size
    _hide_step_zero(monkeypatch)
    with pytest.raises(ToolError, match="begins at report step 1 .* not at time zero"):
        initial_state(folder)


def test_a_view_made_before_394_made_again_still_satisfies_its_acceptance(cfg, monkeypatch):
    """Upgrading changes nothing a decision was made on: on a Flow that writes step 0 anyway, the view's deck asking for
    restarts in SOLUTION too gives the same case files, so the same view, and the acceptance stands."""
    from arsnt.deck import init_view
    new = init_view.init_deck_text

    def before_394(text):
        lines = new(text).splitlines()
        i = lines.index("SOLUTION")
        assert lines[i + 1:i + 4] == ["RPTRST", init_view.RESTART_ASK, ""]
        return "\n".join(lines[:i + 1] + lines[i + 4:]) + "\n"
    monkeypatch.setattr(init_view, "init_deck_text", before_394)
    con, deck, folder = _accepted(cfg)
    before = (folder / "init_view.json").read_bytes()
    monkeypatch.undo()
    v = init_view.build_init_view(cfg, con, deck)
    assert init_view.RESTART_ASK in next(folder.glob("INIT_*.DATA")).read_text().split("SUMMARY")[0]
    assert (folder / "init_view.json").read_bytes() == before and v["view_sha256"] == ir.latest(con, deck)[
        "init_view_sha256"]
    ir.require(cfg, con, deck)


def test_the_view_deck_asks_for_restarts_in_solution():
    from arsnt.deck.init_view import RESTART_ASK, init_deck_text
    from tests.spe1_template import DECK
    lines = init_deck_text(DECK.read_text()).splitlines()
    sol, sch = lines.index("SOLUTION"), lines.index("SCHEDULE")
    assert RESTART_ASK == " 'BASIC=2' 'BO' 'BG' 'BW' 'RPORV' /"            # #608: Flow's FVFs and pore volume too
    assert lines[sol + 1:sol + 3] == ["RPTRST", RESTART_ASK] and lines[sch + 1:sch + 3] == ["RPTRST", RESTART_ASK]
