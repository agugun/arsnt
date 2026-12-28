"""Actual synthetic Core producers; historical audit storage, not acceptance."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json

import pytest

from arsnt.core import db, qc_policy as qc, qc_snapshot
from arsnt.fluid import review_store as store
from arsnt.fluid.review_inventory import FluidWorkspaceReview, read_workspace_fluid_review
from arsnt.validators.fluid_policy_preview import _bytes, _sha
from arsnt.validators.fluid_review_inventory import build_review_inventory
from tests.test_fluid_qc_contract import _notebook
from tests.test_fluid_qc_dataset import populate, version
from tests.test_fluid_lab_policy_preview import raw_for


@pytest.fixture
def capture(cfg):
    with closing(db.connect(cfg.database)) as con:
        vid = version(con)
        populate(con, vid)
        _, _, lab, _ = _notebook(con, cfg, vid, raw_for(vid))
    return read_workspace_fluid_review(cfg, vid, "review: /../ α"), lab


def publish(cfg, capture):
    inv = capture[0].inventory
    return store.publish(cfg, inv.version_id, inv.review_id, inv.sha256)


def test_round_trip_real_six_scopes_and_read_only_source(cfg, capture):
    review, _ = capture
    before_db = cfg.database.read_bytes()
    before_files = {p: p.read_bytes() for p in cfg.file_store.rglob("*") if p.is_file()}
    receipt = publish(cfg, capture)
    path = store._path(cfg.file_store, receipt.version_id, receipt.review_id)
    assert path.parent == cfg.file_store / "fluid-review-v1"
    assert receipt.file_sha256 == _sha(path.read_bytes())
    assert receipt.inventory_sha256 == review.inventory.sha256
    assert store.load(cfg.file_store, receipt) == review
    assert publish(cfg, capture) == receipt
    assessments = [f.assessment for s in review.inventory.scopes for f in s.findings]
    assert any(a.blocker == "mandatory_failed" for a in assessments)
    assert any(a.blocker == "material_warning_unacknowledged" for a in assessments)
    assert review.inventory.engineering_acceptance == "not_evaluated"
    assert cfg.database.read_bytes() == before_db
    assert {p: p.read_bytes() for p in before_files} == before_files
    assert set(p for p in cfg.file_store.rglob("*") if p.is_file()) == set(before_files) | {path}


@pytest.mark.parametrize("change", ["stored", "lab"])
def test_changed_source_refused_but_historical_snapshot_loads(cfg, capture, change):
    review, lab = capture
    inv = review.inventory
    receipt = publish(cfg, capture)
    if change == "stored":
        with closing(db.connect(cfg.database)) as con:
            con.execute("UPDATE pvtw SET bw=2 WHERE version_id=?", (inv.version_id,))
    else:
        lab.write_bytes(lab.read_bytes().replace(b"synthetic", b"changed"))
    # Old displayed inventory cannot be published from changed live sources.
    with pytest.raises(qc.PolicyError, match="inventory changed"):
        publish(cfg, capture)
    updated = read_workspace_fluid_review(cfg, inv.version_id, inv.review_id)
    assert updated.inventory.sha256 != inv.sha256
    with pytest.raises(qc.PolicyError, match="already published"):
        store.publish(cfg, inv.version_id, inv.review_id, updated.inventory.sha256)
    assert store.load(cfg.file_store, receipt) == review
    new = read_workspace_fluid_review(cfg, inv.version_id, "new-review")
    fresh = store.publish(cfg, inv.version_id, "new-review", new.inventory.sha256)
    assert store.load(cfg.file_store, fresh) == new


def test_concurrent_identical_writers(cfg, capture):
    with ThreadPoolExecutor(max_workers=4) as pool:
        receipts = list(pool.map(lambda _: publish(cfg, capture), range(8)))
    assert len(set(receipts)) == 1
    assert store.load(cfg.file_store, receipts[0]) == capture[0]
    assert len(list((cfg.file_store / "fluid-review-v1").iterdir())) == 1


def test_incomplete_inventory_and_failed_publication(cfg, capture, monkeypatch):
    review, _ = capture
    inv = review.inventory
    partial = review.previews[:-1]
    incomplete = FluidWorkspaceReview(build_review_inventory(inv.version_id, inv.review_id,
                                       inv.revision_sha256, partial), partial)
    monkeypatch.setattr(store, "read_workspace_fluid_review", lambda *_: incomplete)
    with pytest.raises(qc.PolicyError, match="complete fluid review"):
        store.publish(cfg, inv.version_id, inv.review_id, incomplete.inventory.sha256)
    assert not (cfg.file_store / "fluid-review-v1").exists()
    monkeypatch.setattr(store, "read_workspace_fluid_review", lambda *_: review)

    def fail(*_):
        raise OSError("link failure")
    monkeypatch.setattr(qc_snapshot.os, "link", fail)
    with pytest.raises(OSError, match="link failure"):
        publish(cfg, capture)
    assert not list((cfg.file_store / "fluid-review-v1").iterdir())


@pytest.mark.parametrize("change", ["schema", "version", "extra", "scope", "evidence", "snapshot",
                                    "inventory", "missing", "duplicate", "noncanonical", "garbage"])
def test_corruption_refused_even_with_changed_file_digest(cfg, capture, change):
    receipt = publish(cfg, capture)
    path = store._path(cfg.file_store, receipt.version_id, receipt.review_id)
    data = json.loads(path.read_bytes())
    if change == "schema":
        data["schema"] = "other"
    elif change == "version":
        data["version"] = True
    elif change == "extra":
        data["accepted"] = True
    elif change == "scope":
        data["envelope"]["evidence_documents"][0]["scope"] = "other"
    elif change == "evidence":
        data["envelope"]["evidence_documents"][0]["canonical_json"] += " "
    elif change == "snapshot":
        data["policy_snapshots"][0]["run"]["identity"]["subject_id"] = "fluid:9999"
    elif change == "inventory":
        data["envelope"]["inventory"]["engineering_acceptance"] = "accepted"
    elif change == "missing":
        data["policy_snapshots"].pop()
    raw = _bytes(data)
    if change == "duplicate":
        raw = b'{"version":1,' + raw[1:]
    elif change == "noncanonical":
        raw += b"\n"
    elif change == "garbage":
        raw = b"{"
    path.write_bytes(raw)
    with pytest.raises(qc.PolicyError, match="file digest mismatch"):
        store.load(cfg.file_store, receipt)
    with pytest.raises(qc.PolicyError):
        store.load(cfg.file_store, replace(receipt, file_sha256=_sha(raw)))
    with pytest.raises(qc.PolicyError, match="already published"):
        publish(cfg, capture)
    assert path.read_bytes() == raw


def test_receipt_identity_and_symlink_refused(cfg, capture):
    receipt = publish(cfg, capture)
    path = store._path(cfg.file_store, receipt.version_id, receipt.review_id)
    with pytest.raises(qc.PolicyError, match="inventory digest mismatch"):
        store.load(cfg.file_store, replace(receipt, inventory_sha256="a" * 64))
    wrong = replace(receipt, review_id="wrong")
    other = store._path(cfg.file_store, wrong.version_id, wrong.review_id)
    other.write_bytes(path.read_bytes())
    with pytest.raises(qc.PolicyError):
        store.load(cfg.file_store, wrong)
    target = cfg.file_store / "unrelated"
    path.rename(target)
    path.symlink_to(target)
    with pytest.raises(qc.PolicyError, match="regular file"):
        store.load(cfg.file_store, receipt)
    with pytest.raises(qc.PolicyError, match="regular file"):
        publish(cfg, capture)
