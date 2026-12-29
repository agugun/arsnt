"""End-to-end SPE1 and SPE9 verification across immutable capture, approved policy preflight, and OPM Flow (#684)."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import shutil

import pytest

from arsnt.core import db, models
from arsnt.deck import immutable_source_capture as imm, import_pipeline, render
from arsnt.fluid import (
    acceptance_preflight as pf,
    approved_policy,
    blackoil_profile_verification as bfv,
    review_registry,
    warning_intents as wi,
)
from tests.spe1_template import DECK as SPE1_DECK
from tests.spe9_template import DECK as SPE9_DECK, FOLDER as SPE9_FOLDER


@pytest.mark.parametrize(
    "case_name,deck_src,copy_dir,expected_files,expected_includes",
    [
        ("SPE1", SPE1_DECK, None, 1, 0),
        ("SPE9", SPE9_DECK, SPE9_FOLDER, 3, 2),
    ],
)
def test_spe1_and_spe9_end_to_end_immutable_capture_approved_policy_and_flow(
    cfg,
    tmp_path,
    case_name,
    deck_src,
    copy_dir,
    expected_files,
    expected_includes,
):
    src_dir = tmp_path / f"{case_name}_src"
    src_dir.mkdir()
    if copy_dir is not None:
        for item in copy_dir.iterdir():
            if item.is_file():
                shutil.copy2(item, src_dir / item.name)
    else:
        shutil.copy2(deck_src, src_dir / deck_src.name)
    deck_path = src_dir / deck_src.name

    # 1. Direct import with immutable parser-consumed source + INCLUDE closure (#657)
    result = import_pipeline.import_to_drafts(cfg, str(deck_path), case_name)
    assert result["ok"], result
    assert result["structured_qc"]["status"] == "captured"

    closure_summary = result["immutable_source_closure"]
    assert closure_summary["result"] == "captured"
    snap_dir = Path(closure_summary["snapshot_dir"])

    vid = result["versions"]["fluid"]
    with closing(db.connect(cfg.database)) as con:
        fluid = models.get_model(con, "fluid", vid)
        spec_raw = con.execute("SELECT spec_json FROM fluid_model_versions WHERE id=?", (vid,)).fetchone()["spec_json"]
        spec_dict = json.loads(spec_raw)
        rr = models.review_readiness(con, "fluid", vid)
        geo = render.combine(
            models.get_model(con, "geo", result["versions"]["geo"]),
            models.get_model(con, "res", result["versions"]["res"]),
        )
        well = models.get_model(con, "well", result["versions"]["well"])
        file_map = {
            r["id"]: str(Path(r["path"]).resolve())
            for r in con.execute("SELECT id, path FROM files").fetchall()
        }

    closure_record = spec_dict[imm.SPEC_KEY]
    assert len(closure_record["files"]) == expected_files
    assert len(closure_record["includes"]) == expected_includes
    assert imm.verify_immutable_closure(snap_dir, closure_record)["result"] == "verified"
    assert imm.compare_external_drift(deck_path, closure_record)["result"] == "matches_immutable_closure"

    # 2. Direct-import black-oil profile assessment (#658 / #650 P1)
    profile = bfv.assess_direct_import_profile(fluid)
    assert profile["in_profile"] is True, profile["blockers"]
    assert profile["unit_system"] == "FIELD"
    assert profile["phases"] == ["GAS", "OIL", "WATER"]
    assert profile["ntpvt"] == 1
    assert profile["has_rsvd"] is True
    assert profile["has_pbvd"] is False
    assert profile["engineering_acceptance"] == "not_evaluated"

    # 3. Locked approved-policy preflight evaluation (#667 / #670)
    review_id = result["structured_qc"]["review_id"]
    reg, _ = review_registry.load_registered(cfg, vid, review_id)
    target = pf.ReviewedDecisionTarget(
        version_id=vid,
        review_id=review_id,
        inventory_sha256=reg.receipt.inventory_sha256,
        receipt_file_id=reg.file_id,
        receipt_file_sha256=reg.receipt.file_sha256,
        report_file_id=rr["qc_report"]["id"],
        report_sha256=rr["qc_report"]["sha256"],
        submitted_at=rr["qc_ready_at"],
    )
    draft_pf = pf.read_preflight(cfg, vid, review_id, reg.receipt.inventory_sha256)
    mat_intents = tuple(
        wi.WarningIntent(b.scope, b.finding_sha256, f"Verified {case_name} material warning.", True)
        for b in draft_pf.blockers
        if b.code == "material_warning_unacknowledged" and b.scope and b.finding_sha256
    )
    (bound,) = pf.read_locked_policy_batch(cfg, (pf.FluidDecisionSelection(target, mat_intents),))
    assert bound.evaluation.policy_id == approved_policy.APPROVED_POLICY_ID
    assert bound.evaluation.policy_sha256 == approved_policy.APPROVED_POLICY_V1_SHA256
    assert bound.evaluation.policy_satisfied is True, bound.evaluation.blockers
    assert bound.evaluation.blockers == ()
    assert bound.expected_instance_count >= 73
    # Acceptance remains strictly locked
    assert bound.acceptance_enabled is False
    assert bound.engineering_acceptance == "not_evaluated"
    assert bound.evaluation.acceptance_enabled is False
    assert bound.evaluation.engineering_acceptance == "not_evaluated"

    # 4. Render from stored SQLite rows and compare against source deck in OPM Flow (#658)
    if not shutil.which("flow"):
        pytest.skip("OPM Flow binary not available in this environment")

    deck_spec = json.loads(Path(result["spec"]).read_text(encoding="utf-8"))
    rendered = render.render(deck_spec, fluid, geo, well, file_map)
    flow_cmp = bfv.run_flow_init_comparison(deck_path, rendered, tmp_path / f"{case_name}_flow")
    assert flow_cmp["status"] == "verified", flow_cmp
    assert flow_cmp["source_exit_code"] == 0
    assert flow_cmp["rendered_exit_code"] == 0
    assert flow_cmp["engineering_acceptance"] == "not_evaluated"
    assert {"INIT_PRESSURE_MEAN", "INIT_RS_MEAN", "INIT_SWAT_MEAN", "INIT_SGAS_MEAN"} <= set(flow_cmp["metrics"])
    for key, comp in flow_cmp["metrics"].items():
        assert comp["within_tolerance"] is True, f"{case_name} {key}: {comp}"
