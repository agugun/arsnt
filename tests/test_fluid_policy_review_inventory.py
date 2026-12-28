"""Developer review inventory must match the current draft producer.

This is a documentation freshness check, not a production policy gate.
"""
from collections import Counter

from tools import render_fluid_policy_review as review
from tests.test_fluid_review_store import capture  # noqa: F401


def test_inventory_is_current_and_deterministic():
    path = review.ROOT / "docs/design/fluid-policy-rule-inventory.md"
    assert path.read_text(encoding="utf-8") == review.render(), (
        "Fluid source rules changed; regenerate the candidate inventory and request engineering review"
    )
    assert review.render() == review.render()
    assert len(review.rows()) == 68
    assert Counter(r.severity for r in review.rows()) == {
        "mandatory": 54, "material": 9, "advisory": 5,
    }


def test_every_draft_definition_matches_actual_six_scope_capture(capture):
    captured, _ = capture
    definitions = {(r.scope, r.rule_id): r for r in review.rows()}
    seen = set()
    for preview in captured.previews:
        for spec in preview.snapshot.catalog.rules:
            key = (preview.snapshot.catalog.scope, spec.rule_id.split(".instance.", 1)[0])
            base = definitions[key]
            assert (spec.version, spec.severity, spec.na_reasons) == (
                base.version, base.severity, base.na,
            )
            seen.add(key)
    assert seen == set(definitions)
    assert captured.inventory.engineering_acceptance == "not_evaluated"


# D2 retains the observed legacy/source discrepancy but corrects the policy
# classification only when the independently captured population proves N/A.
from tests.test_fluid_qc_dataset import connection, insert, version  # noqa: E402,F401
from tests.test_fluid_curve_policy_preview import findings, instance, live  # noqa: E402
from arsnt.validators import fluid, fluid_curve_policy_preview  # noqa: E402


def test_review_policy_nonhighest_single_saturated_branch(connection):
    vid = version(connection)
    connection.execute("UPDATE fluid_model_versions SET phases='OIL',has_disgas=1 WHERE id=?", (vid,))
    insert(connection, vid, "density", pvtnum=1, oil=850, water=1020, gas=0.9)
    insert(connection, vid, "pvto", pvtnum=1, rs=10, pressure=100, bo=1.2, mu_o=1, is_saturated=1)
    live(connection, vid, 1, 20, 200)
    assert not [x for x in fluid.validate(connection, vid) if x["severity"] == "error"]
    p = fluid_curve_policy_preview.read_curve_preview(connection, vid, "D2-observed")
    branch = instance(p, "fluid.curve.pvto.undersaturated_bo", 1, 10)
    top = instance(p, "fluid.curve.pvto.highest_rs_rows", 1, 20)
    assert top.result == "pass"
    assert branch.result == "not_evaluated" and branch.applicability == "not_applicable"
    assert branch.rule_version == 2
    assert branch.reason == fluid_curve_policy_preview._SPARSE_REASON
    assert next(f for f in findings(p).findings if f.rule_id == branch.rule_id).blocker is None
