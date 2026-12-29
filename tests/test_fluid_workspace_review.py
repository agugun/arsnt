"""Real six-scope workspace review from one captured source."""
from contextlib import closing
import hashlib
import json

import pytest

from arsnt.core import db, qc_policy as qc
from arsnt.fluid import lab_policy_preview, qc_data, review_inventory
from arsnt.validators import (
    fluid_policy_preview, fluid_curve_policy_preview, fluid_region_depth_policy_preview,
    fluid_pvtg_policy_preview, fluid_plausibility_policy_preview,
)
from tests.test_fluid_qc_dataset import populate, version
from tests.test_fluid_lab_policy_preview import raw_for
from tests.test_fluid_qc_contract import _notebook


def setup(cfg, lab_state):
    with closing(db.connect(cfg.database)) as con:
        vid = version(con)
        populate(con, vid)
        if lab_state != "unavailable":
            _, _, path, _ = _notebook(con, cfg, vid, raw_for(vid))
            if lab_state == "refused":
                path.write_bytes(path.read_bytes().replace(b"synthetic", b"different"))
    return vid


def file_digests(cfg):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in cfg.file_store.rglob("*") if p.is_file()}


@pytest.mark.parametrize("lab_state", ["verified", "unavailable", "refused"])
def test_actual_producers_one_capture_and_exact_parity(cfg, monkeypatch, lab_state):
    vid = setup(cfg, lab_state)
    review_id = "integrated-review"
    with closing(db.connect(cfg.database)) as con:
        standalone = tuple(reader(con, vid, review_id) for reader in (
            fluid_policy_preview.read_preview, fluid_curve_policy_preview.read_curve_preview,
            fluid_region_depth_policy_preview.read_region_depth_preview,
            fluid_pvtg_policy_preview.read_pvtg_preview, fluid_plausibility_policy_preview.read_plausibility_preview,
        ))
    standalone += (lab_policy_preview.read_lab_preview(cfg, vid, review_id),)
    before_db = hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    before_files = file_digests(cfg)
    capture = qc_data.read_workspace_fluid_qc_data
    calls = []
    def observed(*args, **kwargs):
        calls.append((args, kwargs))
        return capture(*args, **kwargs)
    monkeypatch.setattr(qc_data, "read_workspace_fluid_qc_data", observed)
    monkeypatch.setattr(db, "connect", lambda *a, **k: pytest.fail("writable connection"))
    review = review_inventory.read_workspace_fluid_review(cfg, vid, review_id)
    assert len(calls) == 1
    assert review.previews == standalone
    assert review == review_inventory.read_workspace_fluid_review(cfg, vid, review_id)
    assert len(calls) == 2
    inv = review.inventory
    assert inv.engineering_acceptance == "not_evaluated" and not hasattr(inv, "eligible")
    assert all(scope.capture_state == "recorded" for scope in inv.scopes)
    assert all(scope.evidence_sha256 == p.evidence_sha256 for scope, p in zip(inv.scopes, review.previews))
    findings = [f.assessment for scope in inv.scopes for f in scope.findings]
    assert any(f.blocker == "mandatory_failed" for f in findings)
    warnings = [f for f in findings if f.outcome == "material_warning"]
    assert len(warnings) >= 2 and len({f.finding_sha256 for f in warnings}) == len(warnings)
    assert all(f.blocker == "material_warning_unacknowledged" for f in warnings)
    lab = json.loads(review.previews[-1].evidence_bytes)["laboratory_matching"]
    assert lab["artifact_selection"]["state"] == lab_state
    assert all(f.assessment.outcome == "not_evaluated" for f in inv.scopes[-1].findings)
    assert hashlib.sha256(cfg.database.read_bytes()).hexdigest() == before_db
    assert file_digests(cfg) == before_files


def test_changed_source_changes_review_identity(cfg):
    vid = setup(cfg, "verified")
    a = review_inventory.read_workspace_fluid_review(cfg, vid, "same-review")
    with closing(db.connect(cfg.database)) as con:
        con.execute("UPDATE pvtw SET bw=2 WHERE version_id=?", (vid,))
    b = review_inventory.read_workspace_fluid_review(cfg, vid, "same-review")
    assert a.inventory.revision_sha256 != b.inventory.revision_sha256
    assert a.inventory.sha256 != b.inventory.sha256
    assert all(x.snapshot.run.identity.revision_sha256 != y.snapshot.run.identity.revision_sha256
               for x, y in zip(a.previews, b.previews))


def test_inconsistent_scope_refused(cfg, monkeypatch):
    vid = setup(cfg, "unavailable")
    project = fluid_policy_preview._project
    monkeypatch.setattr(fluid_pvtg_policy_preview, "_project", project)
    with pytest.raises(qc.PolicyError, match="duplicate"):
        review_inventory.read_workspace_fluid_review(cfg, vid, "mixed-review")
