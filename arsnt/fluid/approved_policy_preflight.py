"""Internal binding of the pinned fluid policy to an exact Core review.

Inputs are the single capture from acceptance_preflight's serialized diagnostic,
not a public transport, authority proof, or persisted engineering decision.
"""
from dataclasses import asdict, dataclass, field
import hashlib
import json
import re

from ..core import qc_policy as qc
from . import approved_policy as policy, acceptance_preflight as preflight


@dataclass(frozen=True)
class PolicyBoundPreflight:
    draft: preflight.FluidAcceptancePreflight
    evaluation: policy.PolicyEvaluationResult
    expected_instance_count: int
    binding_sha256: str
    acceptance_enabled: bool = field(default=False, init=False)
    engineering_acceptance: str = field(default="not_evaluated", init=False)


def _base_rule_id(rule_id):
    base, separator, suffix = rule_id.partition(".instance.")
    if separator and not re.fullmatch(r"[0-9a-f]{64}", suffix):
        raise qc.PolicyError("invalid fluid policy instance identifier")
    return base


def _route(data):
    revision = data["revision"]
    manifest = data["component_dependencies"]
    closure = manifest["immutable_source_closure"]
    # This is validated capture metadata/current external observation, not
    # independent proof of protected immutable storage at decision time.
    captured = (
        closure["result"] == "captured"
        and closure.get("external_drift") == "matches_immutable_closure"
        and manifest["source_integrity"]["result"] == "pass"
        and manifest["import_source_observation"]["result"] == "matches_observation"
    )

    def flag(name):
        value = revision[name]
        if value["kind"] != "integer" or value["value"] not in ("0", "1"):
            return -1  # unsupported typed source flag, never coerce a bool/text
        return int(value["value"])

    return policy.RouteContext(
        revision["origin"], revision["unit_system"], revision["model_type"],
        tuple(sorted(p.strip().upper() for p in revision["phases"].split(",") if p.strip())),
        flag("has_disgas"), flag("has_vapoil"),
        tuple(sorted(t["table"] for t in data["tables"] if t["row_count"] > 0)),
        captured,
    )


# The owner-reviewed scope versions in #650. These are preview catalog
# versions (not the approved umbrella policy version).
_SCOPE_VERSIONS = {
    "fluid.stored_presence_numeric.preview": 2,
    "fluid.stored_curves.preview": 2,
    "fluid.stored_region_depth.preview": 1,
    "fluid.stored_pvtg_structure.preview": 1,
    "fluid.stored_plausibility.preview": 1,
    "fluid.captured_lab_fit_diagnostic.preview": 1,
}


def _population(approved, current):
    """Map expected catalog instances and observations independently.

    The six existing producers enumerate their rule populations from the
    same detached stored rows and verify complete exact instance coverage,
    not merely outcome counts. Check all pinned base definitions as well.
    """
    definitions = approved.rule_map()
    actual_base = set()
    expected, observed = [], []
    by_scope = {s.scope: s for s in current.inventory.scopes}
    remaining = set(by_scope)
    for preview in current.previews:
        snap = preview.snapshot
        scope = snap.catalog.scope
        if scope not in remaining:
            raise qc.PolicyError("unknown or duplicate captured policy scope")
        remaining.remove(scope)
        inv = by_scope[scope]
        if inv.capture_state != "recorded" or inv.run_blocker:
            raise qc.PolicyError("complete current policy scope required")
        if (scope not in _SCOPE_VERSIONS or snap.catalog.catalog_id != scope
                or snap.catalog.version != _SCOPE_VERSIONS[scope]
                or snap.profile.profile_id != scope or snap.profile.version != _SCOPE_VERSIONS[scope]
                or snap.profile.overrides or snap.profile.catalog_sha256 != snap.catalog.sha256
                or inv.catalog_sha256 != snap.catalog.sha256 or inv.profile_sha256 != snap.profile.sha256):
            raise qc.PolicyError("captured scope differs from the reviewed policy catalog/profile")
        found = {f.rule.rule_id: f for f in inv.findings}
        records = {o.rule_id: o for o in snap.run.observations}
        ids = {r.rule_id for r in snap.catalog.rules}
        if ids != set(found) or ids != set(records):
            raise qc.PolicyError("incomplete current policy rule population")
        for rule in snap.catalog.rules:
            rid = rule.rule_id
            base = _base_rule_id(rid)
            key = (scope, base)
            spec = definitions.get(key)
            if (spec is None or spec.version != rule.version or spec.severity != rule.severity
                    or set(spec.na_reasons) != set(rule.na_reasons)):
                raise qc.PolicyError("current rule differs from pinned fluid policy")
            actual_base.add(key)
            expected.append(policy.ExpectedRuleInstance(scope, base, rid))
        for obs in snap.run.observations:
            f = found[obs.rule_id]
            assessment = f.assessment
            if (assessment.finding_sha256 != obs.sha256 or f.evidence != obs.evidence
                    or obs.execution != "complete" or not obs.evidence
                    or assessment.severity != definitions[(scope, _base_rule_id(obs.rule_id))].severity):
                raise qc.PolicyError("current policy observation is not an exact completed finding")
            observed.append(policy.ObservedRuleEvaluation(
                scope, _base_rule_id(obs.rule_id), obs.rule_id, obs.rule_version,
                obs.applicability, obs.result, obs.sha256,
                tuple(sorted({e.sha256 for e in obs.evidence})),
                obs.reason if obs.applicability == "not_applicable" else None,
            ))
    if remaining or actual_base != set(definitions):
        raise qc.PolicyError("current review does not cover all pinned fluid base rules")
    return tuple(sorted(expected, key=lambda x: x.key)), tuple(sorted(observed, key=lambda x: x.key))


def _bind_current(target, draft, current, data):
    """Called only from the locked exact review diagnostic, never a writer."""
    if (current.inventory != draft.inventory or target.inventory_sha256 != current.inventory.sha256
            or data["stored_source_fingerprint"]["sha256"] != current.inventory.revision_sha256):
        raise qc.PolicyError("current policy capture identity mismatch")
    approved = policy.get_approved_policy(
        policy.APPROVED_POLICY_ID, policy.APPROVED_POLICY_VERSION,
        expected_sha256=policy.APPROVED_POLICY_V1_SHA256,
    )
    route = _route(data)
    expected, observed = _population(approved, current)
    intents = draft.warning_intents
    acknowledgments = tuple(policy.MaterialWarningAck(
        w.intent.scope, _base_rule_id(w.rule_id), w.rule_id,
        w.intent.finding_sha256, w.intent.justification, w.intent.confirmed,
    ) for w in intents.warnings)
    evaluation = policy.evaluate_approved_fluid_policy(approved, route, expected, observed, acknowledgments)
    # The pure evaluator's digest describes its outcome, not the complete
    # request. Bind exact review/receipt, route, expanded inputs and intent
    # bytes separately; this is still only a diagnostic identity.
    payload = {
        "schema": "arsnt.fluid.locked_policy_preflight.v1",
        "target": asdict(target),
        "inventory_sha256": current.inventory.sha256,
        "warning_intents_sha256": intents.sha256,
        "approved_policy_sha256": approved.sha256,
        "route": asdict(route),
        "expected_instances": [asdict(x) for x in expected],
        "observations": [asdict(x) for x in observed],
        "evaluation_sha256": evaluation.evaluation_sha256,
    }
    binding = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=True,
                                       separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()
    return PolicyBoundPreflight(draft, evaluation, len(expected), binding)
