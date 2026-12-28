"""Consolidated draft review inventory: source association, never acceptance."""
from dataclasses import FrozenInstanceError, replace
import json

import pytest

from arsnt.core import qc_policy as qc
from arsnt.core.qc_snapshot import PolicySnapshot
from arsnt.validators.fluid_policy_preview import FluidPolicyPreview, _bytes, _sha, read_preview
from arsnt.validators.fluid_curve_policy_preview import read_curve_preview
from arsnt.validators.fluid_region_depth_policy_preview import read_region_depth_preview
from arsnt.validators.fluid_review_inventory import SCOPES, build_review_inventory
from arsnt.validators.fluid_qc_dataset import read_fluid_qc_dataset
from tests.test_fluid_qc_dataset import connection, populate, version  # noqa: F401


@pytest.fixture
def captures(connection):
    vid = version(connection)
    populate(connection, vid)
    fingerprint = read_fluid_qc_dataset(connection, vid)["stored_source_fingerprint"]["sha256"]
    previews = tuple(reader(connection, vid, "review-1") for reader in
                     (read_preview, read_curve_preview, read_region_depth_preview))
    return vid, fingerprint, previews


def build(captures, previews=None):
    vid, fp, original = captures
    return build_review_inventory(vid, "review-1", fp, original if previews is None else previews)


def test_actual_sources_and_deterministic_inventory(connection, captures):
    changes = connection.total_changes
    inventory = build(captures)
    assert inventory == build(captures, captures[2][::-1])
    assert inventory.sha256 == build(captures, captures[2][::-1]).sha256
    assert connection.total_changes == changes and not connection.in_transaction
    assert [s.capture_state for s in inventory.scopes] == ["recorded"] * 3 + ["missing"] * 3
    assert inventory.engineering_acceptance == "not_evaluated"
    assert not hasattr(inventory, "eligible")
    assert all(not s.findings for s in inventory.scopes[3:])
    with pytest.raises(FrozenInstanceError):
        inventory.engineering_acceptance = "accepted"
    findings = [f.assessment for s in inventory.scopes for f in s.findings]
    assert any(f.blocker == "mandatory_failed" for f in findings)
    warnings = [f for f in findings if f.outcome == "material_warning"]
    assert len(warnings) >= 2
    assert len({f.finding_sha256 for f in warnings}) == len(warnings)
    assert all(not f.acknowledged and f.blocker == "material_warning_unacknowledged" for f in warnings)
    for scope, preview in zip(inventory.scopes, captures[2]):
        s = preview.snapshot
        direct = qc.evaluate(s.catalog, s.profile, s.run.identity, s.run)
        assert tuple(f.assessment for f in scope.findings) == direct.findings
        assert tuple(f.evidence for f in scope.findings) == tuple(o.evidence for o in s.run.observations)
        assert scope.evidence_sha256 == preview.evidence_sha256


def synthetic(vid, fp, spec):
    """Contract-only stand-ins for pending producers, not real engineering rules."""
    rule = qc.RuleSpec("synthetic.rule", 1, "diagnostic", "advisory",
                       "Synthetic check", "test", "Always recorded")
    catalog = qc.RuleCatalog(spec.scope, 1, spec.scope, (rule,))
    profile = qc.RuleProfile(spec.scope, 1, catalog.sha256, "test", "contract only")
    manifest = {"scope": spec.scope, "external_dependencies_evaluated": []}
    raw = _bytes({"schema": spec.schema, "revision": {"id": vid},
                  "stored_source_fingerprint": {"sha256": fp}, "dependencies": manifest,
                  "diagnostic": {"reason": "capture unavailable"}})
    identity = qc.RunIdentity("review-1", spec.scope, f"fluid:{vid}", fp,
                              _sha(_bytes(manifest)), profile.sha256)
    obs = qc.RuleObservation(identity.sha256, rule.rule_id, 1, "unknown", "complete",
                             "not_evaluated", "capture unavailable",
                             (qc.EvidenceRef(spec.source_prefix + str(vid), _sha(raw), "/diagnostic"),))
    return FluidPolicyPreview(PolicySnapshot(catalog, profile, qc.QCRun(identity, "complete", (obs,))),
                              raw, _sha(raw))


def test_all_scopes_recorded_is_not_acceptance(captures):
    vid, fp, original = captures
    inventory = build(captures, original + tuple(synthetic(vid, fp, s) for s in SCOPES[3:]))
    assert all(s.capture_state == "recorded" for s in inventory.scopes)
    assert inventory.engineering_acceptance == "not_evaluated"
    assert inventory.scopes[-1].findings[0].assessment.outcome == "not_evaluated"
    assert inventory.scopes[-1].findings[0].assessment.category == "diagnostic"
    assert inventory.sha256 != build(captures).sha256


def change_run(p, **kwargs):
    return replace(p, snapshot=replace(p.snapshot, run=replace(p.snapshot.run, **kwargs)))


def test_missing_and_incomplete_records(captures):
    p = captures[2][0]
    missing = change_run(p, observations=p.snapshot.run.observations[1:])
    incomplete = change_run(p, execution="running")
    for changed in (missing, incomplete):
        result = build(captures, (changed,))
        assert result.scopes[0].capture_state == "incomplete"
        assert result.sha256 != build(captures, (p,)).sha256
    assert build(captures, (missing,)).scopes[0].findings[0].assessment.blocker == "missing_rule_record"
    assert build(captures, (incomplete,)).scopes[0].run_blocker == "qc_run_not_complete"
    assert all(s.capture_state == "missing" for s in build(captures, ()).scopes)


@pytest.mark.parametrize("field,value", [("run_id", "other"), ("subject_id", "fluid:9999"),
                                            ("revision_sha256", "0" * 64), ("scope", "other")])
def test_wrong_identity(captures, field, value):
    p = captures[2][0]
    altered = change_run(p, identity=replace(p.snapshot.run.identity, **{field: value}))
    with pytest.raises(qc.PolicyError):
        build(captures, (altered,))


def test_duplicate_scope(captures):
    p = captures[2][0]
    with pytest.raises(qc.PolicyError, match="duplicate"):
        build(captures, (p, p))


@pytest.mark.parametrize("field", ["schema", "revision", "stored_source_fingerprint", "dependencies"])
def test_rehashed_wrong_evidence(captures, field):
    p = captures[2][0]
    doc = json.loads(p.evidence_bytes)
    doc[field] = {"id": 9999, "sha256": "0" * 64, "scope": "other"}
    raw = _bytes(doc)
    with pytest.raises(qc.PolicyError):
        build(captures, (replace(p, evidence_bytes=raw, evidence_sha256=_sha(raw)),))


def test_digest_and_noncanonical_evidence(captures):
    p = captures[2][0]
    raw = p.evidence_bytes + b" "
    for altered in (replace(p, evidence_bytes=raw),
                    replace(p, evidence_bytes=raw, evidence_sha256=_sha(raw))):
        with pytest.raises(qc.PolicyError):
            build(captures, (altered,))


@pytest.mark.parametrize("field,value", [("source", "other"), ("sha256", "0" * 64),
    ("anchor", "/outcomes/99999"), ("anchor", "/outcomes/-1"), ("anchor", "/outcomes/00"),
    ("anchor", "/bad~2"), ("anchor", "outcomes")])
def test_invalid_evidence_reference(captures, field, value):
    p = captures[2][0]
    obs = p.snapshot.run.observations[0]
    altered = replace(obs, evidence=(replace(obs.evidence[0], **{field: value}),))
    with pytest.raises(qc.PolicyError):
        build(captures, (change_run(p, observations=(altered,) + p.snapshot.run.observations[1:]),))


def test_wrong_profile(captures):
    p = captures[2][0]
    profile = replace(p.snapshot.profile, rationale="different")
    with pytest.raises(qc.PolicyError):
        build(captures, (replace(p, snapshot=replace(p.snapshot, profile=profile)),))


def test_changed_stored_source_rejected(connection, captures):
    vid, fp, original = captures
    connection.execute("UPDATE fluid_model_versions SET has_disgas=1-has_disgas WHERE id=?", (vid,))
    changed = read_preview(connection, vid, "review-1")
    assert changed.snapshot.run.identity.revision_sha256 != fp
    with pytest.raises(qc.PolicyError, match="revision"):
        build(captures, (changed,) + original[1:])


def test_wrong_catalog(captures):
    p = captures[2][0]
    catalog = replace(p.snapshot.catalog, version=p.snapshot.catalog.version + 1)
    with pytest.raises(qc.PolicyError):
        build(captures, (replace(p, snapshot=replace(p.snapshot, catalog=catalog)),))
