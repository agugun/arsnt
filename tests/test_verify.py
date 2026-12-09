"""arsnt verify (#145): the cases' framework, the report, and its initial-state gate (accepted on a reference match
only in a workspace arsnt verify made for itself)."""
import json
import shutil
from dataclasses import replace

import pytest

from arsnt import verify
from arsnt.core import db
from arsnt.core.errors import ToolError
from arsnt.deck import init_review as ir
from arsnt.verify import core


@pytest.fixture
def run_case(monkeypatch):
    monkeypatch.setattr(core, "RUN", core.Run(case="T", quiet=True))
    return core.RUN


def test_measure_against_the_reference(run_case, monkeypatch):
    monkeypatch.setattr(core, "references", lambda: {"T": {
        "a": {"value": 100.0, "rel": 0.02, "why": "two simulators"}, "b": {"value": 5.0, "abs": 0.5, "unit": "bar"},
        "c": {"min": 1.0}}})
    assert core.measure("a", 101.9, "a value")
    assert not core.measure("a", 102.1, "a value")
    assert core.measure("b", 5.4, "b value") and not core.measure("b", 4.4, "b value")
    assert core.measure("c", 3.0, "c value") and not core.measure("c", 0.5, "c value")
    assert not core.measure("x", 1.0, "unknown")                     # every reference is written down first
    assert core.measure("x", 1.0, "reported", report_only=True)       # a comparison is reported, never a FAIL
    r = [x.as_dict() for x in run_case.results]
    assert r[0]["tolerance"] == "±2 %" and r[0]["why"] == "two simulators" and r[0]["reference"] == 100.0
    assert r[2]["tolerance"] == "±0.5 bar"
    assert "no reference for 'x'" in r[6]["detail"]
    assert [x.check for x in run_case.failed()] == ["a value", "b value", "c value", "unknown"]


def test_every_reference_has_a_tolerance_and_why():
    refs = core.references()
    for case, keys in refs.items():
        assert case in verify.BY_ID, case
        for k, ref in keys.items():
            assert ("value" in ref and ({"rel", "abs"} & set(ref))) or {"min", "max"} & set(ref), (case, k)
            assert ref.get("why"), (case, k)


def test_cases_and_names():
    assert [c.id for c in verify.resolve(["all"])] == [c.id for c in verify.CASES if c.in_all]
    assert [c.id for c in verify.resolve(["tc2", "TC-08", "norne", "spe3-ecl"])] == ["TC-02", "TC-08", "NORNE-ECL",
                                                                                     "SPE3-ECL"]
    for gone in ("TC-01", "3"):                                     # #267: no open PVT or SCAL report
        with pytest.raises(SystemExit, match="removed in 1.0"):
            verify.resolve([gone])
    assert "SPE10" not in [c.id for c in verify.resolve(["all"])]   # 1.1 million cells: run only when named
    assert not {"TC-04", "TC-05", "TC-07", "TC-08"} & {c.id for c in verify.resolve(["all"])}   # Volve: by hand
    assert [c.id for c in verify.resolve(["volve"])] == ["TC-04", "TC-05", "TC-07", "TC-08", "TC-09"]
    with pytest.raises(SystemExit, match="no case"):
        verify.resolve(["TC-99"])
    for c in verify.CASES:
        assert c.mod.TITLE and c.mod.SAMPLES and callable(c.mod.run), c.id


def test_report_names_the_environment(tmp_path, monkeypatch):
    """A case that isn't runnable is NOT RUN, with what to fetch; the report names ARSNT, Flow, NeqSim, Python, the
    OS and each sample file's sha256."""
    monkeypatch.setenv("ARSNT_SAMPLES", str(tmp_path / "no-samples"))
    rep = verify.run(["TC-05"], tmp_path / "out", quiet=True)
    assert rep["status"] == "INCOMPLETE" and rep["cases"][0]["status"] == "NOT RUN"
    assert "arsnt samples fetch volve-raw --databricks <profile>" in rep["cases"][0]["why"]        # #271
    env = rep["environment"]
    assert {"arsnt", "flow", "neqsim", "python", "os", "samples"} <= set(env)
    files = env["samples"]["volve-raw"]["files"]
    assert files and all(len(v) == 64 or v.startswith("cells:") for v in files.values())
    assert json.loads((tmp_path / "out" / "report.json").read_text())["status"] == "INCOMPLETE"
    md = (tmp_path / "out" / "report.md").read_text()
    assert "# ARSNT verify: INCOMPLETE" in md and "NeqSim" in md and "volve-raw" in md


def test_a_crashing_case_is_a_fail_and_the_next_runs(tmp_path, monkeypatch):
    from arsnt.verify import tc05_wells
    monkeypatch.setattr(verify, "missing_samples", lambda c: [])
    monkeypatch.setattr(tc05_wells, "run", lambda ws: 1 / 0)
    rep = verify.run(["TC-05"], tmp_path / "out", quiet=True)
    assert rep["status"] == "FAIL" and "ZeroDivisionError" in rep["cases"][0]["checks"][0]["detail"]
    assert (tmp_path / "out" / "tc-05-traceback.txt").is_file()


@pytest.mark.skipif(not shutil.which("flow"), reason="the initialisation view needs the OPM Flow binary")
def test_reference_accept_only_in_verify_workspace(cfg):
    from tests.test_init_view import hello_deck
    d = hello_deck(cfg)
    con = db.connect(cfg.database)
    view, _ = ir._view(cfg, con, d["deck_id"])
    ip = view["in_place"]
    near = {"init_foip": {"value": ip["FOIP"], "rel": 0.01, "why": "t"},
            "init_fpr": {"value": ip["FPR"], "abs": 0.5, "why": "t"}}
    with pytest.raises(ToolError, match="only in a workspace arsnt verify made"):
        ir.reference_accept(cfg, con, d["deck_id"], near)          # anywhere else: a person accepts
    mine = replace(cfg, verify_workspace=True)
    off = {**near, "init_foip": {"value": ip["FOIP"] * 1.1, "rel": 0.01, "why": "t"}}
    r = ir.reference_accept(mine, con, d["deck_id"], off)
    assert not r["accepted"] and "FOIP" in r["say"] and ir.state(con, d["deck_id"]) == "waiting"
    assert not ir.reference_accept(mine, con, d["deck_id"], {})["accepted"]        # no reference: not accepted
    r = ir.reference_accept(mine, con, d["deck_id"], near)
    assert r["accepted"] and ir.latest(con, d["deck_id"])["reviewer"] == ir.VERIFY_REVIEWER


def test_only_verify_marks_its_workspaces(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "VERIFYING", False)
    monkeypatch.delenv("ARSNT_CONFIG", raising=False)
    cfg, _ = core.workspace(tmp_path / "plain")
    assert not cfg.verify_workspace
    cfg, _ = core.workspace(tmp_path / "mine", verify=True)
    assert cfg.verify_workspace
