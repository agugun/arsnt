"""One set of rules for a person's decision, whichever way it comes (#336): the terminal, the review workbench and
the reviewer server all go through models.decide, which checks and records in one transaction. A decision is on the
QC report the reviewer was shown; approval waits for every change comment to be answered."""
import argparse
import json
import shutil
from pathlib import Path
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


def test_a_decision_names_its_report(cfg, qc_file):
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


def test_resubmitted_with_the_same_report_is_another_submission(cfg, qc_file):
    fl, vid, fid = waiting(cfg, qc_file)
    con = db.connect(cfg.database)
    shown = models.header(con, "fluid", vid)["qc_ready_at"]
    assert "." in shown                          # stamped to the millisecond: no wait needed (#339)
    assert wrap(fl, "return_to_draft")(kind="fluid", version_id=vid)["ok"]
    assert wrap(fl, "submit_for_review")(kind="fluid", version_id=vid, qc_report_file_id=fid)["ok"]   # same report
    rv = DataService("reviewer", cfg)
    r = wrap(rv, "approve")(kind="fluid", version_id=vid, qc_report_file_id=fid, qc_ready_at=shown)
    assert not r["ok"] and "resubmitted since you looked" in r["message"] and approvals(cfg) == 0
    now = models.header(con, "fluid", vid)["qc_ready_at"]
    assert wrap(rv, "approve")(kind="fluid", version_id=vid, qc_report_file_id=fid, qc_ready_at=now)["ok"]


def test_rejection_and_its_comment_are_one_write(cfg, qc_file, monkeypatch):
    _, vid, fid = waiting(cfg, qc_file)

    def broken(*_a, **_k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(review, "add_comment", broken)
    with pytest.raises(RuntimeError):
        DataService("reviewer", cfg).reject(kind="fluid", version_id=vid, qc_report_file_id=fid, comment="Psat high")
    assert approvals(cfg) == 0 and models.header(db.connect(cfg.database), "fluid", vid)["status"] == "qc_ready"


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


def _cli(cfg, monkeypatch, rcmd, vid, answer, comment=None, **shown):
    monkeypatch.setattr(cli.cfgmod, "load", lambda _path: cfg)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", answer)
    cli.cmd_review(argparse.Namespace(config=None, rcmd=rcmd, kind="fluid", version_id=vid, comment=comment, **shown))


def test_terminal_refuses_what_it_was_not_shown(cfg, qc_file, monkeypatch, capsys):
    """A program that ran the command for the engineer (ARSNT Studio) says what it showed (#339)."""
    fl, vid, fid = waiting(cfg, qc_file)
    shown = models.header(db.connect(cfg.database), "fluid", vid)["qc_ready_at"]
    never = lambda *_: pytest.fail("must not ask")                                      # noqa: E731
    with pytest.raises(SystemExit, match="QC report changed since you were shown it"):
        _cli(cfg, monkeypatch, "approve", vid, never, qc_report=fid + 1, submitted=shown)
    assert wrap(fl, "return_to_draft")(kind="fluid", version_id=vid)["ok"]
    assert wrap(fl, "submit_for_review")(kind="fluid", version_id=vid, qc_report_file_id=fid)["ok"]   # same report
    with pytest.raises(SystemExit, match="resubmitted since you were shown it"):
        _cli(cfg, monkeypatch, "reject", vid, never, comment="Psat high", qc_report=fid, submitted=shown)
    assert approvals(cfg) == 0
    now = models.header(db.connect(cfg.database), "fluid", vid)["qc_ready_at"]
    _cli(cfg, monkeypatch, "approve", vid, lambda *_: "approve", qc_report=fid, submitted=now)
    assert "Approved fluid FieldA_Oil version 1" in capsys.readouterr().out


def test_the_cli_takes_the_options_and_the_contract_declares_them(monkeypatch):
    from arsnt.contract import COMMANDS, READS
    seen = []
    monkeypatch.setattr(cli, "cmd_review", seen.append)
    cli.main(["review", "approve", "fluid", "3", "--qc-report", "23", "--submitted", "2026-12-15 10:00:00.123"])
    cli.main(["review", "reject-init", "4", "--comment", "x", "--view-sha256", "ab"])
    cli.main(["review", "accept-init", "4", "--view-sha256", "cd"])
    assert (seen[0].qc_report, seen[0].submitted) == (23, "2026-12-15 10:00:00.123")
    assert [a.view_sha256 for a in seen[1:]] == ["ab", "cd"]
    for cmd, options in (("review approve", ("--qc-report", "--submitted")), ("review reject", ("--qc-report", "--submitted")),
                         ("review accept-init", ("--view-sha256",)), ("review reject-init", ("--view-sha256",))):
        assert all(o in COMMANDS[cmd]["args"] for o in options), cmd
    assert all("qc_ready_at" in READS[f"{k}_model_versions"] for k in ("fluid", "geo", "res", "well"))
    for argv in (["review", "approve", "fluid", "3", "--submitted="], ["review", "accept-init", "4", "--view-sha256", " "]):
        with pytest.raises(SystemExit) as e:                # given but empty would skip the check: refused
            cli.main(argv)
        assert e.value.code == 2
    assert len(seen) == 3


def test_submissions_in_the_same_instant_are_still_two(cfg, qc_file, monkeypatch):
    from datetime import datetime
    fl, vid, fid = waiting(cfg, qc_file)
    con = db.connect(cfg.database)
    first = models.header(con, "fluid", vid)["qc_ready_at"]
    frozen = datetime.fromisoformat(first)
    for clock in (frozen, datetime(2020, 1, 1)):            # the clock hasn't moved, or went back
        monkeypatch.setattr(models, "_now", lambda c=clock: c)
        before = models.header(con, "fluid", vid)["qc_ready_at"]
        assert wrap(fl, "return_to_draft")(kind="fluid", version_id=vid)["ok"]
        assert wrap(fl, "submit_for_review")(kind="fluid", version_id=vid, qc_report_file_id=fid)["ok"]
        assert models.header(con, "fluid", vid)["qc_ready_at"] > before
    r = wrap(DataService("reviewer", cfg), "reject")(kind="fluid", version_id=vid, qc_report_file_id=fid,
                                                     comment="Psat high", qc_ready_at=first)
    assert not r["ok"] and "resubmitted since you looked" in r["message"] and approvals(cfg) == 0


def test_terminal_with_the_options_refuses_a_change_while_the_word_is_typed(cfg, qc_file, monkeypatch, capsys):
    fl, vid, fid = waiting(cfg, qc_file)
    shown = models.header(db.connect(cfg.database), "fluid", vid)["qc_ready_at"]

    def meanwhile(_prompt):
        assert wrap(fl, "return_to_draft")(kind="fluid", version_id=vid)["ok"]
        assert wrap(fl, "submit_for_review")(kind="fluid", version_id=vid, qc_report_file_id=fid)["ok"]
        return "reject"
    with pytest.raises(SystemExit, match="Nothing was recorded"):
        _cli(cfg, monkeypatch, "reject", vid, meanwhile, comment="Psat high", qc_report=fid, submitted=shown)
    assert approvals(cfg) == 0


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
    m = json.loads(out)
    assert m["decision"]["qc_report_file_id"] == fid
    shown = f"--qc-report {fid} --submitted '{m['decision']['qc_ready_at']}'"     # the terminal handoff (#339)
    assert m["review_commands"] == [f"arsnt review approve fluid {vid} {shown}",
                                    f'arsnt review reject fluid {vid} {shown} --comment "..."']
    new_report(cfg, fl, vid)

    def decide(**body):
        st, _, out = app.handle("POST", "/api/decide", {"host": "", "x-review-token": "T"},
                                json.dumps({"action": "approve", "confirm": "FieldA_Oil v1", **body}).encode())
        return st, json.loads(out)
    st, r = decide(qc_report_file_id=fid)
    assert st == 400 and "changed since you looked" in r["message"]
    st, _, out = app.handle("GET", f"/qc?version_id={vid}&file_id={fid}", {"host": ""})   # the page's report frame
    assert st == 400 and b"reload the page" in out
    st, _, out = app.handle("GET", f"/api/meta?version_id={vid}", {"host": ""})            # reloaded: the new one
    m = json.loads(out)
    st, _, rep = app.handle("GET", f"/qc?version_id={vid}&file_id={m['decision']['qc_report_file_id']}", {"host": ""})
    assert st == 200 and rep == b"<html>qc, run again</html>" and m["decision"]["qc_report_file_id"] != fid
    page = (Path(__file__).parents[1] / "arsnt/geo/review_static/index.html").read_text()
    assert "qc_report_file_id: S.reportId, qc_ready_at: S.readyAt" in page and "file_id=${S.reportId" in page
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
    from arsnt.core.files import sha256_of
    shown = wrap(DataService("run", cfg), "init_view")(deck_id=d["deck_id"])["view_sha256"]
    view = folder_of(cfg, con, d["deck_id"]) / "init_view.json"
    assert shown == ir._view(cfg, con, d["deck_id"])[1] == sha256_of(view)
    built = json.loads(view.read_text())
    a = ir.auto_accept(replace(cfg, auto_approve=True), con, d["deck_id"], {**built, "view_sha256": "0" * 64})
    assert a == {"auto": False, "reason": "the initialisation view changed after its checks were read"}
    with db.atomic(con):                         # a caller that holds a transaction (#336)
        with pytest.raises(Exception, match="changed since you looked"):
            ir.accept(cfg, con, d["deck_id"], "tester", view_sha256="0" * 64)

    def meanwhile(_prompt):          # the view is made again while the reviewer types the word
        view.write_text(json.dumps({**json.loads(view.read_text()), "remade": True}))
        return "accept"
    monkeypatch.setattr(cli.cfgmod, "load", lambda _path: cfg)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", meanwhile)
    with pytest.raises(SystemExit, match="changed since you looked"):
        cli.cmd_review(argparse.Namespace(config=None, rcmd="accept-init", deck_id=d["deck_id"], comment=None,
                                          to="res"))
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("must not ask"))
    with pytest.raises(SystemExit, match="changed since you were shown it"):       # what a program showed (#339)
        cli.cmd_review(argparse.Namespace(config=None, rcmd="reject-init", deck_id=d["deck_id"], comment="OWC",
                                          to="res", view_sha256=shown))
    assert ir.state(con, d["deck_id"]) == "waiting"
    rv = DataService("reviewer", cfg)
    r = wrap(rv, "reject_init_view")(deck_id=d["deck_id"], comment="OWC too deep", view_sha256=shown)
    assert not r["ok"] and "changed since you looked" in r["message"]
    assert ir.state(con, d["deck_id"]) == "waiting"
    now = ir._view(cfg, con, d["deck_id"])[1]
    r = wrap(rv, "accept_init_view")(deck_id=d["deck_id"], view_sha256=now)
    assert r["ok"] and ir.state(con, d["deck_id"]) == "accepted"
