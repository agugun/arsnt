"""Draft warning intent validation using actual synthetic Core review captures."""
from contextlib import closing
from dataclasses import replace

import pytest

from arsnt.core import db, qc_policy as qc
from arsnt.fluid import warning_intents as wi
from arsnt.fluid.review_inventory import FluidWorkspaceReview, read_workspace_fluid_review
from arsnt.validators.fluid_review_inventory import build_review_inventory
from tests.test_fluid_qc_contract import _notebook
from tests.test_fluid_qc_dataset import populate, version
from tests.test_fluid_lab_policy_preview import raw_for


@pytest.fixture
def captured(cfg):
    with closing(db.connect(cfg.database)) as con:
        vid = version(con)
        populate(con, vid)
        _, _, lab, _ = _notebook(con, cfg, vid, raw_for(vid))
    return read_workspace_fluid_review(cfg, vid, "review"), lab


def findings(review, outcome):
    return [(scope, f) for scope in review.inventory.scopes for f in scope.findings
            if f.assessment.outcome == outcome]


def intent(scope, f, reason="  Check justified in the synthetic engineering review.  "):
    return wi.WarningIntent(scope.scope, f.assessment.finding_sha256, reason, True)


def request(cfg, review, selections):
    inv = review.inventory
    return wi.read_warning_intents(cfg, inv.version_id, inv.review_id, inv.sha256, selections)


def test_exact_material_warning_batch_preserves_sources_and_justification(cfg, captured):
    review, _ = captured
    warnings = findings(review, "material_warning")
    assert len(warnings) >= 2
    assert len({scope.scope for scope, _ in warnings}) >= 2
    selections = tuple(intent(scope, f, f"  Synthetic justification {i}  ") for i, (scope, f) in enumerate(warnings))
    before_db = cfg.database.read_bytes()
    before = {p: p.read_bytes() for p in cfg.file_store.rglob("*") if p.is_file()}
    batch = request(cfg, review, selections)
    inv = review.inventory
    assert (batch.version_id, batch.review_id, batch.revision_sha256, batch.inventory_sha256) == (
        inv.version_id, inv.review_id, inv.revision_sha256, inv.sha256)
    assert len(batch.warnings) == len(selections)
    by_digest = {w.intent.finding_sha256: w for w in batch.warnings}
    for selection, (scope, f) in zip(selections, warnings):
        bound = by_digest[selection.finding_sha256]
        assert bound.intent == selection
        assert (bound.rule_id, bound.rule_version, bound.run_sha256, bound.snapshot_sha256, bound.evidence) == (
            f.rule.rule_id, f.rule.version, scope.run_sha256, scope.snapshot_sha256, f.evidence)
    assert request(cfg, review, selections[::-1]) == batch
    changed = (replace(selections[0], justification="Different justification"),) + selections[1:]
    assert request(cfg, review, changed).sha256 != batch.sha256
    assert cfg.database.read_bytes() == before_db
    assert {p: p.read_bytes() for p in cfg.file_store.rglob("*") if p.is_file()} == before
    # No actual acknowledgement or eligibility has been created, even if every
    # material warning was selected. Mandatory failures remain in the capture.
    after = read_workspace_fluid_review(cfg, inv.version_id, inv.review_id)
    assert after == review
    assert any(f.assessment.blocker == "mandatory_failed" for _, f in findings(after, "fail"))
    assert all(not f.assessment.acknowledged for _, f in findings(after, "material_warning"))


def test_empty_and_subset_are_drafts_not_acceptance(cfg, captured):
    review, _ = captured
    selections = tuple(intent(s, f) for s, f in findings(review, "material_warning"))
    assert not request(cfg, review, ()).warnings
    assert len(request(cfg, review, selections[:1]).warnings) == 1
    assert review.inventory.engineering_acceptance == "not_evaluated"


@pytest.mark.parametrize("change", ["blank", "false", "integer", "scope", "digest"])
def test_invalid_intent_refused(captured, change):
    review, _ = captured
    valid = intent(*findings(review, "material_warning")[0])
    kwargs = {"blank": {"justification": " \n"}, "false": {"confirmed": False},
              "integer": {"confirmed": 1}, "scope": {"scope": "not-a-scope"},
              "digest": {"finding_sha256": "not-a-digest"}}[change]
    with pytest.raises(qc.PolicyError):
        replace(valid, **kwargs)


def test_invalid_or_unrelated_intents_refuse_entire_selection(cfg, captured):
    review, _ = captured
    scope, f = findings(review, "material_warning")[0]
    valid = intent(scope, f)
    alternate_scope = next(s.scope for s in review.inventory.scopes if s.scope != scope.scope)
    invalid = [replace(valid, scope=alternate_scope, finding_sha256="a" * 64),
               replace(valid, scope=alternate_scope),
               replace(valid, finding_sha256="b" * 64)]
    # Reject attempts to acknowledge mandatory, advisory, pass, unavailable,
    # or N/A records even where their digest and scope are correct.
    for outcome in ("fail", "pass", "not_applicable", "advisory", "not_evaluated"):
        invalid.extend(intent(s, f) for s, f in findings(review, outcome))
    for bad in invalid:
        with pytest.raises(qc.PolicyError):
            request(cfg, review, (valid, bad))
    with pytest.raises(qc.PolicyError, match="duplicate"):
        request(cfg, review, (valid, valid))
    with pytest.raises(qc.PolicyError, match="tuple"):
        request(cfg, review, [valid])
    with pytest.raises(qc.PolicyError, match="selected scope"):
        request(cfg, review, (replace(valid, scope=alternate_scope),))
    assert len(request(cfg, review, (valid,)).warnings) == 1


@pytest.mark.parametrize("change", ["stored", "lab", "review_id"])
def test_stale_workspace_inventory_refuses(cfg, captured, change):
    review, lab = captured
    inv = review.inventory
    selections = (intent(*findings(review, "material_warning")[0]),)
    rid = inv.review_id
    if change == "stored":
        with closing(db.connect(cfg.database)) as con:
            con.execute("UPDATE pvtw SET bw=2 WHERE version_id=?", (inv.version_id,))
    elif change == "lab":
        lab.write_bytes(lab.read_bytes().replace(b"synthetic", b"changed"))
    else:
        rid = "different-review"
    with pytest.raises(qc.PolicyError, match="inventory changed"):
        wi.read_warning_intents(cfg, inv.version_id, rid, inv.sha256, selections)
    # A historical association check is not a freshness check.
    assert wi.bind_warning_intents(review, inv.sha256, selections).warnings


def test_partial_and_forged_capture_refused(captured):
    review, _ = captured
    inv = review.inventory
    partial = review.previews[:-1]
    inventory = build_review_inventory(inv.version_id, inv.review_id, inv.revision_sha256, partial)
    with pytest.raises(qc.PolicyError, match="complete fluid review"):
        wi.bind_warning_intents(FluidWorkspaceReview(inventory, partial), inventory.sha256, ())
    scope, f = findings(review, "fail")[0]
    forged = replace(f, assessment=replace(f.assessment, outcome="material_warning",
                                             blocker="material_warning_unacknowledged"))
    altered_scope = replace(scope, findings=tuple(forged if item == f else item for item in scope.findings))
    modified = replace(inv, scopes=tuple(altered_scope if s == scope else s for s in inv.scopes))
    with pytest.raises(qc.PolicyError, match="does not match"):
        wi.bind_warning_intents(FluidWorkspaceReview(modified, review.previews), modified.sha256,
                                (intent(altered_scope, forged),))
