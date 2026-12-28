"""D2: exact sparse interval applicability, not a blanket missing-data waiver."""
from contextlib import closing
import gzip
from hashlib import sha256
import json
from pathlib import Path

import pytest

from arsnt.core import db, models, qc_policy as qc
from arsnt.fluid import acceptance_preflight, review_inventory, review_registry as registry, review_store
from arsnt.validators import fluid_curve_policy_preview as preview
from arsnt.validators.fluid_qc_dataset import read_fluid_qc_dataset
from tests.test_fluid_qc_dataset import connection, insert, version  # noqa: F401
from tests.test_fluid_curve_policy_preview import findings, instance

BO = "fluid.curve.pvto.undersaturated_bo"
MU = "fluid.curve.pvto.undersaturated_mu"
TOP = "fluid.curve.pvto.highest_rs_rows"
SPARSE = preview._SPARSE_REASON


def _populate(con, vid, reg=1):
    insert(con, vid, "density", pvtnum=reg, oil=850, water=1020, gas=0.9)
    insert(con, vid, "pvto", pvtnum=reg, rs=10, pressure=100, bo=1.2, mu_o=1, is_saturated=1)
    insert(con, vid, "pvto", pvtnum=reg, rs=20, pressure=200, bo=1.3, mu_o=1, is_saturated=1)
    insert(con, vid, "pvto", pvtnum=reg, rs=20, pressure=230, bo=1.2, mu_o=1.1, is_saturated=0)


def _setup(con, unit="METRIC"):
    vid = version(con, unit=unit)
    con.execute("UPDATE fluid_model_versions SET phases='OIL',has_disgas=1 WHERE id=?", (vid,))
    _populate(con, vid)
    return vid


def _assessment(p, obs):
    return next(f for f in findings(p).findings if f.rule_id == obs.rule_id)


@pytest.mark.parametrize("unit", ["METRIC", "FIELD"])
def test_only_proven_sparse_interval_becomes_na_with_exact_anchors(connection, unit):
    con = connection
    vid = _setup(con, unit)
    data = read_fluid_qc_dataset(con, vid)
    p = preview.read_curve_preview(con, vid, "sparse")
    assert p.snapshot.catalog.version == p.snapshot.profile.version == 2
    doc = json.loads(p.evidence_bytes)
    proof, = doc["sparse_branch_applicability_proofs"]
    branch, = proof["branches"]
    assert (proof["pvtnum"], branch["branch_rs"], proof["highest_rs"]) == (1, 10, 20)
    assert len(branch["branch_rows"]) == 1
    assert len(proof["highest_branch_rows"]) == 2
    assert len(proof["region_rows"]) == 3
    assert branch["branch_rows"][0] == proof["region_rows"][0]
    for base in (BO, MU):
        obs = instance(p, base, 1, 10)
        assert (obs.applicability, obs.result, obs.reason, obs.rule_version) == (
            "not_applicable", "not_evaluated", SPARSE, 2)
        assert _assessment(p, obs).blocker is None
        assert {ref.anchor.split("/")[1] for ref in obs.evidence} == {
            "instances", "sparse_branch_applicability_proofs", "tables", "presence_outcomes"}
        assert any(ref.anchor.endswith("/branches/0") for ref in obs.evidence)
        raw = next(o for o in data["outcomes"] if o["rule_id"] == base
                   and o["scope"]["branch_rs"] == 10)
        assert (raw["applicability"], raw["result"], raw["reason"], raw["rule_version"]) == (
            "unknown", "not_evaluated", "insufficient_pairs", 1)
        assert instance(p, base, 1, 20).result == "pass"
    assert instance(p, TOP, 1, 20).rule_version == 1
    assert instance(p, "fluid.curve.pvto.saturated_pressure", 1).result == "pass"
    assert p == preview.read_curve_preview(con, vid, "sparse")
    assert data == read_fluid_qc_dataset(con, vid)  # source transport unchanged


@pytest.mark.parametrize("change", [
    "highest_singleton", "highest_bo_failure", "highest_flag_missing",
    "highest_flag_misplaced", "lower_flag_missing", "invalid_numeric",
    "invalid_grouping", "unknown_phase", "alternate_pvto",
])
def test_bad_prerequisites_never_gain_sparse_na(connection, change):
    con = connection
    vid = _setup(con)
    if change == "highest_singleton":
        con.execute("DELETE FROM pvto WHERE version_id=? AND rs=20 AND is_saturated=0", (vid,))
    elif change == "highest_bo_failure":
        con.execute("UPDATE pvto SET bo=1.4 WHERE version_id=? AND rs=20 AND pressure=230", (vid,))
    elif change == "highest_flag_missing":
        con.execute("UPDATE pvto SET is_saturated=0 WHERE version_id=? AND rs=20", (vid,))
    elif change == "highest_flag_misplaced":
        con.execute("UPDATE pvto SET is_saturated=1-is_saturated WHERE version_id=? AND rs=20", (vid,))
    elif change == "lower_flag_missing":
        con.execute("UPDATE pvto SET is_saturated=0 WHERE version_id=? AND rs=10", (vid,))
    elif change == "invalid_numeric":
        con.execute("PRAGMA ignore_check_constraints=ON")
        con.execute("UPDATE pvto SET bo=-1 WHERE version_id=? AND rs=10", (vid,))
    elif change == "invalid_grouping":
        con.execute("UPDATE pvto SET rs='bad' WHERE version_id=? AND rs=10", (vid,))
    else:
        con.execute("UPDATE fluid_model_versions SET " +
                    ("phases='UNKNOWN'" if change == "unknown_phase" else "has_disgas=0") +
                    " WHERE id=?", (vid,))
    p = preview.read_curve_preview(con, vid, "bad")
    assert not json.loads(p.evidence_bytes)["sparse_branch_applicability_proofs"]
    obs = instance(p, BO, None, None) if change == "invalid_grouping" else instance(p, BO, 1, 10)
    assert obs.applicability != "not_applicable"
    assert _assessment(p, obs).blocker == "mandatory_not_evaluated"
    if change == "highest_singleton":
        assert instance(p, TOP, 1, 20).result == "fail"


def test_many_sparse_branches_share_region_proof(connection):
    con = connection
    vid = _setup(con)
    insert(con, vid, "pvto", pvtnum=1, rs=5, pressure=50, bo=1.1, mu_o=1, is_saturated=1)
    p = preview.read_curve_preview(con, vid, "shared")
    proof, = json.loads(p.evidence_bytes)["sparse_branch_applicability_proofs"]
    assert [b["branch_rs"] for b in proof["branches"]] == [5, 10]
    assert len(proof["region_rows"]) == 4
    for i, rs in enumerate((5, 10)):
        obs = instance(p, BO, 1, rs)
        assert obs.reason == SPARSE
        assert any(ref.anchor.endswith(f"/branches/{i}") for ref in obs.evidence)


def test_highest_singleton_and_single_point_saturated_line_remain_blocked(connection):
    con = connection
    vid = _setup(con)
    con.execute("DELETE FROM pvto WHERE version_id=? AND pressure!=100", (vid,))
    p = preview.read_curve_preview(con, vid, "one")
    for base in (BO, MU):
        assert instance(p, base, 1, 10).applicability == "unknown"
    assert _assessment(p, instance(p, TOP, 1, 10)).blocker == "mandatory_failed"
    assert _assessment(p, instance(p, "fluid.curve.pvto.saturated_pressure", 1)).blocker == "mandatory_not_evaluated"


def test_region_isolation_and_highest_material_warning(connection):
    con = connection
    vid = _setup(con)
    _populate(con, vid, 2)
    con.execute("UPDATE pvto SET bo=1.4 WHERE version_id=? AND pvtnum=2 AND pressure=230", (vid,))
    con.execute("UPDATE pvto SET mu_o=0.9 WHERE version_id=? AND pvtnum=1 AND pressure=230", (vid,))
    p = preview.read_curve_preview(con, vid, "regions")
    assert instance(p, BO, 1, 10).reason == SPARSE
    assert _assessment(p, instance(p, MU, 1, 20)).blocker == "material_warning_unacknowledged"
    assert _assessment(p, instance(p, BO, 2, 10)).blocker == "mandatory_not_evaluated"


def test_v1_historical_receipt_remains_exact_and_needs_current_refresh(cfg):
    # Exact historical bytes created on source review PR #630 before D2
    # with the same synthetic population below. No field or user input data.
    raw = gzip.decompress((Path(__file__).parent / "fixtures/fluid-sparse-review-v1.json.gz").read_bytes())
    receipt = review_store.ReviewReceipt(1, "historical-sparse-v1",
                                         "df85a204d1975d39440f36c3c270a369cfc2ee68bebc9e4736fc874fa8126af1",
                                         "289a9869616cd20add800dde57d9d294f7cb5beb001ca2d9d0ef610667ea5d77")
    assert sha256(raw).hexdigest() == receipt.file_sha256
    with closing(db.connect(cfg.database)) as con:
        vid = models.create_version(con, "fluid", "sparse-v1",
                                    {"unit_system":"METRIC", "phases":"OIL","has_disgas":1})["version_id"]
        assert vid == 1
        _populate(con, vid)
        path = review_store._path(cfg.file_store, vid, receipt.review_id)
        path.parent.mkdir()
        path.write_bytes(raw)
        con.execute("INSERT INTO files(path,sha256,kind,size_bytes,note) VALUES(?,?,?,?,?)",
                    (str(path), receipt.file_sha256, "other_input", len(raw), registry._note(receipt)))
    old_record, old = registry.load_registered(cfg, vid, receipt.review_id)
    assert old.previews[0].snapshot.catalog.version == 1
    assert not any(r.rule_id.startswith("fluid.header.") for r in old.previews[0].snapshot.catalog.rules)
    old_curve = old.previews[1]
    assert old_curve.snapshot.catalog.version == 1
    assert instance(old_curve, BO, 1, 10).reason == "insufficient_pairs"
    assert review_store._encode(old) == raw
    current = review_inventory.read_workspace_fluid_review(cfg, vid, receipt.review_id)
    assert current.inventory.revision_sha256 == old.inventory.revision_sha256
    assert current.inventory.sha256 != old.inventory.sha256
    assert current.previews[0].snapshot.catalog.version == 2
    assert sum(r.rule_id.startswith("fluid.header.") for r in current.previews[0].snapshot.catalog.rules) == 5
    assert instance(current.previews[1], BO, 1, 10).reason == SPARSE
    with pytest.raises(qc.PolicyError, match="inventory changed"):
        acceptance_preflight.read_preflight(cfg, vid, receipt.review_id, receipt.inventory_sha256)
    new = review_inventory.read_workspace_fluid_review(cfg, vid, "refreshed")
    registered = registry.register_current(cfg, vid, "refreshed", new.inventory.sha256)
    assert registered.file_id != old_record.file_id
    assert registry.load_registered(cfg, vid, receipt.review_id) == (old_record, old)
    assert path.read_bytes() == raw
    result = acceptance_preflight.read_preflight(cfg, vid, "refreshed", new.inventory.sha256)
    assert result.engineering_acceptance == "not_evaluated" and not result.acceptance_enabled
