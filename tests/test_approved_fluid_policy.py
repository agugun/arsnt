"""Tests for the Core-pinned approved fluid policy artifact and pure evaluator (#667)."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace

import pytest

from arsnt.fluid import acceptance_preflight
from arsnt.fluid.approved_policy import (
    APPROVED_FLUID_POLICY_V1,
    APPROVED_POLICY_ID,
    APPROVED_POLICY_V1_SHA256,
    APPROVED_POLICY_VERSION,
    ApprovedFluidPolicy,
    ApprovedPolicyError,
    ExpectedRuleInstance,
    MaterialWarningAck,
    ObservedRuleEvaluation,
    RouteContext,
    evaluate_approved_fluid_policy,
    get_approved_policy,
)
from tools import render_fluid_policy_review as review_inventory


def _sha(ch: str) -> str:
    return ch * 64


def _valid_route(**overrides) -> RouteContext:
    base = dict(
        origin="imported",
        unit_system="METRIC",
        model_type="black_oil",
        phases=("OIL", "WATER", "GAS"),
        has_disgas=1,
        has_vapoil=0,
        populated_tables=("pvto", "pvdg", "pvtw", "density"),
        immutable_source_captured=True,
    )
    base.update(overrides)
    return RouteContext(**base)


def _baseline_case():
    policy = get_approved_policy(
        APPROVED_POLICY_ID,
        APPROVED_POLICY_VERSION,
        expected_sha256=APPROVED_POLICY_V1_SHA256,
    )
    expected = (
        ExpectedRuleInstance("fluid.stored_presence_numeric.preview", "fluid.table_presence.pvto", "rev"),
        ExpectedRuleInstance("fluid.stored_curves.preview", "fluid.curve.pvto.undersaturated_bo", "r1:b1"),
        ExpectedRuleInstance("fluid.stored_curves.preview", "fluid.curve.pvto.undersaturated_mu", "r1:b2"),
        ExpectedRuleInstance("fluid.stored_plausibility.preview", "fluid.plausibility.density.oil", "r1"),
        ExpectedRuleInstance("fluid.captured_lab_fit_diagnostic.preview", "fluid.lab_match.dl.bo", "rev"),
    )
    observations = (
        ObservedRuleEvaluation(
            "fluid.stored_presence_numeric.preview",
            "fluid.table_presence.pvto",
            "rev",
            rule_version=1,
            applicability="applicable",
            result="pass",
            finding_sha256=_sha("1"),
            evidence_sha256s=(_sha("a"),),
        ),
        ObservedRuleEvaluation(
            "fluid.stored_curves.preview",
            "fluid.curve.pvto.undersaturated_bo",
            "r1:b1",
            rule_version=2,
            applicability="not_applicable",
            na_reason="no_undersaturated_interval_in_valid_nonhighest_branch",
            result="not_evaluated",
            finding_sha256=_sha("2"),
        ),
        ObservedRuleEvaluation(
            "fluid.stored_curves.preview",
            "fluid.curve.pvto.undersaturated_mu",
            "r1:b2",
            rule_version=2,
            applicability="applicable",
            result="fail",
            finding_sha256=_sha("3"),
            evidence_sha256s=(_sha("b"),),
        ),
        ObservedRuleEvaluation(
            "fluid.stored_plausibility.preview",
            "fluid.plausibility.density.oil",
            "r1",
            rule_version=1,
            applicability="applicable",
            result="pass",
            finding_sha256=_sha("4"),
            evidence_sha256s=(_sha("c"),),
        ),
        ObservedRuleEvaluation(
            "fluid.captured_lab_fit_diagnostic.preview",
            "fluid.lab_match.dl.bo",
            "rev",
            rule_version=1,
            applicability="applicable",
            result="fail",
            finding_sha256=_sha("5"),
            evidence_sha256s=(_sha("d"),),
        ),
    )
    acks = (
        MaterialWarningAck(
            "fluid.stored_curves.preview",
            "fluid.curve.pvto.undersaturated_mu",
            "r1:b2",
            finding_sha256=_sha("3"),
            justification="Verified undersaturated viscosity trend against PVT table.",
            acknowledged=True,
        ),
    )
    return policy, _valid_route(), expected, observations, acks


# ---------------------------------------------------------------------------
# 1. Core-pinned approved policy artifact & tamper resistance
# ---------------------------------------------------------------------------

def test_approved_policy_matches_73_rule_inventory_and_p2_p3_decisions():
    policy = get_approved_policy(
        APPROVED_POLICY_ID,
        APPROVED_POLICY_VERSION,
        expected_sha256=APPROVED_POLICY_V1_SHA256,
    )
    assert policy.sha256 == APPROVED_POLICY_V1_SHA256
    assert len(policy.rules) == 73
    assert Counter(r.severity for r in policy.rules) == {
        "mandatory": 59,
        "material": 9,
        "advisory": 5,
    }

    # Exact 1-to-1 match with source-derived inventory rows
    inv_rows = review_inventory.rows()
    assert len(inv_rows) == len(policy.rules)
    for inv, approved in zip(inv_rows, policy.rules):
        assert (approved.scope, approved.rule_id, approved.version, approved.severity, approved.na_reasons) == (
            inv.scope,
            inv.rule_id,
            inv.version,
            inv.severity,
            inv.na,
        )

    # Exact 9 material IDs from #650 P2
    material_ids = {r.rule_id for r in policy.rules if r.severity == "material"}
    assert material_ids == {
        "fluid.curve.pvto.undersaturated_mu",
        "fluid.curve.pvdo.viscosity_increasing",
        "fluid.curve.pvdg.viscosity_increasing",
        "fluid.depth.rsvd_range",
        "fluid.plausibility.pvtw.bw",
        "fluid.plausibility.pvtw.mu_w",
        "fluid.plausibility.density.oil",
        "fluid.plausibility.density.water",
        "fluid.plausibility.density.gas",
    }

    # P3 D4 lab dispositions recorded and lab route kept disabled
    assert policy.d4_lab_dispositions["lab_route_enabled"] is False
    assert policy.d4_lab_dispositions["checks"] == {
        "psat": "mandatory",
        "bo": "material",
        "rs": "material",
        "gor": "material",
        "bo_fb": "material",
        "mu_o": "material",
    }


def test_draft_unknown_and_tampered_policies_fail_closed():
    with pytest.raises(ApprovedPolicyError, match="unapproved or unknown"):
        get_approved_policy("fluid.stored_presence_numeric.preview", 2)

    with pytest.raises(ApprovedPolicyError, match="unapproved or unknown"):
        get_approved_policy(APPROVED_POLICY_ID, 2)

    with pytest.raises(ApprovedPolicyError, match="expected_sha256"):
        get_approved_policy(APPROVED_POLICY_ID, 1, expected_sha256=_sha("0"))

    # Forged policy trying to downgrade a mandatory rule to advisory
    forged_rules = list(APPROVED_FLUID_POLICY_V1.rules)
    forged_rules[0] = replace(forged_rules[0], severity="advisory")
    forged = ApprovedFluidPolicy(
        schema=APPROVED_FLUID_POLICY_V1.schema,
        policy_id=APPROVED_POLICY_ID,
        version=APPROVED_POLICY_VERSION,
        owner_decision_ref=APPROVED_FLUID_POLICY_V1.owner_decision_ref,
        route_profile=APPROVED_FLUID_POLICY_V1.route_profile,
        d4_lab_dispositions=APPROVED_FLUID_POLICY_V1.d4_lab_dispositions,
        rules=tuple(forged_rules),
    )
    assert forged.sha256 != APPROVED_POLICY_V1_SHA256
    _, route, expected, observations, acks = _baseline_case()
    with pytest.raises(ApprovedPolicyError, match="Core-pinned approved digest"):
        evaluate_approved_fluid_policy(forged, route, expected, observations, acks)


# ---------------------------------------------------------------------------
# 2. Pure evaluator: baseline pass, mandatory, material, advisory, N/A
# ---------------------------------------------------------------------------

def test_pure_evaluator_baseline_pass_is_deterministic_and_stays_locked():
    policy, route, expected, observations, acks = _baseline_case()
    r1 = evaluate_approved_fluid_policy(policy, route, expected, observations, acks)
    r2 = evaluate_approved_fluid_policy(policy, route, expected, observations, acks)
    assert r1 == r2
    assert r1.policy_satisfied is True
    assert r1.blockers == ()
    assert r1.acknowledged_material_warnings == (_sha("3"),)
    assert r1.advisory_findings == (_sha("5"),)
    # Pure policy satisfaction NEVER unlocks acceptance
    assert r1.acceptance_enabled is False
    assert r1.engineering_acceptance == "not_evaluated"
    assert acceptance_preflight.FluidAcceptancePreflight.__dataclass_fields__["acceptance_enabled"].default is False


def test_mandatory_failure_blocks_and_cannot_be_waived_by_ack_or_advisory():
    policy, route, expected, observations, acks = _baseline_case()
    failed_obs = (replace(observations[0], result="fail"), *observations[1:])
    waive_attempt = (
        *acks,
        MaterialWarningAck(
            "fluid.stored_presence_numeric.preview",
            "fluid.table_presence.pvto",
            "rev",
            finding_sha256=_sha("1"),
            justification="Attempt to waive mandatory check.",
            acknowledged=True,
        ),
    )
    res = evaluate_approved_fluid_policy(policy, route, expected, failed_obs, waive_attempt)
    codes = {b.code for b in res.blockers}
    assert res.policy_satisfied is False
    assert "mandatory_failure" in codes
    assert "unexpected_acknowledgment" in codes


def test_material_warning_acknowledgment_and_coverage_rules():
    policy, route, expected, observations, acks = _baseline_case()

    # Missing acknowledgment
    res_missing = evaluate_approved_fluid_policy(policy, route, expected, observations, ())
    assert res_missing.policy_satisfied is False
    assert {b.code for b in res_missing.blockers} == {"material_warning_unacknowledged"}

    # Mismatched finding_sha256
    bad_hash_ack = (replace(acks[0], finding_sha256=_sha("f")),)
    res_hash = evaluate_approved_fluid_policy(policy, route, expected, observations, bad_hash_ack)
    assert {b.code for b in res_hash.blockers} == {"acknowledgment_finding_mismatch"}

    # Blank justification or acknowledged=False
    blank_ack = (replace(acks[0], justification="   "),)
    res_blank = evaluate_approved_fluid_policy(policy, route, expected, observations, blank_ack)
    assert {b.code for b in res_blank.blockers} == {"invalid_acknowledgment"}

    unconfirmed_ack = (replace(acks[0], acknowledged=False),)
    res_unconf = evaluate_approved_fluid_policy(policy, route, expected, observations, unconfirmed_ack)
    assert {b.code for b in res_unconf.blockers} == {"invalid_acknowledgment"}

    # Material not_evaluated is a coverage blocker, NOT acknowledgeable
    not_eval_obs = (*observations[:2], replace(observations[2], result="not_evaluated"), *observations[3:])
    res_ne = evaluate_approved_fluid_policy(policy, route, expected, not_eval_obs, acks)
    assert {"material_not_evaluated", "unexpected_acknowledgment"} <= {b.code for b in res_ne.blockers}

    # Unknown applicability on material rule blocks
    unk_obs = (*observations[:2], replace(observations[2], applicability="unknown", result="not_evaluated"), *observations[3:])
    res_unk = evaluate_approved_fluid_policy(policy, route, expected, unk_obs, acks)
    assert {"unknown_applicability", "unexpected_acknowledgment"} <= {b.code for b in res_unk.blockers}

    # Duplicate acknowledgment blocked
    res_dup = evaluate_approved_fluid_policy(policy, route, expected, observations, (acks[0], acks[0]))
    assert "duplicate_acknowledgment" in {b.code for b in res_dup.blockers}


def test_invalid_na_reasons_and_inconsistent_na_results_block():
    policy, route, expected, observations, acks = _baseline_case()

    # Unapproved N/A reason
    bad_na = (observations[0], replace(observations[1], na_reason="invented_reason"), *observations[2:])
    res = evaluate_approved_fluid_policy(policy, route, expected, bad_na, acks)
    assert "invalid_na_reason" in {b.code for b in res.blockers}

    # N/A with result="pass" is inconsistent
    bad_na_res = (observations[0], replace(observations[1], result="pass"), *observations[2:])
    res2 = evaluate_approved_fluid_policy(policy, route, expected, bad_na_res, acks)
    assert "inconsistent_na_result" in {b.code for b in res2.blockers}


def test_missing_extra_duplicate_version_mismatch_and_evidence_tampering_block():
    policy, route, expected, observations, acks = _baseline_case()

    # Missing instance
    res_missing = evaluate_approved_fluid_policy(policy, route, expected, observations[1:], acks)
    assert "missing_instance" in {b.code for b in res_missing.blockers}

    # Extra instance
    extra_obs = (
        *observations,
        ObservedRuleEvaluation(
            "fluid.stored_presence_numeric.preview",
            "fluid.table_presence.density",
            "extra",
            rule_version=1,
            applicability="applicable",
            result="pass",
            finding_sha256=_sha("9"),
            evidence_sha256s=(_sha("e"),),
        ),
    )
    res_extra = evaluate_approved_fluid_policy(policy, route, expected, extra_obs, acks)
    assert "extra_instance" in {b.code for b in res_extra.blockers}

    # Duplicate observed instance
    res_dup = evaluate_approved_fluid_policy(policy, route, expected, (*observations, observations[0]), acks)
    assert "duplicate_observed_instance" in {b.code for b in res_dup.blockers}

    # Rule version mismatch (v1 instead of v2 on undersaturated_bo)
    wrong_ver = (observations[0], replace(observations[1], rule_version=1), *observations[2:])
    res_ver = evaluate_approved_fluid_policy(policy, route, expected, wrong_ver, acks)
    assert "rule_version_mismatch" in {b.code for b in res_ver.blockers}

    # Missing evidence SHA-256 on applicable pass/fail
    no_ev = (replace(observations[0], evidence_sha256s=()), *observations[1:])
    res_ev = evaluate_approved_fluid_policy(policy, route, expected, no_ev, acks)
    assert "missing_or_invalid_evidence" in {b.code for b in res_ev.blockers}


@pytest.mark.parametrize(
    "route_overrides,expected_blocker",
    [
        ({"origin": "built"}, "route:origin_not_approved"),
        ({"unit_system": "LAB"}, "route:unsupported_unit_system"),
        ({"has_disgas": 0}, "route:disgas_not_enabled"),
        ({"has_vapoil": 1}, "route:vapoil_not_supported"),
        ({"populated_tables": ("pvto", "pvdo", "pvdg", "pvtw", "density")}, "route:forbidden_table_populated"),
        ({"phases": ("OIL", "GAS"), "populated_tables": ("pvto", "pvdg", "pvtw", "density")}, "route:undeclared_phase_table_populated"),
        ({"phases": ("OIL", "WATER", "GAS"), "populated_tables": ("pvto", "pvdg", "density")}, "route:missing_required_table"),
        ({"immutable_source_captured": False}, "route:immutable_source_not_captured"),
    ],
)
def test_out_of_profile_routes_block(route_overrides, expected_blocker):
    policy, _, expected, observations, acks = _baseline_case()
    res = evaluate_approved_fluid_policy(policy, _valid_route(**route_overrides), expected, observations, acks)
    assert res.policy_satisfied is False
    assert expected_blocker in {b.code for b in res.blockers}
