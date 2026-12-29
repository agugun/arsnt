"""Pinned policy binding to actual current receipts, not production approval."""
from contextlib import closing
from dataclasses import replace
import sqlite3

import pytest

from arsnt.core import qc_policy as qc
from arsnt.fluid import acceptance_preflight as preflight, approved_policy as policy
from arsnt.fluid import approved_policy_preflight as bound
from tests.test_fluid_locked_preflight import _files, _selection, _submitted, _unchanged


def test_policy_binding_from_single_exact_capture_and_complete_intents(cfg, monkeypatch):
    a = _selection(_submitted(cfg, "first", "manual"))
    b = _selection(_submitted(cfg, "second", "automatic"))
    before = cfg.database.read_bytes(), _files(cfg)
    orig = preflight._capture
    calls = []

    def capture(cfg, con, *args):
        assert con.in_transaction
        assert con.execute("PRAGMA query_only").fetchone()[0] == 1
        with closing(sqlite3.connect(cfg.database, timeout=0, isolation_level=None)) as competitor:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                competitor.execute("BEGIN IMMEDIATE")
        calls.append(con)
        return orig(cfg, con, *args)

    monkeypatch.setattr(preflight, "_capture", capture)
    results = preflight.read_locked_policy_batch(cfg, (b, a))
    assert len(calls) == 2 and calls[0] is calls[1]
    assert len(results) == 2
    for selection, result in zip((a, b), results):
        assert result.draft == preflight.read_locked_acceptance_batch(cfg, (selection,))[0]
        assert result == preflight.read_locked_policy_batch(cfg, (selection,))[0]
        assert result.expected_instance_count > 73  # actual multiple PVTO branches
        assert result.evaluation.policy_sha256 == policy.APPROVED_POLICY_V1_SHA256
        assert not result.evaluation.policy_satisfied
        assert not result.acceptance_enabled and result.engineering_acceptance == "not_evaluated"
        assert not result.draft.acceptance_enabled
        assert {"mandatory_failure", "route:immutable_source_not_captured"} <= {
            b.code for b in result.evaluation.blockers}
        assert {"approved_policy_unavailable", "complete_engineering_coverage_unverified",
                "human_authorization_required"} <= {b.code for b in result.draft.blockers}
        assert set(result.evaluation.acknowledged_material_warnings) == {
            i.finding_sha256 for i in selection.intents}
        assert all(not f.assessment.acknowledged for s in result.draft.inventory.scopes for f in s.findings)
    # Different exact reason produces a different integration identity even
    # when the policy's outcome is the same.
    changed = replace(a, intents=(replace(a.intents[0], justification="Different reason"),) + a.intents[1:])
    updated = preflight.read_locked_policy_batch(cfg, (changed,))[0]
    assert updated.evaluation == results[0].evaluation
    assert updated.binding_sha256 != results[0].binding_sha256
    _unchanged(cfg, before)


@pytest.mark.parametrize("change", ["missing_intent", "stale", "duplicate"])
def test_locked_policy_batch_refuses_entire_invalid_selection(cfg, change):
    a = _selection(_submitted(cfg, "first", "manual"))
    b = _selection(_submitted(cfg, "second", "automatic"))
    if change == "missing_intent":
        b = replace(b, intents=b.intents[:-1])
    elif change == "stale":
        b = replace(b, target=replace(b.target, submitted_at="different"))
    else:
        b = a
    before = cfg.database.read_bytes(), _files(cfg)
    with pytest.raises(qc.PolicyError):
        preflight.read_locked_policy_batch(cfg, (a, b))
    _unchanged(cfg, before)


def test_population_refuses_missing_scope_or_catalog_version(cfg):
    _, current, _, _ = _submitted(cfg, "first", "manual")
    approved = policy.get_approved_policy(policy.APPROVED_POLICY_ID, policy.APPROVED_POLICY_VERSION)
    expected, observations = bound._population(approved, current)
    assert len(expected) == len(observations)
    assert {x.key for x in expected} == {x.key for x in observations}
    assert len({(x.scope, x.base_rule_id) for x in expected}) == 73
    with pytest.raises(qc.PolicyError):
        bound._population(approved, replace(current, previews=current.previews[:-1]))
    first = current.previews[0]
    catalog = first.snapshot.catalog
    altered = replace(catalog, rules=(replace(catalog.rules[0], version=99),) + catalog.rules[1:])
    with pytest.raises(qc.PolicyError):
        bound._population(approved, replace(
            current, previews=(replace(first, snapshot=replace(first.snapshot, catalog=altered)),)
            + current.previews[1:]))


def test_policy_route_uses_typed_source_flags_and_closure_currentness():
    # Pure projection fixture only, not evidence that a parser or source
    # was verified. Real receipt/DB binding is exercised above.
    data = {
        "revision": {"origin": "imported", "unit_system": "FIELD", "model_type": "black_oil",
                     "phases": "OIL,GAS", "has_disgas": {"kind": "integer", "value": "1"},
                     "has_vapoil": {"kind": "integer", "value": "0"}},
        "tables": [{"table": "pvto", "row_count": 2}, {"table": "pvdg", "row_count": 2},
                   {"table": "density", "row_count": 1}, {"table": "pvtw", "row_count": 0}],
        "component_dependencies": {
            "immutable_source_closure": {"result": "captured", "external_drift": "matches_immutable_closure"},
            "source_integrity": {"result": "pass"},
            "import_source_observation": {"result": "matches_observation"},
        },
    }
    route = bound._route(data)
    assert route.has_disgas == 1 and route.has_vapoil == 0
    assert route.populated_tables == ("density", "pvdg", "pvto")
    assert route.immutable_source_captured
    data["component_dependencies"]["immutable_source_closure"]["external_drift"] = "external_drift_detected"
    assert not bound._route(data).immutable_source_captured
    data["revision"]["has_disgas"] = {"kind": "text", "value": "1"}
    assert bound._route(data).has_disgas == -1


def test_population_refuses_corrupt_finding_association(cfg):
    _, current, _, _ = _submitted(cfg, "first", "manual")
    approved = policy.get_approved_policy(policy.APPROVED_POLICY_ID, policy.APPROVED_POLICY_VERSION)
    scope = current.inventory.scopes[0]
    finding = scope.findings[0]
    wrong = replace(finding, assessment=replace(finding.assessment, finding_sha256="f"*64))
    altered = replace(scope, findings=(wrong,) + scope.findings[1:])
    inventory = replace(current.inventory, scopes=(altered,) + current.inventory.scopes[1:])
    with pytest.raises(qc.PolicyError, match="exact completed finding"):
        bound._population(approved, replace(current, inventory=inventory))
