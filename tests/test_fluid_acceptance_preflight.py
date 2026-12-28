"""Read-only preflight against registered real synthetic fluid review captures."""
from contextlib import closing
from dataclasses import replace
import sqlite3

import pytest

from arsnt.core import db, files, models, qc_policy as qc, review
from arsnt.fluid import acceptance_preflight as preflight, qc_data, review_registry as registry, review_store
from arsnt.fluid.review_inventory import read_workspace_fluid_review
from tests.conftest import fluid_rows
from tests.test_fluid_review_store import capture  # noqa: F401
from tests.test_fluid_warning_intents import findings, intent


def _register(cfg, captured):
    inv = captured.inventory
    return registry.register_current(cfg, inv.version_id, inv.review_id, inv.sha256)


def _read(cfg, captured, intents=()):
    inv = captured.inventory
    return preflight.read_preflight(cfg, inv.version_id, inv.review_id, inv.sha256, intents)


def _files(cfg):
    return {p: p.read_bytes() for p in cfg.file_store.rglob("*") if p.is_file()}


def test_exact_receipt_current_capture_draft_and_no_writes(cfg, capture):
    captured, _ = capture
    record = _register(cfg, captured)
    original = _read(cfg, captured)
    selected = tuple(intent(s, f) for s, f in findings(captured, "material_warning"))
    assert len(selected) >= 2
    before_db, before_files = cfg.database.read_bytes(), _files(cfg)
    result = _read(cfg, captured, selected)
    assert result.registered == record
    assert result.inventory == captured.inventory
    assert result.warning_intents.inventory_sha256 == record.receipt.inventory_sha256
    assert len(result.warning_intents.warnings) == len(selected)
    assert result.engineering_acceptance == "not_evaluated"
    assert result.acceptance_enabled is False
    assert result.legacy.reason == "not_qc_ready"
    codes = {b.code for b in result.blockers}
    assert {"approved_policy_unavailable", "complete_engineering_coverage_unverified",
            "human_authorization_required", "legacy:not_qc_ready", "mandatory_failed",
            "material_warning_unacknowledged"} <= codes
    assert {b.finding_sha256 for b in result.blockers if b.draft_intent_supplied} == {
        i.finding_sha256 for i in selected}
    assert tuple(replace(b, draft_intent_supplied=False) for b in result.blockers) == original.blockers
    assert not any(f.assessment.acknowledged for s in result.inventory.scopes for f in s.findings)
    assert _read(cfg, captured, selected[::-1]) == result
    assert cfg.database.read_bytes() == before_db and _files(cfg) == before_files


def test_partial_and_invalid_intents(cfg, capture):
    captured, _ = capture
    _register(cfg, captured)
    valid = intent(*findings(captured, "material_warning")[0])
    result = _read(cfg, captured, (valid,))
    assert sum(b.draft_intent_supplied for b in result.blockers) == 1
    assert any(b.code == "material_warning_unacknowledged" and not b.draft_intent_supplied
               for b in result.blockers)
    for invalid in (replace(valid, finding_sha256="a"*64), intent(*findings(captured, "fail")[0]), valid):
        with pytest.raises(qc.PolicyError):
            _read(cfg, captured, (valid, invalid))


@pytest.mark.parametrize("change", ["stored", "lab", "bundle", "registry", "schema", "expected"])
def test_refusal_is_read_only(cfg, capture, change):
    captured, lab = capture
    inv = captured.inventory
    record = _register(cfg, captured)
    expected = inv.sha256
    if change == "stored":
        with closing(db.connect(cfg.database)) as con:
            con.execute("UPDATE pvtw SET bw=2 WHERE version_id=?", (inv.version_id,))
    elif change == "lab":
        lab.write_bytes(lab.read_bytes().replace(b"synthetic", b"changed"))
    elif change == "bundle":
        registry._path(cfg, inv.version_id, inv.review_id).write_text("corrupt")
    elif change == "registry":
        with closing(db.connect(cfg.database)) as con:
            con.execute("UPDATE files SET note='' WHERE id=?", (record.file_id,))
    elif change == "schema":
        with closing(db.connect(cfg.database, upgrade=False)) as con:
            con.execute("PRAGMA user_version=26")
    else:
        expected = "a"*64
    before_db, before_files = cfg.database.read_bytes(), _files(cfg)
    with pytest.raises(qc.PolicyError):
        preflight.read_preflight(cfg, inv.version_id, inv.review_id, expected)
    assert cfg.database.read_bytes() == before_db and _files(cfg) == before_files


def test_unregistered_orphan_is_never_adopted(cfg, capture):
    captured, _ = capture
    inv = captured.inventory
    with pytest.raises(qc.PolicyError, match="not registered"):
        _read(cfg, captured)
    review_store.publish(cfg, inv.version_id, inv.review_id, inv.sha256)
    before = _files(cfg)
    with pytest.raises(qc.PolicyError, match="not registered"):
        _read(cfg, captured)
    assert _files(cfg) == before


def test_legacy_guard_pass_never_enables_acceptance_and_open_change_blocks(cfg, qc_file):
    with closing(db.connect(cfg.database)) as con:
        vid = models.create_version(con, "fluid", "clean", {"unit_system":"METRIC", "phases":"OIL,WATER,GAS"})["version_id"]
        for table, rows in fluid_rows().items():
            models.write_tables(con, "fluid", vid, table, rows)
        fid = files.register_file(con, qc_file, "qc_report")
        submitted = models.submit_for_review(con, "fluid", vid, fid)["qc_ready_at"]
    captured = read_workspace_fluid_review(cfg, vid, "clean")
    _register(cfg, captured)
    result = _read(cfg, captured)
    assert result.legacy.guard_passed and result.legacy.report_file_id == fid
    assert result.legacy.submitted_at == submitted and result.legacy.report_sha256 == files.sha256_of(qc_file)
    assert not result.acceptance_enabled
    raw = qc_file.read_bytes()
    qc_file.write_bytes(raw + b"changed")
    changed = _read(cfg, captured)
    assert changed.legacy.reason == "report_changed"
    assert any(b.code == "legacy:report_changed" for b in changed.blockers)
    qc_file.write_bytes(raw)
    with closing(db.connect(cfg.database)) as con:
        cid = review.add_comment(con, "fluid", vid, "check the data", "tester")["id"]
    after = _read(cfg, captured)
    assert not after.legacy.guard_passed
    assert after.legacy.open_change_comments == (cid,)
    assert any(b.code == "legacy:open_change_comments" for b in after.blockers)
    with closing(db.connect(cfg.database)) as con:
        assert not con.execute("SELECT 1 FROM approvals").fetchone()


def test_one_read_only_database_snapshot(cfg, capture, monkeypatch):
    captured, _ = capture
    _register(cfg, captured)
    calls = []
    for module, name, index in [(registry, "_load_in_snapshot", 1),
                                (qc_data, "_capture_workspace_source", 0),
                                (models, "review_readiness", 0)]:
        original = getattr(module, name)

        def observe(*args, _original=original, _index=index, **kwargs):
            con = args[_index]
            assert con.in_transaction and con.execute("PRAGMA query_only").fetchone()[0] == 1
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                con.execute("DELETE FROM files")
            calls.append(con)
            return _original(*args, **kwargs)

        monkeypatch.setattr(module, name, observe)
    _read(cfg, captured)
    assert len(calls) == 3 and calls[0] is calls[1] is calls[2]
