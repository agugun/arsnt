"""#815: a material warning needs the engineer's justification, tied to the exact finding, before approval."""
import builtins
import json
import sys
from types import SimpleNamespace

import pytest

from arsnt import cli
from arsnt.core import auto_qc, models, warning_review as W
from arsnt.core.db import connect, transaction
from arsnt.core.errors import ToolError
from arsnt.core.files import register_file
from arsnt.servers.data_server import DataService
from tests.test_validators_geo_well import make_geo, make_well

NOTEBOOK = [("surfaces", "Surfaces honour the well tops", "fail", "worst 12 m"),                      # material
            ("surfaces", "Zone A is not pinched to the minimum thickness", "warn", "3 cells"),        # material
            ("properties", "Model mean porosity close to the log mean", "warn", "0.03"),              # advisory
            ("properties", "check could run", "warn", "KeyError"),                                    # not classed
            ("files", "Grid and arrays are the registered files", "pass", "ok")]


def submit(cfg, con, kind, vid, findings=()):
    """The version waiting for review, with a QC report and, given findings, its notebook's qc_summary.json."""
    folder = cfg.file_store / "qc" / f"{kind}_{vid}"
    folder.mkdir(exist_ok=True)
    (folder / "report.html").write_text(f"<html>{kind} {vid}</html>")
    rid = register_file(con, folder / "report.html", "qc_report")
    h = models.submit_for_review(con, kind, vid, rid)
    if findings:
        p = folder / "qc_summary.json"
        p.write_text(json.dumps({"version_id": vid, "findings": [
            dict(zip(("area", "check", "status", "detail"), f)) for f in findings]}))
        with transaction(con):
            auto_qc.record(con, kind, vid, rid, h["qc_ready_at"], "captured", {
                "report_file_id": rid, "summary": "present", "summary_sha256": auto_qc.sha256_of(p)})
    con.commit()
    return SimpleNamespace(con=con, kind=kind, vid=vid, rid=rid, at=h["qc_ready_at"], folder=folder)


@pytest.fixture
def geo(cfg):
    con = connect(cfg.database)
    return submit(cfg, con, "geo", make_geo(con), NOTEBOOK)


@pytest.fixture
def idle_well(cfg):
    """A well version whose validator warns: a well with no control events (material)."""
    con = connect(cfg.database)
    vid = make_well(con, make_geo(con))
    con.execute("DELETE FROM well_events WHERE version_id = ? AND well_name = 'INJ1'", (vid,))
    return submit(cfg, con, "well", vid)


def found(s):
    return W.findings(s.con, s.kind, models.header(s.con, s.kind, s.vid))


def needed(s, text="seen, and fine here"):
    return {f["finding"]: text for f in found(s) if f["needs_justification"]}


def approve(s, justifications=None, **kw):
    return models.decide(s.con, s.kind, s.vid, "approved", "ann", s.rid, None, s.at, justifications, **kw)


def approvals(s):
    return s.con.execute("SELECT COUNT(*) FROM approvals").fetchone()[0]


def test_each_finding_has_the_class_decided_on(geo, idle_well):
    assert [(f["rule"], f["class"], f["needs_justification"]) for f in found(geo)] == [
        ("geo.built.tops_misfit", "material", True), ("geo.built.zone_pinched", "material", True),
        ("geo.built.mean_phi", "advisory", False), (None, None, False)]
    f, = found(idle_well)
    assert (f["source"], f["rule"], f["class"]) == ("validator", "well.legacy.event_required", "material")


@pytest.mark.parametrize("status, severity", [("fail", "mandatory"), ("warn", "material")])
def test_a_split_check_is_classed_by_its_outcome(status, severity):
    assert W._class("well.notebook.perforated_length", status) == severity


@pytest.mark.parametrize("kind, issue, rule", [
    ("geo", ("range", "PERMX has zero values", None), "geo.legacy.permeability_zero"),
    ("res", ("regions", "SGOF tables [2] are not used by SATNUM (1..1); fine if", None),
     "rock.region.satnum.tables_used.sgof"),
    ("res", ("regions", "contacts for EQLNUM region(s) 2 that no cell uses: kept", None), None),
    ("res", ("endpoint_consistency", "krow and krog differ at the highest So", "x"), "rock.table.sof3.kro_last_equal"),
    ("res", ("datum_depth", "datum 1 is outside the grid", None), None),
    ("fluid", ("pvtw_bw", "Bw=1.3 is unusual (expected 0.9-1.2)", "PVTW region 1"), "fluid.plausibility.pvtw.bw"),
    ("fluid", ("visc_increasing", "viscosity usually rises with pressure", "PVDG region 1"),
     "fluid.curve.pvdg.viscosity_increasing"),
    ("fluid", ("density_range", "water density 5 outside 9-10", "DENSITY region 1"),
     "fluid.plausibility.density.water"),
    ("fluid", ("rsvd_range", "Rs above the PVTO's highest", None), "fluid.depth.rsvd_range")])
def test_validator_warnings_map_to_the_rules(kind, issue, rule):
    key, message, where = issue
    assert W._validator_rule(kind, {"rule": key, "message": message, "where": where}) == rule
    assert W._class(rule, "warn") == ("material" if rule else None)


def test_every_mapped_rule_exists():
    for kind, rows in W._VALIDATOR.items():
        for _, _, rule in rows:
            assert W._class(rule, "warn") == "material", rule


@pytest.mark.parametrize("area, check, rule", [
    ("scal", "SATNUM 2: mobile oil window", "rock.notebook.scal.mobile_oil_window"),
    ("rock", "region 1: compressibility in the usual range", "rock.notebook.rock.cr_range"),
    ("scal", "SWOF present", "rock.notebook.scal.swof_present"), ("contacts", "EQLNUM 1: cells", None)])
def test_rock_notebook_checks_map_without_their_region(area, check, rule):
    assert W._notebook_rule("res", area, check) == rule


def test_nothing_is_recorded_without_them_all(geo):
    some = dict(list(needed(geo).items())[:1])
    for given, why in ((None, "2 material warning"), (some, "1 material warning"), (needed(geo, "  "), "2 material"),
                       ({**needed(geo), "f" * 64: "x"}, "not a material warning")):
        with pytest.raises(ToolError, match=why):
            approve(geo, given)
        assert approvals(geo) == 0 and models.header(geo.con, "geo", geo.vid)["status"] == "qc_ready"


def test_they_are_recorded_with_the_approval(geo):
    approve(geo, needed(geo, "the 12 m is well B's bad pick"))
    r = models.review_readiness(geo.con, "geo", geo.vid)["recorded_decision"]
    assert [(j["rule"], j["justification"]) for j in r["justifications"]] == [
        ("geo.built.tops_misfit", "the 12 m is well B's bad pick"),
        ("geo.built.zone_pinched", "the 12 m is well B's bad pick")]


def test_a_failed_approval_leaves_no_justification(geo, monkeypatch):
    monkeypatch.setattr(W, "record", lambda *a: (_ for _ in ()).throw(RuntimeError("disk")))
    with pytest.raises(RuntimeError):
        approve(geo, needed(geo))
    assert approvals(geo) == 0


def test_a_resubmission_needs_new_ones(geo):
    old = needed(geo)
    models.return_to_draft(geo.con, "geo", geo.vid)
    h = models.submit_for_review(geo.con, "geo", geo.vid, geo.rid)
    geo.at = h["qc_ready_at"]
    assert not set(old) & set(needed(geo))
    with pytest.raises(ToolError, match="not a material warning"):
        approve(geo, old)


@pytest.mark.parametrize("what, why", [("change", "have changed"), ("remove", "are gone")])
def test_findings_that_aren_t_those_submitted_are_refused(geo, what, why):
    given, p = needed(geo), geo.folder / "qc_summary.json"
    p.write_text('{"findings": []}') if what == "change" else p.unlink()
    with pytest.raises(ToolError, match=why):
        approve(geo, given)
    r = models.review_readiness(geo.con, "geo", geo.vid)
    assert r["qc_findings"] is None and r["legacy_review"]["reason"] == "qc_summary_changed"
    models.decide(geo.con, "geo", geo.vid, "rejected", "ann", geo.rid, "stale")          # rejecting stays possible


def test_auto_approve_is_as_before(idle_well):
    assert approve(idle_well, automatic=True)["status"] == "approved"
    assert models.review_readiness(idle_well.con, "well", idle_well.vid)["recorded_decision"]["justifications"] == []


def test_together_one_missing_leaves_them_all(geo, idle_well):
    def items(well):
        return [{"kind": s.kind, "version_id": s.vid, "qc_report_file_id": s.rid, "qc_ready_at": s.at,
                 "justifications": j} for s, j in ((geo, needed(geo)), (idle_well, well))]
    with pytest.raises(ToolError, match="well WELLS v1 has 1 material"):
        models.approve_together(geo.con, items({}), "ann")
    assert approvals(geo) == 0
    models.approve_together(geo.con, items(needed(idle_well)), "ann")
    assert approvals(geo) == 2


@pytest.fixture
def run(cfg, monkeypatch):
    def go(*argv, typed=("approve",)):
        said = iter(typed)

        def ask(prompt):
            try:
                return next(said)
            except StopIteration:
                raise EOFError from None
        monkeypatch.setattr(cli.cfgmod, "load", lambda *_: cfg)
        monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
        monkeypatch.setattr(builtins, "input", ask)
        cli.main(["review", *map(str, argv)])
    return go


def test_a_person_is_asked_for_each(geo, run, capsys):
    run("approve", "geo", geo.vid, typed=("approve", "bad pick in B", "thin by design"))
    out = capsys.readouterr().out
    assert "material warning: Surfaces honour" in out
    r = models.review_readiness(geo.con, "geo", geo.vid)["recorded_decision"]
    assert [j["justification"] for j in r["justifications"]] == ["bad pick in B", "thin by design"]


@pytest.mark.parametrize("typed", [("approve",), ("approve", "bad pick", " ")])
def test_no_answer_records_nothing(geo, run, typed):
    with pytest.raises(SystemExit, match="needs a justification"):
        run("approve", "geo", geo.vid, typed=typed)
    assert approvals(geo) == 0


def test_a_justification_may_start_with_a_dash(idle_well, run):
    finding, = needed(idle_well)
    run("approve", "well", idle_well.vid, "--justify", finding, " -2 m is fine")
    r = models.review_readiness(idle_well.con, "well", idle_well.vid)["recorded_decision"]
    assert r["justifications"][0]["justification"] == "-2 m is fine"


def test_a_program_gives_them_and_is_never_asked(geo, run):
    shown = ("approve", "geo", geo.vid, "--qc-report", geo.rid, "--submitted", geo.at)
    with pytest.raises(SystemExit, match="Give --justify FINDING TEXT"):
        run(*shown, typed=("approve", "approve", "approve"))        # never takes the confirmation for an answer
    assert approvals(geo) == 0
    run(*shown, *[a for k, v in needed(geo).items() for a in ("--justify", k, v)])
    assert approvals(geo) == 1


def test_together_from_the_terminal(geo, idle_well, run):
    def named(s):
        return "--model", s.kind, s.vid, s.rid, s.at
    given = [a for k, v in {**needed(geo), **needed(idle_well)}.items() for a in ("--justify", k, v)]
    with pytest.raises(SystemExit, match="Give --justify"):
        run("approve-together", *named(geo), *named(idle_well), *given[:-3])
    with pytest.raises(SystemExit, match="not a material warning"):
        run("approve-together", *named(geo), *named(idle_well), *given, "--justify", "abc", "x")
    assert approvals(geo) == 0
    run("approve-together", *named(geo), *named(idle_well), *given)
    assert approvals(geo) == 2


def test_the_workbench_takes_them(cfg, idle_well):
    from arsnt.geo.review_app import ReviewApp
    app = ReviewApp(cfg, idle_well.vid, token="T", kind="well", can_decide=True)
    st = app.decision_state(idle_well.vid)
    assert [f["needs_justification"] for f in st["findings"]] == [True] and st["findings_error"] is None
    body = {"version_id": idle_well.vid, "action": "approve", "confirm": st["confirm_text"]}
    with pytest.raises(ToolError, match="material warning"):
        app.decide_version(body)
    assert app.decide_version({**body, "justifications": needed(idle_well)})["header"]["status"] == "approved"


def test_the_service_takes_them(cfg, idle_well):
    rv = DataService("reviewer", cfg)
    assert rv.approve("well", idle_well.vid, idle_well.rid, justifications=needed(idle_well))["ok"]
