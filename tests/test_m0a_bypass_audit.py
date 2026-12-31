"""Automated M0A bypass-audit regression tests across legacy, CLI, MCP, Study, and prototype boundaries (#673).

Verifies that no legacy, MCP, auto-approve, readiness, workbench, or prototype
path can unlock `acceptance_enabled=False`, elevate a legacy decision to
trusted production eligibility, or bypass Core-pinned policy/prototype isolation.
"""
from __future__ import annotations

import ast
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sys

import pytest

from arsnt.core import db, files, models, readiness, studies
from arsnt.fluid import (
    acceptance_preflight,
    approved_policy,
    approved_policy_preflight,
    preflight_transport,
    review_inventory,
    review_receipt_transport,
    review_registry,
)
from arsnt.servers import data_server
from arsnt.validators.fluid_review_inventory import SCOPES
from tests.test_fluid_qc_dataset import insert


REPO_ROOT = Path(__file__).resolve().parent.parent
DECISION_TOOLS = frozenset({
    "approve",
    "reject",
    "accept_init_view",
    "reject_init_view",
    "decide_proposal",
    "decide_geo_proposal",
})


def test_non_reviewer_mcp_profiles_cannot_expose_decision_tools():
    assert "reviewer" in data_server.TOOLS
    for profile, tools in data_server.TOOLS.items():
        if profile == "reviewer":
            assert {"approve", "reject", "accept_init_view", "reject_init_view"} <= set(tools)
        else:
            leaked = DECISION_TOOLS & set(tools)
            assert not leaked, f"MCP profile {profile!r} unexpectedly exposes decision tools: {sorted(leaked)}"


def _seed_fluid_version(cfg, tmp_path, *, name="bypass-fluid"):
    report = tmp_path / f"{name}_report.html"
    report.write_text("<html><body>QC</body></html>", encoding="utf-8")
    with closing(db.connect(cfg.database)) as con:
        rep_id = files.register_file(con, report, "qc_report")
        vid = models.create_version(
            con,
            "fluid",
            name,
            {"unit_system": "METRIC", "phases": "OIL,WATER,GAS", "has_disgas": 1, "has_vapoil": 0},
            origin="imported",
        )["version_id"]
        for rs, p, bo, mu in ((20.0, 50.0, 1.10, 1.80), (80.0, 150.0, 1.22, 1.20), (160.0, 260.0, 1.38, 0.85)):
            insert(con, vid, "pvto", pvtnum=1, rs=rs, pressure=p, bo=bo, mu_o=mu, is_saturated=1)
            insert(con, vid, "pvto", pvtnum=1, rs=rs, pressure=p + 100.0, bo=bo - 0.03, mu_o=mu + 0.10, is_saturated=0)
        for p, bg, mu_g in ((50.0, 0.022, 0.014), (150.0, 0.0075, 0.017), (260.0, 0.0046, 0.021)):
            insert(con, vid, "pvdg", pvtnum=1, pressure=p, bg=bg, mu_g=mu_g)
        insert(con, vid, "pvtw", pvtnum=1, p_ref=200.0, bw=1.02, cw=4.5e-5, mu_w=0.50, viscosibility=0.0)
        insert(con, vid, "density", pvtnum=1, oil=820.0, water=1010.0, gas=0.85)
    return vid, rep_id


@pytest.mark.parametrize("mode", ["legacy_approve_spoofed_env", "auto_approve"])
def test_legacy_approve_and_auto_approve_never_elevate_trusted_acceptance(cfg, tmp_path, monkeypatch, mode):
    vid, rep_id = _seed_fluid_version(cfg, tmp_path, name=f"fluid-{mode}")

    if mode == "auto_approve":
        auto_cfg = replace(cfg, auto_approve=True)
        svc = data_server.DataService("fluid", auto_cfg)
        sub = svc.submit_for_review("fluid", vid, rep_id, metrics={"test": 1})
        assert sub["ok"] and sub.get("auto_approved") is True
    else:
        monkeypatch.setenv("ARSNT_REVIEWER", "spoofed-agent-actor")
        monkeypatch.setenv("OPMAGENT_REVIEWER", "spoofed-agent-actor")
        fluid_svc = data_server.DataService("fluid", cfg)
        sub = fluid_svc.submit_for_review("fluid", vid, rep_id, metrics={"test": 1})
        assert sub["ok"]
        rev_svc = data_server.DataService("reviewer", cfg)
        dec = rev_svc.approve("fluid", vid, rep_id, comment="legacy review")
        assert dec["ok"]

    # Register a review receipt against the legacy-approved revision
    review_id = f"audit-{mode}"
    captured = review_inventory.read_workspace_fluid_review(cfg, vid, review_id)
    reg = review_registry.register_current(cfg, vid, review_id, captured.inventory.sha256)

    # 1. models.review_readiness keeps engineering_acceptance not_evaluated
    with closing(db.connect(cfg.database)) as con:
        rr = models.review_readiness(con, "fluid", vid)
        assert rr["status"] == "approved"
        assert rr["engineering_acceptance"]["state"] == "not_evaluated"

    # 2. Draft preflight & preflight transport stay locked with all 3 unconditional blockers
    pf = acceptance_preflight.read_preflight(cfg, vid, review_id, captured.inventory.sha256)
    assert pf.acceptance_enabled is False
    assert pf.engineering_acceptance == "not_evaluated"
    blocker_codes = {b.code for b in pf.blockers}
    assert {
        "approved_policy_unavailable",
        "complete_engineering_coverage_unverified",
        "human_authorization_required",
    } <= blocker_codes

    pf_payload = preflight_transport.preflight_response(
        cfg,
        preflight_transport.PreflightRequest(vid, review_id, captured.inventory.sha256, ()),
    )
    assert pf_payload["acceptance_enabled"] is False
    assert pf_payload["engineering_acceptance"] == "not_evaluated"

    # 3. Receipt transport stays locked
    rc_payload = review_receipt_transport.review_receipt(
        cfg, vid, review_id, captured.inventory.sha256, register=False
    )
    assert rc_payload["acceptance_enabled"] is False
    assert rc_payload["engineering_acceptance"] == "not_evaluated"

    # 4. Study readiness reports legacy status without elevating engineering_acceptance
    with closing(db.connect(cfg.database)) as con:
        study_name = f"study_{mode}"
        studies.init_study(con, tmp_path, study_name, "bypass audit",
                           spec={"models": {"fluid": f"fluid-{mode}"}})
        sr = readiness.study_readiness(cfg, con, study_name)
    assert sr["engineering_acceptance"]["state"] == "not_evaluated"


def test_stage_b_and_step_2_modules_are_isolated_from_production_runtime():
    proto_path = REPO_ROOT / "arsnt" / "core" / "decision_request_prototype.py"
    policy_path = REPO_ROOT / "arsnt" / "fluid" / "approved_policy.py"
    bound_preflight_path = REPO_ROOT / "arsnt" / "fluid" / "approved_policy_preflight.py"
    preflight_path = REPO_ROOT / "arsnt" / "fluid" / "acceptance_preflight.py"

    allowed_importers = {
        "decision_request_prototype": {proto_path},
        # warning_review reads the rules' classes only (#818): test_mandatory_checks.py pins which names it uses
        "approved_policy": {policy_path, bound_preflight_path, REPO_ROOT / "arsnt" / "core" / "warning_review.py"},
        "approved_policy_preflight": {bound_preflight_path, preflight_path},
    }
    forbidden_everywhere = (
        "test_decision_persistence_prototype",
        "test_linked_decision_persistence_rehearsal",
    )

    for py_file in sorted((REPO_ROOT / "arsnt").rglob("*.py")):
        source = py_file.read_text(encoding="utf-8")
        for token in forbidden_everywhere:
            assert token not in source, f"production file {py_file.relative_to(REPO_ROOT)} references {token}"
        tree = ast.parse(source, filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for mod_name, allowed in allowed_importers.items():
                        if py_file not in allowed:
                            assert mod_name not in alias.name.split("."), (
                                f"production file {py_file.relative_to(REPO_ROOT)} must not import {mod_name}"
                            )
            elif isinstance(node, ast.ImportFrom):
                mod_parts = (node.module or "").split(".")
                imported_names = [alias.name for alias in node.names]
                for mod_name, allowed in allowed_importers.items():
                    if py_file not in allowed:
                        assert mod_name not in mod_parts and mod_name not in imported_names, (
                            f"production file {py_file.relative_to(REPO_ROOT)} must not import {mod_name}"
                        )

    # Pure Stage B / Step 2 modules must remain stdlib-only (zero DB/server/network imports)
    for mod_name, path in (("decision_request_prototype", proto_path), ("approved_policy", policy_path)):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] in sys.stdlib_module_names, f"{mod_name}: non-stdlib {alias.name}"
            elif isinstance(node, ast.ImportFrom):
                assert node.level == 0, f"{mod_name}: relative import forbidden"
                assert node.module is not None
                assert node.module.split(".")[0] in sys.stdlib_module_names, f"{mod_name}: non-stdlib {node.module}"


def test_acceptance_locks_cannot_be_overridden_and_draft_scopes_cannot_pose_as_approved():
    # init=False prevents callers from constructing unlocked results
    with pytest.raises(TypeError):
        acceptance_preflight.FluidAcceptancePreflight(acceptance_enabled=True)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        approved_policy.PolicyEvaluationResult(acceptance_enabled=True)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        approved_policy_preflight.PolicyBoundPreflight(acceptance_enabled=True)  # type: ignore[call-arg]

    for cls in (
        acceptance_preflight.FluidAcceptancePreflight,
        approved_policy.PolicyEvaluationResult,
        approved_policy_preflight.PolicyBoundPreflight,
    ):
        assert cls.__dataclass_fields__["acceptance_enabled"].default is False
        assert cls.__dataclass_fields__["engineering_acceptance"].default == "not_evaluated"

    # Every draft preview scope is rejected by get_approved_policy
    for scope_spec in SCOPES:
        for version in (1, 2):
            with pytest.raises(approved_policy.ApprovedPolicyError):
                approved_policy.get_approved_policy(scope_spec.scope, version)
