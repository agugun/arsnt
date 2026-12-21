"""Synthetic policy/evidence fixtures only: no production classification or threshold (#451)."""
from dataclasses import FrozenInstanceError, replace

import pytest

from arsnt.core import qc_policy as qc


def rule(rule_id, severity, *, category="physical", configurable=False, na_reasons=()):
    return qc.RuleSpec(rule_id, 1, category, severity, f"Synthetic {rule_id}", "fixture only",
                       "explicit applicability from fixture", na_reasons, configurable)


@pytest.fixture
def context():
    catalog = qc.RuleCatalog("synthetic", 1, "fluid.fixture", (
        rule("required", "mandatory", na_reasons=("phase_absent",)),
        rule("comparison", "material", category="engineering_comparison", configurable=True),
        rule("diagnostic", "advisory", category="diagnostic"),
    ))
    profile = qc.RuleProfile("synthetic.profile", 1, catalog.sha256, "fixture author", "test only")
    identity = qc.RunIdentity("run-1", catalog.scope, "fluid:3", "a" * 64, "b" * 64, profile.sha256)
    return catalog, profile, identity


def obs(identity, rule_id, result="pass", *, applicability="applicable", execution="complete",
        reason="", evidence=None, version=1):
    if evidence is None:
        evidence = (qc.EvidenceRef(f"source:{rule_id}", "c" * 64, "row:1"),)
    return qc.RuleObservation(identity.sha256, rule_id, version, applicability, execution, result, reason, evidence)


def run(identity, *, execution="complete", required=None, comparison=None, diagnostic=None):
    return qc.QCRun(identity, execution, (
        required if required is not None else obs(identity, "required"),
        comparison if comparison is not None else obs(identity, "comparison"),
        diagnostic if diagnostic is not None else obs(identity, "diagnostic"),
    ))


def by_rule(result, name):
    return next(f for f in result.findings if f.rule_id == name)


def test_catalog_profile_and_result_identity_are_deterministic(context):
    catalog, profile, identity = context
    reversed_catalog = replace(catalog, rules=catalog.rules[::-1])
    assert reversed_catalog.sha256 == catalog.sha256
    assert replace(catalog, version=2).sha256 != catalog.sha256
    assert replace(profile, version=2).sha256 != profile.sha256
    assert replace(identity, dependencies_sha256="e" * 64).sha256 != identity.sha256
    assert replace(identity, revision_sha256="e" * 64).sha256 != identity.sha256
    assert replace(identity, run_id="run-2").sha256 != identity.sha256
    original = run(identity)
    result = qc.evaluate(catalog, profile, identity, original)
    assert result.eligible and result.run_execution == "complete"
    assert all(f.outcome == "pass" for f in result.findings)
    assert qc.evaluate(catalog, profile, identity, replace(original, observations=original.observations[::-1])) == result
    changed = run(identity, diagnostic=obs(identity, "diagnostic", "fail"))
    assert changed.identity.sha256 == original.identity.sha256
    assert changed.sha256 != original.sha256
    assert qc.evaluate(catalog, profile, identity, changed).snapshot_sha256 == changed.sha256
    assert result.snapshot_sha256 == original.sha256


def test_frozen_records_and_evidence_normalization(context):
    catalog, _, identity = context
    with pytest.raises(FrozenInstanceError):
        catalog.version = 2
    with pytest.raises(qc.PolicyError, match="tuple"):
        replace(catalog, rules=list(catalog.rules))
    a = qc.EvidenceRef("source", "c" * 64, "row:1")
    b = qc.EvidenceRef("source", "c" * 64, "row:2")
    o = obs(identity, "required", evidence=(a, b))
    assert replace(o, evidence=(b, a)).sha256 == o.sha256
    assert replace(o, evidence=(a,)).sha256 != o.sha256
    with pytest.raises(qc.PolicyError, match="duplicate evidence"):
        replace(o, evidence=(a, replace(a, sha256="d" * 64)))
    with pytest.raises(qc.PolicyError, match="lowercase SHA-256"):
        replace(a, sha256="not-a-digest")


def test_no_empty_or_duplicate_catalog(context):
    catalog, _, _ = context
    with pytest.raises(qc.PolicyError, match="enumerate"):
        replace(catalog, rules=())
    with pytest.raises(qc.PolicyError, match="duplicate rule ID"):
        replace(catalog, rules=(catalog.rules[0], replace(catalog.rules[0], version=2)))


def test_profile_cannot_relax_mandatory_or_unconfigurable(context):
    catalog, profile, _ = context
    with pytest.raises(qc.PolicyError, match="mandatory"):
        rule("illegal", "mandatory", configurable=True)
    for target in ("required", "diagnostic"):
        altered = replace(profile, overrides=(qc.MaterialityOverride(target, "advisory", "fixture"),))
        with pytest.raises(qc.PolicyError, match="does not permit"):
            qc.effective_severities(catalog, altered)
    with pytest.raises(qc.PolicyError, match="unknown profile rule"):
        qc.effective_severities(catalog, replace(profile, overrides=(
            qc.MaterialityOverride("unknown", "advisory", "fixture"),)))
    with pytest.raises(qc.PolicyError, match="exact catalog"):
        qc.effective_severities(replace(catalog, version=2), profile)
    with pytest.raises(qc.PolicyError, match="nonblank"):
        qc.MaterialityOverride("comparison", "advisory", " ")
    with pytest.raises(qc.PolicyError, match="invalid override"):
        qc.MaterialityOverride("comparison", "mandatory", "fixture")


def test_authorized_configurable_materiality_changes_profile_and_run(context):
    catalog, profile, identity = context
    altered = replace(profile, version=2, overrides=(qc.MaterialityOverride("comparison", "advisory", "test only"),))
    assert altered.sha256 != profile.sha256
    assert qc.effective_severities(catalog, altered)["comparison"] == "advisory"
    with pytest.raises(qc.PolicyError, match="scope/profile"):
        qc.evaluate(catalog, altered, identity, run(identity))
    newer = replace(identity, profile_sha256=altered.sha256)
    result = qc.evaluate(catalog, altered, newer, run(newer, comparison=obs(newer, "comparison", "fail")))
    assert result.eligible and by_rule(result, "comparison").outcome == "advisory"


def test_mandatory_failure_cannot_be_acknowledged(context):
    catalog, profile, identity = context
    failed = obs(identity, "required", "fail")
    r = run(identity, required=failed)
    result = qc.evaluate(catalog, profile, identity, r)
    assert not result.eligible and by_rule(result, "required").blocker == "mandatory_failed"
    with pytest.raises(qc.PolicyError, match="not refer to a material warning"):
        qc.evaluate(catalog, profile, identity, r,
                    (qc.WarningAcknowledgment(failed.sha256, "engineer", "cannot override", True),))


@pytest.mark.parametrize("execution", ["pending", "running", "interrupted", "error", "complete"])
def test_mandatory_unavailable_or_unfinished_never_eligible(context, execution):
    catalog, profile, identity = context
    required = obs(identity, "required", "not_evaluated", execution=execution,
                   reason="fixture lacks evidence", evidence=())
    overall = execution if execution in ("pending", "running") else "complete"
    result = qc.evaluate(catalog, profile, identity, run(identity, execution=overall, required=required))
    f = by_rule(result, "required")
    assert not result.eligible and f.blocker == "mandatory_not_evaluated"
    assert f.execution == execution and f.applicability == "applicable"


@pytest.mark.parametrize("execution", ["pending", "running", "interrupted", "error"])
def test_global_incomplete_run_does_not_get_eligibility(context, execution):
    catalog, profile, identity = context
    result = qc.evaluate(catalog, profile, identity, run(identity, execution=execution))
    assert not result.eligible and result.run_blocker == "qc_run_not_complete"


def test_complete_run_cannot_contain_pending_observation(context):
    catalog, profile, identity = context
    pending = obs(identity, "comparison", "not_evaluated", execution="pending", reason="waiting", evidence=())
    with pytest.raises(qc.PolicyError, match="unfinished observation"):
        qc.evaluate(catalog, profile, identity, run(identity, comparison=pending))


def test_legitimate_na_separate_from_pass(context):
    catalog, profile, identity = context
    required = obs(identity, "required", "not_evaluated", applicability="not_applicable", reason="phase_absent")
    result = qc.evaluate(catalog, profile, identity, run(identity, required=required))
    assert result.eligible and by_rule(result, "required").outcome == "not_applicable"
    assert by_rule(result, "required").result == "not_evaluated"
    unknown = replace(required, reason="invented")
    with pytest.raises(qc.PolicyError, match="undeclared N/A"):
        qc.evaluate(catalog, profile, identity, run(identity, required=unknown))
    with pytest.raises(qc.PolicyError, match="applicability determination and evidence"):
        replace(required, evidence=())
    with pytest.raises(qc.PolicyError, match="must be applicable"):
        replace(required, result="pass")


def test_unknown_applicability_and_optional_missing_data(context):
    catalog, profile, identity = context
    optional = obs(identity, "comparison", "not_evaluated", applicability="unknown",
                   reason="optional lab input unavailable", evidence=())
    result = qc.evaluate(catalog, profile, identity, run(identity, comparison=optional))
    assert result.eligible and by_rule(result, "comparison").outcome == "not_evaluated"
    mandatory = replace(optional, rule_id="required")
    result = qc.evaluate(catalog, profile, identity, run(identity, required=mandatory, comparison=optional))
    assert not result.eligible and by_rule(result, "required").blocker == "mandatory_not_evaluated"
    with pytest.raises(qc.PolicyError, match="nonblank"):
        replace(optional, reason="")


@pytest.mark.parametrize("absent", ["required", "comparison", "diagnostic"])
def test_missing_rule_record_is_never_silent(context, absent):
    catalog, profile, identity = context
    incomplete = qc.QCRun(identity, "complete", tuple(o for o in run(identity).observations if o.rule_id != absent))
    result = qc.evaluate(catalog, profile, identity, incomplete)
    assert not result.eligible
    f = by_rule(result, absent)
    assert f.blocker == "missing_rule_record" and f.finding_sha256 is None and f.execution is None


def test_ack_required_for_material_but_not_advisory(context):
    catalog, profile, identity = context
    warning = obs(identity, "comparison", "fail", reason="synthetic mismatch")
    advisory = obs(identity, "diagnostic", "fail", reason="synthetic diagnostic")
    r = run(identity, comparison=warning, diagnostic=advisory)
    result = qc.evaluate(catalog, profile, identity, r)
    assert not result.eligible
    assert by_rule(result, "comparison").blocker == "material_warning_unacknowledged"
    assert by_rule(result, "diagnostic").outcome == "advisory"
    assert by_rule(result, "diagnostic").blocker is None
    ack = qc.WarningAcknowledgment(warning.sha256, "engineer (fixture)", "reviewed evidence", True)
    result = qc.evaluate(catalog, profile, identity, r, (ack,))
    assert result.eligible and by_rule(result, "comparison").acknowledged
    assert by_rule(result, "comparison").acknowledgment_sha256 == ack.sha256
    assert replace(ack, justification="another explanation").sha256 != ack.sha256
    with pytest.raises(qc.PolicyError, match="duplicate warning acknowledgment"):
        qc.evaluate(catalog, profile, identity, r, (ack, ack))
    with pytest.raises(qc.PolicyError, match="not refer"):
        qc.evaluate(catalog, profile, identity, r, (replace(ack, finding_sha256=advisory.sha256),))
    with pytest.raises(qc.PolicyError, match="nonblank"):
        replace(ack, justification=" ")
    with pytest.raises(qc.PolicyError, match="explicit"):
        replace(ack, acknowledged=False)


@pytest.mark.parametrize("field,new", [("source", "different source"), ("sha256", "d" * 64), ("anchor", "row:2")])
def test_changed_warning_evidence_refuses_old_ack(context, field, new):
    catalog, profile, identity = context
    warning = obs(identity, "comparison", "fail")
    ack = qc.WarningAcknowledgment(warning.sha256, "fixture", "reviewed", True)
    changed = replace(warning, evidence=(replace(warning.evidence[0], **{field: new}),))
    assert changed.sha256 != warning.sha256
    with pytest.raises(qc.PolicyError, match="stale"):
        qc.evaluate(catalog, profile, identity, run(identity, comparison=changed), (ack,))


@pytest.mark.parametrize("change", [
    {"revision_sha256": "d" * 64}, {"dependencies_sha256": "d" * 64}, {"run_id": "run-2"},
    {"subject_id": "fluid:4"}, {"scope": "geo.fixture"},
])
def test_stale_expected_identity_refused(context, change):
    catalog, profile, identity = context
    with pytest.raises(qc.PolicyError, match="stale|scope/profile"):
        qc.evaluate(catalog, profile, replace(identity, **change), run(identity))


def test_new_run_cannot_reuse_ack_from_old_run(context):
    catalog, profile, identity = context
    warning = obs(identity, "comparison", "fail")
    ack = qc.WarningAcknowledgment(warning.sha256, "fixture", "reviewed", True)
    new = replace(identity, run_id="run-2")
    with pytest.raises(qc.PolicyError, match="stale"):
        qc.evaluate(catalog, profile, new, run(new, comparison=obs(new, "comparison", "fail")), (ack,))


@pytest.mark.parametrize("change", [{"rule_id": "extraneous"}, {"rule_version": 99}, {"run_sha256": "d" * 64}])
def test_invalid_observation_identity_refused(context, change):
    catalog, profile, identity = context
    wrong = replace(obs(identity, "required"), **change)
    with pytest.raises(qc.PolicyError, match="unknown or stale observation"):
        qc.evaluate(catalog, profile, identity, run(identity, required=wrong))


def test_duplicate_observation_and_missing_evidence_refused(context):
    _, _, identity = context
    observation = obs(identity, "required")
    with pytest.raises(qc.PolicyError, match="duplicate observed rule"):
        qc.QCRun(identity, "complete", (observation, observation))
    with pytest.raises(qc.PolicyError, match="needs evidence"):
        replace(observation, evidence=())
    with pytest.raises(qc.PolicyError, match="applicable and complete"):
        replace(observation, execution="error")


def test_conflicting_content_for_same_source_refused(context):
    catalog, profile, identity = context
    a = qc.EvidenceRef("shared-source", "c" * 64, "row:1")
    b = qc.EvidenceRef("shared-source", "d" * 64, "row:2")
    with pytest.raises(qc.PolicyError, match="conflicting content"):
        qc.evaluate(catalog, profile, identity,
                    run(identity, required=obs(identity, "required", evidence=(a,)),
                        comparison=obs(identity, "comparison", evidence=(b,))))


def test_new_profile_cannot_reuse_warning_ack_from_old_profile(context):
    catalog, profile, identity = context
    warning = obs(identity, "comparison", "fail")
    ack = qc.WarningAcknowledgment(warning.sha256, "fixture", "reviewed", True)
    updated = replace(profile, version=2)  # same configured severity, different exact policy identity
    new = replace(identity, profile_sha256=updated.sha256)
    with pytest.raises(qc.PolicyError, match="stale"):
        qc.evaluate(catalog, updated, new, run(new, comparison=obs(new, "comparison", "fail")), (ack,))
