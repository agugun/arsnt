"""#814: several versions approved together, all or none, by the rules and with the records of approving each alone."""
import builtins
import sys
from types import SimpleNamespace

import pytest

from arsnt import cli
from arsnt.core import models, review
from arsnt.core.db import connect
from arsnt.core.errors import ToolError
from arsnt.core.files import register_file
from tests.test_validators_geo_well import make_geo, make_res, make_well


@pytest.fixture
def waiting(cfg):
    """A geo, a res and a well version, each waiting for review with a QC report of its own."""
    con = connect(cfg.database)
    geo = make_geo(con)
    ids = {"well": make_well(con, geo), "res": make_res(con, geo), "geo": geo}
    out = []
    for kind, vid in ids.items():
        p = cfg.file_store / "qc" / f"{kind}.html"
        p.write_text(f"<html>{kind}</html>")
        h = models.submit_for_review(con, kind, vid, register_file(con, p, "qc_report"))
        out.append({"kind": kind, "version_id": vid, "qc_report_file_id": h["qc_report_file_id"],
                    "qc_ready_at": h["qc_ready_at"]})
    con.commit()
    return SimpleNamespace(con=con, versions=out)


def records(con):
    return [tuple(r) for r in con.execute("SELECT model_kind, version_id, decision, reviewer, comment, "
                                          "qc_report_file_id FROM approvals ORDER BY model_kind")]


def statuses(w):
    return {v["kind"]: models.header(w.con, v["kind"], v["version_id"])["status"] for v in w.versions}


def test_the_records_are_those_of_approving_each_alone(waiting):
    w = waiting
    w.con.execute("SAVEPOINT s")
    for v in w.versions:
        models.decide(w.con, v["kind"], v["version_id"], "approved", "ann", v["qc_report_file_id"], "fine",
                      v["qc_ready_at"])
    alone = records(w.con)
    w.con.execute("ROLLBACK TO s")
    w.con.execute("RELEASE s")
    assert records(w.con) == []
    done = models.approve_together(w.con, w.versions, "ann", "fine")
    assert [h["kind"] for h in done] == ["geo", "res", "well"]
    assert records(w.con) == alone and len(alone) == 3 and set(statuses(w).values()) == {"approved"}


@pytest.mark.parametrize("what", ["report", "resubmitted", "comment", "bytes", "decided"])
def test_one_refused_leaves_them_all(waiting, what):
    """The well comes last, so the two before it had been written when it is refused."""
    w = waiting
    well = next(v for v in w.versions if v["kind"] == "well")
    if what == "report":
        well["qc_report_file_id"] += 100
    elif what == "resubmitted":
        well["qc_ready_at"] = "2020-01-01 00:00:00.000000"
    elif what == "comment":
        review.add_comment(w.con, "well", well["version_id"], "why?", "ann", None, "change")
    elif what == "bytes":
        path = w.con.execute("SELECT path FROM files WHERE id = ?", (well["qc_report_file_id"],)).fetchone()[0]
        open(path, "a").write("changed")
    else:
        models.decide(w.con, "well", well["version_id"], "rejected", "ann", well["qc_report_file_id"], "no")
    before, was = records(w.con), statuses(w)
    with pytest.raises(ToolError, match="well WELLS v1"):
        models.approve_together(w.con, w.versions, "ann")
    assert records(w.con) == before and statuses(w) == was and was["geo"] == "qc_ready"


def test_what_is_named_is_checked(waiting):
    w = waiting
    for versions, why in ((w.versions[:1], "two or more"), (w.versions[:1] * 2, "named twice: well"),
                          ([{"kind": "deck", "version_id": 1}, w.versions[0]], "deck")):
        with pytest.raises(ToolError, match=why):
            models.approve_together(w.con, versions, "ann")
    assert records(w.con) == []


@pytest.fixture
def run(cfg, monkeypatch):
    def go(*argv, typed="approve", tty=True):
        monkeypatch.setattr(cli.cfgmod, "load", lambda *_: cfg)
        monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: tty))
        monkeypatch.setattr(builtins, "input", lambda _: typed)
        cli.main(["review", "approve-together", *map(str, argv)])
    return go


def shown(v):
    return "--model", v["kind"], v["version_id"], v["qc_report_file_id"], v["qc_ready_at"]


def test_from_the_terminal(waiting, run, capsys):
    a, b, c = waiting.versions
    run(*shown(a), "--model", b["kind"], b["version_id"], *shown(c), "--comment", "seen together")
    out = capsys.readouterr().out
    assert "Approved together: geo BOX version 1, res BOX_RES version 1, well WELLS version 1." in out
    assert {r[4] for r in records(waiting.con)} == {"seen together"}


@pytest.mark.parametrize("case, why", [("agent", "Agents can't approve"), ("stale", "changed since you looked"),
                                       ("half", "give a kind"), ("kind", "give a kind"), ("one", "two or more")])
def test_refused_at_the_terminal(waiting, run, case, why):
    a, b, _ = waiting.versions
    argv = {"agent": [*shown(a), *shown(b)], "stale": [*shown(a), *shown(dict(b, qc_report_file_id=999))],
            "half": [*shown(a), "--model", b["kind"], b["version_id"], 1],
            "kind": [*shown(a), "--model", "deck", 1], "one": [*shown(a)]}[case]
    with pytest.raises(SystemExit, match=why):
        run(*argv, tty=case != "agent")
    assert records(waiting.con) == []


def test_not_confirmed_records_nothing(waiting, run, capsys):
    a, b, _ = waiting.versions
    run(*shown(a), *shown(b), typed="yes")
    assert "Cancelled." in capsys.readouterr().out and records(waiting.con) == []


def test_agents_have_no_such_tool():
    from arsnt.servers import data_server
    names = {n for tools in data_server.TOOLS.values() for n in tools}
    assert "approve" in names and "approve_together" not in names


def test_each_approval_is_adopted_by_the_study(cfg, waiting):
    from arsnt.core import studies
    from arsnt.servers.data_server import DataService
    calls = []
    real = studies.adopt_on_approval
    try:
        studies.adopt_on_approval = lambda con, kind, vid, actor=None: calls.append(kind) or real(con, kind, vid, actor)
        assert DataService("reviewer", cfg).approve_together(waiting.versions)["ok"]
    finally:
        studies.adopt_on_approval = real
    assert calls == ["geo", "res", "well"]
