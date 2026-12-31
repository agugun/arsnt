"""#818: a failed mandatory QC check blocks every approval; the fluid policy gives its warnings' classes, only."""
import ast
from dataclasses import replace
from pathlib import Path

import pytest

from arsnt.core import models, warning_review as W
from arsnt.core.db import connect
from arsnt.core.errors import ToolError
from arsnt.servers.data_server import DataService
from tests.test_validators_geo_well import make_geo
from tests.test_warning_justification import approvals, approve, idle_well, needed, run, submit  # noqa: F401

NTG = ("properties", "NTG within 0-1", "fail", "1.2")                       # mandatory
WHY = "failed a mandatory QC check: NTG within 0-1: 1.2"


@pytest.fixture
def bad(cfg):
    con = connect(cfg.database)
    return submit(cfg, con, "geo", make_geo(con), [NTG])


def test_it_blocks_the_approval_and_not_the_rejection(bad):
    f, = W.findings(bad.con, "geo", models.header(bad.con, "geo", bad.vid))
    assert (f["class"], f["blocks_approval"], f["needs_justification"]) == ("mandatory", True, False)
    for given in (None, {f["finding"]: "I accept it"}):                     # no override
        with pytest.raises(ToolError, match=WHY):
            approve(bad, given)
    guard = models.review_readiness(bad.con, "geo", bad.vid)["legacy_review"]
    assert not guard["guard_passed"] and guard["reason"] == "mandatory_check_failed"
    assert approvals(bad) == 0
    models.decide(bad.con, "geo", bad.vid, "rejected", "ann", bad.rid, "NTG above 1")


def test_automatic_approval_leaves_it_waiting(cfg, bad):
    with pytest.raises(ToolError, match=WHY):
        approve(bad, automatic=True)
    models.return_to_draft(bad.con, "geo", bad.vid)
    bad.con.commit()
    svc = DataService("geo", replace(cfg, auto_approve=True))
    r = svc.submit_for_review(kind="geo", version_id=bad.vid, qc_report_file_id=bad.rid)
    assert r["ok"] and not r.get("auto_approved") and r["header"]["status"] == "qc_ready"


def test_together_none_is_approved(bad, idle_well):  # noqa: F811
    items = [{"kind": s.kind, "version_id": s.vid, "qc_report_file_id": s.rid, "qc_ready_at": s.at,
              "justifications": j} for s, j in ((idle_well, needed(idle_well)), (bad, None))]
    with pytest.raises(ToolError, match=WHY):
        models.approve_together(bad.con, items, "ann")
    assert approvals(bad) == 0


def test_the_terminal_says_so_before_asking(bad, run):  # noqa: F811
    with pytest.raises(SystemExit, match=WHY + r".*Nothing was recorded"):
        run("approve", "geo", bad.vid, typed=())
    assert approvals(bad) == 0


def test_the_workbench_says_so(cfg, bad):
    from arsnt.geo.review_app import ReviewApp
    app = ReviewApp(cfg, bad.vid, token="T", kind="geo", can_decide=True)
    st = app.decision_state(bad.vid)
    assert [f["blocks_approval"] for f in st["findings"]] == [True]
    with pytest.raises(ToolError, match=WHY):
        app.decide_version({"version_id": bad.vid, "action": "approve", "confirm": st["confirm_text"]})


def test_a_check_that_did_not_run_does_not_block(cfg):
    con = connect(cfg.database)
    s = submit(cfg, con, "geo", make_geo(con), [("properties", "check could run", "warn", "KeyError"),
                                                (*NTG[:2], "n/a", "no NTG")])
    assert approve(s)["status"] == "approved"


def test_only_the_classes_of_the_fluid_policy_are_used():
    tree = ast.parse(Path(W.__file__).read_text())
    used = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("fluid")
            for a in n.names}
    assert used == {"APPROVED_POLICY_ID", "APPROVED_POLICY_VERSION", "get_approved_policy"}
