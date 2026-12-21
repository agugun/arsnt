"""A read-only projection of the existing review guards, not new engineering acceptance (#449)."""
import hashlib
import json
from contextlib import closing

import pytest

from arsnt import contract
from arsnt.core import db, files, models, review
from arsnt.core.errors import ToolError
from tests.conftest import fluid_rows
from tests.test_contract import _run, _toml


@pytest.fixture
def draft(cfg):
    with closing(db.connect(cfg.database)) as con:
        vid = models.create_version(con, "fluid", "FieldA_Oil",
                                    {"unit_system": "METRIC", "phases": "OIL,WATER,GAS"})["version_id"]
        for table, rows in fluid_rows().items():
            models.write_tables(con, "fluid", vid, table, rows)
        yield con, vid


@pytest.fixture
def waiting(draft, qc_file):
    con, vid = draft
    fid = files.register_file(con, qc_file, "qc_report")
    header = models.submit_for_review(con, "fluid", vid, fid)
    return con, vid, fid, header["qc_ready_at"]


def test_draft_is_not_ready_and_query_does_not_write(draft, cfg, tmp_path, capsys):
    con, vid = draft
    before = cfg.database.read_bytes()
    code, out, err = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "review", "readiness",
                          "fluid", str(vid), "--json")
    data = json.loads(out)
    assert (code, err) == (0, "")
    assert set(contract.COMMANDS["review readiness"]["json"]) == set(data)
    assert data["status"] == "draft" and data["qc_report"] is None
    assert data["legacy_review"]["reason"] == "not_qc_ready"
    assert data["legacy_review"]["guard_passed"] is False
    assert data["recorded_decision"] is None
    assert data["engineering_acceptance"]["state"] == "not_evaluated"
    assert cfg.database.read_bytes() == before
    assert not con.execute("SELECT 1 FROM approvals").fetchone()


def test_ready_report_is_exact_and_read_is_not_acceptance(waiting, cfg, qc_file, tmp_path, capsys):
    con, vid, fid, submitted = waiting
    before = cfg.database.read_bytes()
    code, out, err = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "review", "readiness",
                          "fluid", str(vid), "--qc-report", str(fid), "--submitted", submitted, "--json")
    data = json.loads(out)
    assert (code, err) == (0, "")
    assert data["status"] == "qc_ready"
    assert data["qc_ready_at"] == submitted
    assert data["qc_report"] == {"id": fid, "path": str(qc_file.resolve()),
                                 "sha256": hashlib.sha256(qc_file.read_bytes()).hexdigest()}
    assert data["legacy_review"]["guard_passed"] is True
    assert data["legacy_review"]["reason"] is None
    assert data["engineering_acceptance"]["reason"] == "versioned_policy_unavailable"
    assert data["recorded_decision"] is None
    assert cfg.database.read_bytes() == before
    assert not con.execute("SELECT 1 FROM approvals").fetchone()


@pytest.mark.parametrize("change,reason", [("overwrite", "report_changed"), ("delete", "report_missing")])
def test_report_integrity_guard_is_shared(waiting, qc_file, change, reason):
    con, vid, fid, submitted = waiting
    if change == "overwrite":
        qc_file.write_text("changed bytes")
    else:
        qc_file.unlink()
    data = models.review_readiness(con, "fluid", vid)
    assert data["legacy_review"]["reason"] == reason
    with pytest.raises(ToolError) as err:
        models.decide(con, "fluid", vid, "approved", "tester", fid, qc_ready_at=submitted)
    assert str(err.value) == data["legacy_review"]["message"]
    assert not con.execute("SELECT 1 FROM approvals").fetchone()


def test_unreadable_report_fails_closed(waiting, monkeypatch):
    con, vid, fid, submitted = waiting

    def unreadable(_path):
        raise PermissionError("permission denied")

    monkeypatch.setattr(files, "sha256_of", unreadable)
    data = models.review_readiness(con, "fluid", vid)
    assert data["legacy_review"]["reason"] == "report_unreadable"
    with pytest.raises(ToolError, match="could not be read"):
        models.decide(con, "fluid", vid, "approved", "tester", fid, qc_ready_at=submitted)
    assert not con.execute("SELECT 1 FROM approvals").fetchone()


def test_an_explicit_missing_report_is_not_defaulted(waiting):
    con, vid, _, _ = waiting
    data = models.review_readiness(con, "fluid", vid, qc_report_file_id=0)
    assert data["legacy_review"]["reason"] == "report_required"


def test_stale_report_and_submission_after_preview(waiting, cfg):
    con, vid, fid, first = waiting
    shown = models.review_readiness(con, "fluid", vid)
    assert shown["legacy_review"]["guard_passed"]
    # Another connection resubmits the same version and same report bytes.
    with closing(db.connect(cfg.database)) as writer:
        models.return_to_draft(writer, "fluid", vid)
        header = models.submit_for_review(writer, "fluid", vid, fid)
    assert first != header["qc_ready_at"]
    old = models.review_readiness(con, "fluid", vid, qc_report_file_id=fid, qc_ready_at=first)
    assert old["legacy_review"]["reason"] == "stale_submission"
    with pytest.raises(ToolError, match="resubmitted since"):
        models.decide(con, "fluid", vid, "approved", "tester", fid, qc_ready_at=first)
    assert not con.execute("SELECT 1 FROM approvals").fetchone()
    stale_report = models.review_readiness(con, "fluid", vid, qc_report_file_id=fid + 1)
    assert stale_report["legacy_review"]["reason"] == "stale_report"
    assert models.review_readiness(con, "fluid", vid)["legacy_review"]["guard_passed"]


def test_open_change_comment_is_rechecked_and_note_is_not_a_blocker(waiting, cfg):
    con, vid, fid, submitted = waiting
    review.add_comment(con, "fluid", vid, "note", "tester", severity="note")
    assert models.review_readiness(con, "fluid", vid)["legacy_review"]["guard_passed"]
    with closing(db.connect(cfg.database)) as writer:
        blocking = review.add_comment(writer, "fluid", vid, "Check pressure", "tester")["id"]
    r = models.review_readiness(con, "fluid", vid)
    assert r["open_change_comments"] == [blocking]
    assert r["legacy_review"]["reason"] == "open_change_comments"
    with pytest.raises(ToolError, match=f"#{blocking}"):
        models.decide(con, "fluid", vid, "approved", "tester", fid, qc_ready_at=submitted)
    assert not con.execute("SELECT 1 FROM approvals").fetchone()
    # Existing rejection semantics deliberately remain available.
    models.decide(con, "fluid", vid, "rejected", "tester", fid, "Check pressure", submitted)
    after = models.review_readiness(con, "fluid", vid)
    assert after["recorded_decision"]["decision"] == "rejected"
    assert after["legacy_review"]["reason"] == "not_qc_ready"


@pytest.mark.parametrize("reviewer,provenance", [("tester", "recorded_reviewer"),
                                                 ("auto (approval disabled)", "legacy_auto")])
def test_historical_approval_does_not_prove_new_policy(waiting, reviewer, provenance):
    con, vid, fid, submitted = waiting
    models.decide(con, "fluid", vid, "approved", reviewer, fid, qc_ready_at=submitted)
    data = models.review_readiness(con, "fluid", vid)
    assert data["status"] == "approved"
    assert data["recorded_decision"]["provenance"] == provenance
    assert data["recorded_decision"]["reviewer"] == reviewer
    assert data["recorded_decision"]["qc_report_file_id"] == fid
    assert data["legacy_review"]["guard_passed"] is False
    assert data["engineering_acceptance"]["state"] == "not_evaluated"
    assert con.execute("SELECT COUNT(*) FROM approvals").fetchone()[0] == 1


@pytest.mark.parametrize("state", ["missing", "newer", "upgrade"])
def test_refuses_incompatible_workspace_without_creating_or_migrating(cfg, tmp_path, capsys, state):
    config = _toml(cfg, tmp_path)
    if state == "missing":
        cfg.database.unlink()
    else:
        with closing(db.connect(cfg.database)) as con:
            version = db.schema_version() + (1 if state == "newer" else -1)
            con.execute(f"PRAGMA user_version = {version}")
    before = cfg.database.read_bytes() if cfg.database.exists() else None
    code, out, _ = _run(capsys, "--config", str(config), "review", "readiness", "fluid", "1", "--json")
    # CLI main raises SystemExit(message), which the real interpreter emits to stderr with exit 1.
    assert isinstance(code, str) and out == ""
    if state == "missing":
        assert not cfg.database.exists()
    else:
        assert cfg.database.read_bytes() == before


def test_nonexistent_version_refused_without_write(cfg, tmp_path, capsys):
    before = cfg.database.read_bytes()
    code, out, _ = _run(capsys, "--config", str(_toml(cfg, tmp_path)),
                        "review", "readiness", "well", "999", "--json")
    assert "not found" in code and out == ""
    assert cfg.database.read_bytes() == before


@pytest.mark.parametrize("kind", ["geo", "res", "well"])
def test_other_model_kinds_keep_exact_revision_identity(cfg, kind):
    with closing(db.connect(cfg.database)) as con:
        geo = models.create_version(con, "geo", "Grid", {"unit_system": "METRIC", "grid_type": "cartesian",
                                                        "nx": 1, "ny": 1, "nz": 1, "dx": 10, "dy": 10,
                                                        "dz": 1, "tops": 1000})
        if kind == "geo":
            vid = geo["version_id"]
        else:
            vid = models.create_version(con, kind, f"Field_{kind}",
                                        {"unit_system": "METRIC", "geo_version_id": geo["version_id"]})["version_id"]
        data = models.review_readiness(con, kind, vid)
        assert data["kind"] == kind and data["version_id"] == vid
        assert data["status"] == "draft" and data["legacy_review"]["reason"] == "not_qc_ready"
