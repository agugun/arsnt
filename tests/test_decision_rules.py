"""One set of rules for a person's decision, whichever way it comes (#336): the terminal, the review workbench and
the reviewer server all go through models.decide, which checks and records in one transaction. A decision is on the
QC report the reviewer was shown; approval waits for every change comment to be answered."""
import argparse
import json
import shutil
from dataclasses import replace

import pytest

from arsnt import cli
from arsnt.core import db, models, review
from arsnt.geo.review_app import ReviewApp
from arsnt.servers.data_server import DataService, wrap
from tests.test_data_server import build_fluid, submit


def approvals(cfg):
    return db.connect(cfg.database).execute("SELECT COUNT(*) FROM approvals").fetchone()[0]


def waiting(cfg, qc_file):
    fl = DataService("fluid", cfg)
    vid = build_fluid(fl)
    r, fid = submit(fl, vid, qc_file)
    assert r["ok"], r
    return fl, vid, fid


def new_report(cfg, fl, vid, text="<html>qc, run again</html>"):
    """The modeler takes the version back, runs QC again and resubmits: same version id, another report."""
    p = cfg.file_store / "qc" / "report2.html"
    p.write_text(text)
    assert wrap(fl, "return_to_draft")(kind="fluid", version_id=vid)["ok"]
    fid = wrap(fl, "register_file")(path=str(p), kind="qc_report")["file_id"]
    assert wrap(fl, "submit_for_review")(kind="fluid", version_id=vid, qc_report_file_id=fid)["ok"]
    return fid


def test_reviewer_server_decides_on_the_report_shown(cfg, qc_file):
    fl, vid, fid = waiting(cfg, qc_file)
    rv = wrap(DataService("reviewer", cfg), "approve")
    newer = new_report(cfg, fl, vid)
    for decide, kw in ((rv, {}), (wrap(DataService("reviewer", cfg), "reject"), {"comment": "Psat high"})):
        r = decide(kind="fluid", version_id=vid, qc_report_file_id=fid, **kw)
        assert not r["ok"] and "changed since you looked" in r["message"] and "nothing was recorded" in r["message"]
    assert approvals(cfg) == 0
    r = rv(kind="fluid", version_id=vid, qc_report_file_id=newer)
    assert r["ok"] and r["header"]["status"] == "approved"


def test_no_report_no_decision(cfg, qc_file):
    fl = DataService("fluid", cfg)
    vid = build_fluid(fl)
    r = wrap(fl, "submit_for_review")(kind="fluid", version_id=vid, qc_report_file_id=None)
    assert not r["ok"] and "QC report file" in r["message"]        # the database keeps qc_ready with a report
    assert submit(fl, vid, qc_file)[0]["ok"]
    rv = DataService("reviewer", cfg)
    for tool, kw in (("approve", {}), ("reject", {"comment": "no report"})):   # the terminal sent none (#336)
        r = wrap(rv, tool)(kind="fluid", version_id=vid, qc_report_file_id=None, **kw)
        assert not r["ok"] and "which QC report" in r["message"]
    assert approvals(cfg) == 0


def test_open_change_comment_blocks_approval_only(cfg, qc_file):
    fl, vid, fid = waiting(cfg, qc_file)
    con = db.connect(cfg.database)
    note = review.add_comment(con, "fluid", vid, "a note", "tester", severity="note")["id"]
    change = review.add_comment(con, "fluid", vid, "Psat 2% high", "tester")["id"]
    assert models.open_change_comments(con, "fluid", vid) == [change]
    rv = DataService("reviewer", cfg)
    r = wrap(rv, "approve")(kind="fluid", version_id=vid, qc_report_file_id=fid)
    assert not r["ok"] and f"#{change}" in r["message"] and f"#{note}" not in r["message"]
    assert approvals(cfg) == 0
    r = wrap(rv, "reject")(kind="fluid", version_id=vid, qc_report_file_id=fid, comment="Psat high")
    assert r["ok"] and r["header"]["status"] == "rejected"


def test_auto_approve_leaves_a_version_with_a_change_comment_waiting(cfg, qc_file):
    cfg = replace(cfg, auto_approve=True)
    fl = DataService("fluid", cfg)
    vid = build_fluid(fl)
    review.add_comment(db.connect(cfg.database), "fluid", vid, "Psat 2% high", "tester")
    r, _ = submit(fl, vid, qc_file)
    assert r["ok"] and not r.get("auto_approved") and r["header"]["status"] == "qc_ready"
    assert approvals(cfg) == 0


def _cli(cfg, monkeypatch, rcmd, vid, answer, comment=None):
    monkeypatch.setattr(cli.cfgmod, "load", lambda _path: cfg)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", answer)
    cli.cmd_review(argparse.Namespace(config=None, rcmd=rcmd, kind="fluid", version_id=vid, comment=comment))


def test_terminal_refuses_before_asking_while_a_change_comment_is_open(cfg, qc_file, monkeypatch):
    _, vid, _ = waiting(cfg, qc_file)
    c = review.add_comment(db.connect(cfg.database), "fluid", vid, "Psat 2% high", "tester")["id"]
    with pytest.raises(SystemExit, match=f"#{c}"):
        _cli(cfg, monkeypatch, "approve", vid, lambda *_: pytest.fail("must not ask"))
    assert approvals(cfg) == 0


@pytest.mark.parametrize("change", ["report", "comment"])
def test_terminal_decides_on_what_it_showed(cfg, qc_file, monkeypatch, capsys, change):
    fl, vid, _ = waiting(cfg, qc_file)

    def meanwhile(_prompt):          # someone else changes the version while the reviewer types the word
        if change == "report":
            new_report(cfg, fl, vid)
        else:
            review.add_comment(db.connect(cfg.database), "fluid", vid, "Psat 2% high", "tester")
        return "approve"
    with pytest.raises(SystemExit, match="Nothing was recorded"):
        _cli(cfg, monkeypatch, "approve", vid, meanwhile)
    assert approvals(cfg) == 0 and models.header(db.connect(cfg.database), "fluid", vid)["status"] == "qc_ready"


def test_terminal_decision_unchanged_when_nothing_changed(cfg, qc_file, monkeypatch, capsys):
    _, vid, _ = waiting(cfg, qc_file)
    _cli(cfg, monkeypatch, "approve", vid, lambda *_: "approve")
    assert "Approved fluid FieldA_Oil version 1" in capsys.readouterr().out


def test_workbench_decides_on_the_report_its_page_showed(cfg, qc_file):
    fl, vid, fid = waiting(cfg, qc_file)
    app = ReviewApp(cfg, vid, token="T", kind="fluid", can_decide=True)
    st, _, out = app.handle("GET", f"/api/meta?version_id={vid}", {"host": ""})
    assert json.loads(out)["decision"]["qc_report_file_id"] == fid
    new_report(cfg, fl, vid)

    def decide(**body):
        st, _, out = app.handle("POST", "/api/decide", {"host": "", "x-review-token": "T"},
                                json.dumps({"action": "approve", "confirm": "FieldA_Oil v1", **body}).encode())
        return st, json.loads(out)
    st, r = decide(qc_report_file_id=fid)
    assert st == 400 and "changed since you looked" in r["message"]
    assert approvals(cfg) == 0
    st, r = decide()                         # a caller that sends no report decides on the version's report now
    assert st == 200 and r["header"]["status"] == "approved"


@pytest.mark.skipif(not shutil.which("flow"), reason="the initialisation view needs the OPM Flow binary")
def test_initial_state_decided_on_the_view_shown(cfg, monkeypatch, capsys):
    from arsnt.deck import init_review as ir
    from arsnt.deck.init_view import folder_of
    from tests.test_init_view import hello_deck
    d = hello_deck(cfg)
    con = db.connect(cfg.database)
    shown = wrap(DataService("run", cfg), "init_view")(deck_id=d["deck_id"])["view_sha256"]
    assert shown == ir._view(cfg, con, d["deck_id"])[1]
    view = folder_of(cfg, con, d["deck_id"]) / "init_view.json"

    def meanwhile(_prompt):          # the view is made again while the reviewer types the word
        view.write_text(json.dumps({**json.loads(view.read_text()), "remade": True}))
        return "accept"
    monkeypatch.setattr(cli.cfgmod, "load", lambda _path: cfg)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", meanwhile)
    with pytest.raises(SystemExit, match="changed since you looked"):
        cli.cmd_review(argparse.Namespace(config=None, rcmd="accept-init", deck_id=d["deck_id"], comment=None,
                                          to="res"))
    assert ir.state(con, d["deck_id"]) == "waiting"
    rv = DataService("reviewer", cfg)
    r = wrap(rv, "reject_init_view")(deck_id=d["deck_id"], comment="OWC too deep", view_sha256=shown)
    assert not r["ok"] and "changed since you looked" in r["message"]
    assert ir.state(con, d["deck_id"]) == "waiting"
    now = ir._view(cfg, con, d["deck_id"])[1]
    r = wrap(rv, "accept_init_view")(deck_id=d["deck_id"], view_sha256=now)
    assert r["ok"] and ir.state(con, d["deck_id"]) == "accepted"
