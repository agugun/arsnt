"""D5: real SQLite, file and historical review identities, no acceptance."""
from contextlib import closing
import json

import pytest

from arsnt.core import db, files, models, qc_policy as qc
from arsnt.fluid import acceptance_preflight, auto_review_transport, qc_data, review_registry
from arsnt.fluid.review_inventory import read_workspace_fluid_review
from arsnt.validators import fluid_component_dependencies as components, fluid_policy_preview
from arsnt.validators.fluid_qc_dataset import read_fluid_qc_dataset
from tests.test_fluid_qc_dataset import populate


def _model(cfg, tmp_path, *, origin="imported"):
    root = tmp_path / "root.DATA"
    root.write_bytes(b"RUNSPEC\n")
    lab = tmp_path / "private_input.csv"
    lab.write_bytes(b"p,bo\n100,1\n")
    with closing(db.connect(cfg.database)) as con:
        deck = files.register_file(con, root, "deck")
        linked = files.register_file(con, lab, "lab_report")
        vid = models.create_version(con, "fluid", "component",
            {"unit_system": "METRIC", "phases": "OIL,WATER,GAS",
             "source_deck_file_id": deck, "spec_json": {"sample": "PRIVATE-SAMPLE", "tuning_evidence": {"sha": "a"}},
             "assumptions_json": ["PRIVATE-ASSUMPTION"], "user_description": "PRIVATE-DESCRIPTION"},
            origin=origin, source_file_ids=[linked])["version_id"]
        populate(con, vid)
    return vid, root, lab, deck, linked


def _manifest(review):
    return json.loads(review.previews[0].evidence_bytes)["dependencies"]["component_dependencies"]


@pytest.mark.parametrize("change", ["root_bytes", "linked_bytes", "linked_missing", "linked_id", "registry_path",
                                    "spec", "assumptions", "description"])
def test_dependency_drift_refuses_current_receipt_but_keeps_historical(cfg, tmp_path, change):
    vid, root, lab, deck, linked = _model(cfg, tmp_path)
    old = read_workspace_fluid_review(cfg, vid, "displayed")
    old_manifest = _manifest(old)
    assert old_manifest["source_integrity"]["result"] == "pass"
    reg = review_registry.register_current(cfg, vid, "displayed", old.inventory.sha256)
    assert review_registry.load_registered(cfg, vid, "displayed") == (reg, old)
    with closing(db.connect(cfg.database)) as con:
        if change == "root_bytes":
            root.write_bytes(b"changed!")
        elif change == "linked_bytes":
            lab.write_bytes(b"p,bo\n100,2\n")
        elif change == "linked_missing":
            lab.unlink()
        elif change == "linked_id":
            new = tmp_path / "new.csv"
            new.write_bytes(lab.read_bytes())
            fid = files.register_file(con, new, "lab_report")
            con.execute("UPDATE fluid_version_sources SET file_id=? WHERE version_id=?", (fid, vid))
        elif change == "registry_path":
            new = tmp_path / "same-bytes.csv"
            new.write_bytes(lab.read_bytes())
            con.execute("UPDATE files SET path=? WHERE id=?", (str(new), linked))
        elif change == "spec":
            con.execute("UPDATE fluid_model_versions SET spec_json=? WHERE id=?",
                        (json.dumps({"sample": "PRIVATE-SAMPLE", "tuning_evidence": {"sha": "b"}}), vid))
        elif change == "assumptions":
            con.execute("UPDATE fluid_model_versions SET assumptions_json='[]' WHERE id=?", (vid,))
        else:
            con.execute("UPDATE fluid_model_versions SET user_description='changed' WHERE id=?", (vid,))
    current = read_workspace_fluid_review(cfg, vid, "displayed")
    assert old.inventory.revision_sha256 == current.inventory.revision_sha256
    assert old.inventory.sha256 != current.inventory.sha256
    assert old.previews[0].snapshot.run.identity.dependencies_sha256 != current.previews[0].snapshot.run.identity.dependencies_sha256
    assert old.previews[1:] == current.previews[1:]
    assert old_manifest != _manifest(current)
    assert review_registry.load_registered(cfg, vid, "displayed") == (reg, old)
    with pytest.raises(qc.PolicyError, match="inventory changed"):
        acceptance_preflight.read_preflight(cfg, vid, "displayed", old.inventory.sha256)
    assert str(tmp_path) not in current.previews[0].evidence_bytes.decode("ascii")
    assert "PRIVATE-SAMPLE" not in current.previews[0].evidence_bytes.decode("ascii")
    assert "PRIVATE-ASSUMPTION" not in current.previews[0].evidence_bytes.decode("ascii")
    assert "PRIVATE-DESCRIPTION" not in current.previews[0].evidence_bytes.decode("ascii")
    fresh = read_workspace_fluid_review(cfg, vid, "refreshed")
    review_registry.register_current(cfg, vid, "refreshed", fresh.inventory.sha256)
    result = acceptance_preflight.read_preflight(cfg, vid, "refreshed", fresh.inventory.sha256)
    assert not result.acceptance_enabled
    if change in ("root_bytes", "linked_bytes", "linked_missing"):
        assert any(b.code == "component_source_integrity_fail" for b in result.blockers)


def test_single_database_snapshot_and_public_raw_transport_unchanged(cfg, tmp_path, monkeypatch):
    vid, root, lab, deck, linked = _model(cfg, tmp_path)
    with closing(db.connect(cfg.database)) as con:
        con.execute("PRAGMA journal_mode=WAL")
        raw_before = read_fluid_qc_dataset(con, vid)
        old = read_workspace_fluid_review(cfg, vid, "capture")
    public = qc_data.read_workspace_fluid_qc_data(cfg, vid)
    assert "component_dependencies" not in public
    with closing(db.connect(cfg.database)) as writer:
        original = qc_data.dataset._capture_stored_source
        def concurrent(read_con, version_id):
            header, tables = original(read_con, version_id)
            writer.execute("UPDATE fluid_model_versions SET assumptions_json='[]' WHERE id=?", (vid,))
            writer.execute("UPDATE files SET path=? WHERE id=?", (str(tmp_path / "missing"), linked))
            return header, tables
        with monkeypatch.context() as patch:
            patch.setattr(qc_data.dataset, "_capture_stored_source", concurrent)
            observed = read_workspace_fluid_review(cfg, vid, "capture")
        assert observed == old
        after = read_workspace_fluid_review(cfg, vid, "capture")
        assert after.inventory.sha256 != old.inventory.sha256
        assert read_fluid_qc_dataset(writer, vid) == raw_before
        assert fluid_policy_preview.read_preview(writer, vid, "capture") == after.previews[0]
    assert qc_data.read_workspace_fluid_qc_data(cfg, vid) == public


def test_automatic_receipt_and_locked_preflight_reject_changed_external_source(cfg, tmp_path):
    vid, root, lab, deck, linked = _model(cfg, tmp_path)
    report = tmp_path / "report.html"
    report.write_text("<html>synthetic QC</html>")
    with closing(db.connect(cfg.database)) as con:
        rid = files.register_file(con, report, "qc_report")
        ts = models.submit_for_review(con, "fluid", vid, rid, accept_validator_errors=True)["qc_ready_at"]
    reg = review_registry.register_submission(cfg, vid, rid, ts)
    receipt = reg.receipt
    target = acceptance_preflight.ReviewedDecisionTarget(
        vid, receipt.review_id, receipt.inventory_sha256, reg.file_id, receipt.file_sha256,
        rid, files.sha256_of(report), ts)
    with acceptance_preflight._locked_decision_preflight(cfg, target) as (_, checked):
        assert not checked.acceptance_enabled
    root.write_bytes(b"changed root")
    with pytest.raises(qc.PolicyError, match="inventory changed"):
        with acceptance_preflight._locked_decision_preflight(cfg, target):
            pytest.fail("stale review reached decision")
    state = auto_review_transport.read_auto_qc_status(cfg, vid)
    assert state["state"] == "stale"
    assert not state["retry_allowed"]
    with closing(db.connect(cfg.database)) as con:
        assert not con.execute("SELECT 1 FROM approvals").fetchone()
        assert models.header(con, "fluid", vid)["status"] == "qc_ready"


def test_no_component_sources_remain_unverified(cfg):
    with closing(db.connect(cfg.database)) as con:
        vid = models.create_version(con, "fluid", "standalone",
            {"unit_system": "METRIC", "phases": "OIL,GAS"})["version_id"]
        with pytest.raises(ValueError, match="source snapshot"):
            components.capture(con, vid)
    p = read_workspace_fluid_review(cfg, vid, "unverified")
    assert _manifest(p)["source_integrity"]["result"] == "not_evaluated"
    review_registry.register_current(cfg, vid, "unverified", p.inventory.sha256)
    result = acceptance_preflight.read_preflight(cfg, vid, "unverified", p.inventory.sha256)
    assert any(b.code == "component_source_integrity_not_evaluated" for b in result.blockers)
    assert result.engineering_acceptance == "not_evaluated"


def test_pre_binding_v2_bundle_is_historical_and_needs_refresh(cfg):
    # Recorded from the actual merged #634 policy producer, before D5;
    # only synthetic stored rows, no registered files or private input.
    import gzip
    import hashlib
    from pathlib import Path
    from arsnt.fluid import review_store

    raw = gzip.decompress((Path(__file__).parent / "fixtures/fluid-component-review-v2.json.gz").read_bytes())
    receipt = review_store.ReviewReceipt(
        1, "historical-component-v2",
        "832c87c11222252cc5f02e7596a8914e6752f823195bfff42404005136f18192",
        "2ea27c08328ce6473aaafb20b455fecff30e8aa9e5fb303f833525c1dcbc6163")
    assert hashlib.sha256(raw).hexdigest() == receipt.file_sha256
    with closing(db.connect(cfg.database)) as con:
        vid = models.create_version(con, "fluid", "old-dependency-v2",
            {"unit_system": "METRIC", "phases": "OIL,WATER,GAS",
             "spec_json": {"sample": "synthetic"}})["version_id"]
        assert vid == 1
        populate(con, vid)
        path = review_store._path(cfg.file_store, vid, receipt.review_id)
        path.parent.mkdir()
        path.write_bytes(raw)
        con.execute("INSERT INTO files(path,sha256,kind,size_bytes,note) VALUES(?,?,?,?,?)",
                    (str(path), receipt.file_sha256, "other_input", len(raw), review_registry._note(receipt)))
    registered, historical = review_registry.load_registered(cfg, vid, receipt.review_id)
    old = historical.previews[0]
    assert old.snapshot.catalog.version == 2
    assert "component_dependencies" not in json.loads(old.evidence_bytes)["dependencies"]
    assert review_store._encode(historical) == raw
    fresh = read_workspace_fluid_review(cfg, vid, receipt.review_id)
    assert fresh.inventory.revision_sha256 == historical.inventory.revision_sha256
    assert fresh.previews[0].snapshot.catalog == old.snapshot.catalog
    assert fresh.previews[0].snapshot.profile == old.snapshot.profile
    assert fresh.inventory.sha256 != historical.inventory.sha256
    with pytest.raises(qc.PolicyError, match="inventory changed"):
        acceptance_preflight.read_preflight(cfg, vid, receipt.review_id, receipt.inventory_sha256)
    assert review_registry.load_registered(cfg, vid, receipt.review_id) == (registered, historical)
    assert path.read_bytes() == raw
