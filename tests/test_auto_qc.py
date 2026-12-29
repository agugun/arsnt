"""Automatic QC capture for geological, rock and well submissions (#669): pending on submit, then captured (the QC
report and, where the build's QC notebook writes one, qc_summary.json, bound by digest) or failed with a reason;
read and retried per kind; shown by readiness; never a decision (D2).

The validator is stubbed to pass: the synthetic versions here have no model data, and validation is not this issue's.
"""
import json
from contextlib import closing

import pytest

from arsnt import contract
from arsnt.core import auto_qc, db, files, models, readiness, studies
from arsnt.notebooks import runner
from arsnt.servers.data_server import DataService
from tests.test_contract import _run, _toml

STUDY = "FieldA"
KINDS = ("geo", "res", "well")


@pytest.fixture
def con(cfg, monkeypatch):
    monkeypatch.setattr(models, "run_validator", lambda con, kind, vid: {"passed": True, "errors": [],
                                                                          "warnings": []})
    with closing(db.connect(cfg.database)) as c:
        studies.init_study(c, cfg.file_store / "studies", STUDY, "When does the water break through?")
        c.commit()
        yield c


def _draft(con, kind) -> int:
    """A draft version of the study's model of this kind (res and well on a geo version)."""
    name = {"geo": f"{STUDY}_Geo", "res": f"{STUDY}_Res", "well": f"{STUDY}_Wells"}[kind]
    with con:
        con.execute("BEGIN")
        gm = con.execute("INSERT INTO geo_models (name) VALUES (?)", (f"{STUDY}_Geo_{kind}",)).lastrowid
        geo = con.execute("INSERT INTO geo_model_versions (geo_model_id, version, status, unit_system, grid_type, "
                          "nx, ny, nz) VALUES (?, 1, 'draft', 'METRIC', 'cartesian', 2, 2, 1)", (gm,)).lastrowid
        if kind == "geo":
            con.execute("UPDATE geo_models SET name = ? WHERE id = ?", (name, gm))
            return geo
        mid = con.execute(f"INSERT INTO {kind}_models (name) VALUES (?)", (name,)).lastrowid
        extra = ", start_date, origin" if kind == "well" else ""
        values = ", '2025-01-01', 'built'" if kind == "well" else ""
        return con.execute(f"INSERT INTO {kind}_model_versions ({kind}_model_id, version, status, unit_system, "
                           f"geo_version_id{extra}) VALUES (?, 1, 'draft', 'METRIC', ?{values})",
                           (mid, geo)).lastrowid


def _folder(cfg, con, kind, vid):
    h = models.header(con, kind, vid)
    return runner.qc_dir(cfg.file_store, h["model_name"], h["version"], kind=kind, version_id=vid)


def _report(cfg, con, kind, vid, text="<html>QC</html>"):
    path = cfg.file_store / "qc" / f"{kind}_{vid}_report.html"
    path.write_text(text)
    return files.register_file(con, path, "qc_report")


def _notebook(cfg, con, kind, vid, summary: dict | str | None):
    """What a build's QC notebook leaves: its payload and (unless None) its qc_summary.json."""
    folder = _folder(cfg, con, kind, vid)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "payload.json").write_text("{}")
    if summary is not None:
        (folder / "qc_summary.json").write_text(summary if isinstance(summary, str) else json.dumps(summary))
    return folder


def _submit(cfg, con, kind, vid, fid) -> dict:
    return DataService(kind, cfg).submit_for_review(kind, vid, fid)


def _component(cfg, con, kind):
    return next(c for c in readiness.study_readiness(cfg, con, STUDY)["components"] if c["component"] == kind)


@pytest.mark.parametrize("kind", KINDS)
def test_a_deck_rebuild_is_captured_with_its_report_and_no_summary(cfg, con, kind):
    vid = _draft(con, kind)
    fid = _report(cfg, con, kind, vid)
    r = _submit(cfg, con, kind, vid, fid)
    qc = r["automatic_qc"]
    assert qc["status"] == "captured" and qc["engineering_acceptance"] == "not_evaluated"
    assert qc["evidence"]["summary"] == "not_produced" and qc["evidence"]["summary_sha256"] is None
    s = auto_qc.status(cfg, kind, vid)
    assert (s["state"], s["evidence"], s["retry_allowed"]) == ("captured", qc["evidence"], False)
    c = _component(cfg, con, kind)
    assert (c["status"], c["detail"]["automatic_qc"]) == ("ready_for_review", "captured")


@pytest.mark.parametrize("kind", KINDS)
def test_a_notebook_build_is_captured_with_its_summary(cfg, con, kind):
    vid = _draft(con, kind)
    fid = _report(cfg, con, kind, vid)
    folder = _notebook(cfg, con, kind, vid, {"version_id": vid, "findings": [{"status": "warn"}, {"status": "pass"}]})
    ev = _submit(cfg, con, kind, vid, fid)["automatic_qc"]["evidence"]
    assert ev["summary"] == "present" and ev["findings"] == 2
    assert ev["summary_sha256"] == files.sha256_of(folder / "qc_summary.json")
    assert ev["report_sha256"] == files.sha256_of(cfg.file_store / "qc" / f"{kind}_{vid}_report.html")


@pytest.mark.parametrize("summary,why", [
    (None, "its qc_summary.json is missing"),
    ("{", "can't be read as JSON"),
    ("[1, 2]", "is not a JSON object"),
    ({"version_id": 999, "findings": []}, "is for version 999"),
])
def test_missing_or_wrong_qc_fails_with_its_reason_and_doesn_t_block(cfg, con, summary, why):
    vid = _draft(con, "geo")
    fid = _report(cfg, con, "geo", vid)
    _notebook(cfg, con, "geo", vid, summary)
    r = _submit(cfg, con, "geo", vid, fid)                 # the submission stands: it isn't a failed build
    assert r["ok"] and r["header"]["status"] == "qc_ready"
    assert r["automatic_qc"]["status"] == "failed" and why in r["automatic_qc"]["reason"]
    assert "retry-auto-qc" in r["spoken_summary"]
    s = auto_qc.status(cfg, "geo", vid)
    assert s["state"] == "failed" and why in s["reason"] and s["retry_allowed"]
    c = _component(cfg, con, "geo")
    at = r["header"]["qc_ready_at"]
    assert c["status"] == "needs_attention" and c["reason"].endswith("automatic QC failed to run")
    assert f"arsnt geo retry-auto-qc {vid} --report-id {fid} --submitted-at '{at}' --json" in c["next_action"]
    # D2: a failed capture doesn't stop the version being approved
    assert models.decide(con, "geo", vid, "approved", "tester", fid, "ok")["status"] == "approved"


def test_a_capture_that_doesn_t_finish_stays_pending(cfg, con, monkeypatch):
    vid = _draft(con, "res")
    fid = _report(cfg, con, "res", vid)

    def crash(*a, **k):
        raise RuntimeError("the file store went away")
    monkeypatch.setattr(auto_qc, "evidence", crash)
    r = _submit(cfg, con, "res", vid, fid)
    assert r["ok"] and r["automatic_qc"]["status"] == "pending"
    assert auto_qc.status(cfg, "res", vid)["state"] == "pending"
    c = _component(cfg, con, "res")
    assert c["status"] == "in_progress" and "arsnt res auto-qc-status" in c["next_action"]


def test_a_changed_report_reads_stale_and_a_retry_fails_until_it_is_restored(cfg, con):
    vid = _draft(con, "well")
    fid = _report(cfg, con, "well", vid)
    at = _submit(cfg, con, "well", vid, fid)["header"]["qc_ready_at"]
    report = cfg.file_store / "qc" / f"well_{vid}_report.html"
    original = report.read_text()
    report.write_text(original + "<!-- changed -->")
    s = auto_qc.status(cfg, "well", vid)
    assert s["state"] == "stale" and s["reason"] == f"QC report file {fid} has changed since it was registered"
    assert str(cfg.file_store) not in s["reason"]                  # no local path on this transport
    with pytest.raises(auto_qc.CaptureFailed, match="has changed since it was registered"):
        auto_qc.retry(cfg, "well", vid, fid, at)
    assert auto_qc.status(cfg, "well", vid)["state"] == "failed"
    report.write_text(original)
    r = auto_qc.retry(cfg, "well", vid, fid, at)
    assert set(r) == set(contract.COMMANDS["well retry-auto-qc"]["json"]) and r["state"] == "captured"
    assert auto_qc.status(cfg, "well", vid)["state"] == "captured"


def test_a_retry_for_another_submission_is_refused_and_records_nothing(cfg, con):
    vid = _draft(con, "geo")
    fid = _report(cfg, con, "geo", vid)
    _submit(cfg, con, "geo", vid, fid)
    before = con.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
    with pytest.raises(auto_qc.SubmissionChanged, match="submission changed"):
        auto_qc.retry(cfg, "geo", vid, fid, "2020-01-01 00:00:00.000000")
    with pytest.raises(auto_qc.SubmissionChanged):
        auto_qc.retry(cfg, "geo", vid, fid + 1, models.header(con, "geo", vid)["qc_ready_at"])
    assert con.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == before


def test_a_submission_from_before_669_reads_not_recorded_and_readiness_is_unchanged(cfg, con):
    vid = _draft(con, "geo")
    fid = _report(cfg, con, "geo", vid)
    with con:
        con.execute("BEGIN")
        con.execute("UPDATE geo_model_versions SET status = 'qc_ready', qc_report_file_id = ?, "
                    "qc_ready_at = '2026-01-01 00:00:00.000000', qc_json = '{}' WHERE id = ?", (fid, vid))
    s = auto_qc.status(cfg, "geo", vid)
    assert (s["state"], s["retry_allowed"]) == ("not_recorded", True)
    c = _component(cfg, con, "geo")
    assert (c["status"], c["detail"]["automatic_qc"]) == ("ready_for_review", None)


def test_a_draft_is_not_submitted_and_an_unreadable_observation_never_reads_captured(cfg, con):
    vid = _draft(con, "geo")
    assert auto_qc.status(cfg, "geo", vid)["state"] == "not_submitted"
    fid = _report(cfg, con, "geo", vid)
    at = _submit(cfg, con, "geo", vid, fid)["header"]["qc_ready_at"]
    with con:
        con.execute("BEGIN")
        con.execute("INSERT INTO audit_log(tool, profile, args_sha256, outcome) VALUES (?,?,?,?)",
                    ("geo_auto_qc_capture_v1", "core", auto_qc.submission_key("geo", vid, fid, at), "passed"))
    with pytest.raises(ValueError, match="invalid automatic geo QC observation"):
        auto_qc.latest(con, "geo", vid, fid, at)
    assert _component(cfg, con, "geo")["detail"]["automatic_qc"] == "failed"
    with pytest.raises(ValueError, match="writer transaction"):
        auto_qc.record(con, "geo", vid, fid, at, "captured")
    with pytest.raises(Exception, match="not 'fluid'"):
        auto_qc.status(cfg, "fluid", vid)


@pytest.mark.parametrize("kind", KINDS)
def test_the_commands_answer_as_the_contract_declares_and_the_status_writes_nothing(cfg, con, kind, tmp_path,
                                                                                     capsys):
    vid = _draft(con, kind)
    fid = _report(cfg, con, kind, vid)
    at = _submit(cfg, con, kind, vid, fid)["header"]["qc_ready_at"]
    toml = str(_toml(cfg, tmp_path))
    before = cfg.database.read_bytes()
    code, out, err = _run(capsys, "--config", toml, kind, "auto-qc-status", str(vid), "--json")
    assert (code, err) == (0, "") and cfg.database.read_bytes() == before
    data = json.loads(out)
    assert list(data) == contract.COMMANDS[f"{kind} auto-qc-status"]["json"]
    assert data["schema"] == {"name": "arsnt.model_auto_qc_status", "version": 1} and data["state"] == "captured"
    code, out, err = _run(capsys, "--config", toml, kind, "retry-auto-qc", str(vid), "--report-id", str(fid),
                          "--submitted-at", at, "--json")
    assert code == 0 and list(json.loads(out)) == contract.COMMANDS[f"{kind} retry-auto-qc"]["json"]
    code, out, err = _run(capsys, "--config", toml, kind, "retry-auto-qc", str(vid), "--report-id", str(fid),
                          "--submitted-at", "2020-01-01 00:00:00.000000", "--json")
    assert (code, out) == (1, "") and "submission changed" in err


def test_fluid_s_lifecycle_is_its_own():
    assert "fluid" not in auto_qc.KINDS
    for kind in KINDS:
        assert contract.COMMANDS[f"{kind} auto-qc-status"]["dataset_schema"]["name"] == auto_qc.STATUS_SCHEMA
    assert contract.COMMANDS["fluid auto-qc-status"]["dataset_schema"]["name"] == "arsnt.fluid_auto_qc_status"
