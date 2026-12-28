"""Scoped draft policy mapping of stored fluid presence/numeric QC (#554).

This is not a complete fluid QC catalog or a trusted acceptance producer.
No publishing, registration, approval, external dependency verification or
readiness changes occur here. The proposed classifications need engineer review.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json

from ..core import qc_policy as qc
from ..core.qc_snapshot import PolicySnapshot
from . import fluid_header_policy as header_policy
from . import fluid_component_dependencies as components, fluid_lab_match as lab, fluid_qc_dataset as dataset
from . import fluid_numeric as numeric, fluid_presence as presence
from .fluid_qc_dataset import FINGERPRINT_HEADER

SCOPE = "fluid.stored_presence_numeric.preview"
SCHEMA = "arsnt.fluid_stored_policy_preview.v1"
_OPTIONAL = frozenset(("rsvd", "pbvd"))
_PRESENCE_TABLES = {rule.table: rule for rule in presence.RULES}


def _bytes(value) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("ascii")


def _sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def catalog() -> qc.RuleCatalog:
    """Existing stored-data rules plus draft declaration and usage checks."""
    rules = []
    for rule in presence.RULES:
        na = ("phase_absent",) if rule.phase else ()
        if rule.switch:
            na += ("alternate_pvt_family",)
        requirement = f"Require {rule.minimum_rows} or more rows in {rule.table.upper()}"
        applies = f"Declared {rule.phase} phase" if rule.phase else "Every stored fluid revision"
        if rule.switch:
            applies += f"; {rule.switch} = {int(rule.switch_on)}"
        rules.append(qc.RuleSpec(rule.rule_id, rule.version, "structural", "mandatory",
                                 requirement, "fluid_presence.evaluate_presence", applies, na))
    for rule in numeric.RULES:
        na = ("no_stored_optional_rows",) if rule.table in _OPTIONAL else (
            ("table_not_required",) if _PRESENCE_TABLES[rule.table].phase else ())
        rules.append(qc.RuleSpec(
            rule.rule_id, rule.version, "structural" if rule.bound == "finite_only" else "physical",
            "mandatory", f"{rule.table}.{rule.column}: {rule.criterion}; "
            f"METRIC {rule.unit('METRIC')}, FIELD {rule.unit('FIELD')}",
            "core/schema.sql; fluid_numeric.evaluate_numeric",
            "Every stored row, even in an alternate table; empty required or unknown table blocks. "
            "Absence of optional depth rows only exempts stored-cell validity.", na))
    return qc.RuleCatalog("fluid.stored_presence_numeric.preview", 2, SCOPE, tuple(rules) + header_policy.specs())


@dataclass(frozen=True)
class FluidPolicyPreview:
    snapshot: PolicySnapshot
    evidence_bytes: bytes
    evidence_sha256: str


def read_preview(con, version_id: int, run_id: str) -> FluidPolicyPreview:
    """Capture once, map scoped observations and return their exact evidence bytes.

    The caller receives no authoritative eligibility decision. The dependency
    digest binds a deliberately limited manifest, not real case dependencies.
    """
    own = not con.in_transaction
    if own:
        con.execute("BEGIN")
    try:
        header, tables = dataset._capture_stored_source(con, version_id)
        captured = components.capture(con, version_id)
        if own:
            con.execute("COMMIT")
    except BaseException:
        if own and con.in_transaction:
            con.execute("ROLLBACK")
        raise
    data = dataset._build(header, tables, lab.evaluate_lab_matches(version_id, None))
    data["component_dependencies"] = components.project(captured)
    return _project(data, run_id)


def _project(data, run_id):
    version_id = data["revision"]["id"]
    rules = catalog()
    profile = qc.RuleProfile("fluid.stored_presence_numeric.preview", 2, rules.sha256,
                             "ARSNT draft mapping", "Proposed stored-data and declaration checks; not reviewed for activation")
    revision = data["revision"]
    selected = [o for o in data["outcomes"] if o["family"] in ("presence", "numeric")]
    selected.extend(header_policy.evaluate(revision, data["tables"]))
    by_id = {o["rule_id"]: (i, o) for i, o in enumerate(selected)}
    if len(by_id) != len(selected) or set(by_id) != {r.rule_id for r in rules.rules}:
        raise qc.PolicyError("incomplete or duplicate scoped fluid rule observations")
    # Partial component-source integrity is not case/engineering validation.
    component_manifest = data["component_dependencies"]
    source_revision = component_manifest["source_integrity"]["revision"]
    if (component_manifest["schema"] != components.SCHEMA or
            any(source_revision[k] != revision[k] for k in ("id", "fluid_model_id", "version", "origin"))):
        raise qc.PolicyError("component dependency revision mismatch")
    manifest = {"scope": SCOPE, "policy_version": 2, "external_dependencies_evaluated": [],
                "component_dependencies": component_manifest,
                "excluded": ["curve_region", "depth_consistency", "plausibility",
                             "laboratory", "case_dependencies", "solver_validation", "source_provenance"]}
    evidence = _bytes({
        "schema": SCHEMA, "revision": {k: revision[k] for k in FINGERPRINT_HEADER},
        "stored_source_fingerprint": data["stored_source_fingerprint"],
        "dependencies": manifest, "tables": data["tables"],
        "rule_catalog": [r for r in data["rule_catalog"] if r["rule_id"] in by_id] + [
            {"rule_id": r.rule_id, "rule_version": r.version, "family": "header_policy",
             "legacy_key": None, "legacy_severity": None, "definition": {"criterion": r.description}}
            for r in header_policy.specs()],
        "outcomes": selected,
    })
    digest = _sha(evidence)
    identity = qc.RunIdentity(run_id, SCOPE, f"fluid:{version_id}",
                              data["stored_source_fingerprint"]["sha256"],
                              _sha(_bytes(manifest)), profile.sha256)
    source = f"fluid-preview:{version_id}"
    observations = []
    for rule in rules.rules:
        i, outcome = by_id[rule.rule_id]
        if outcome["rule_version"] != rule.version:
            raise qc.PolicyError(f"stale source rule version: {rule.rule_id}")
        refs = [qc.EvidenceRef(source, digest, f"/outcomes/{i}")]
        applicability, result, reason = (outcome[k] for k in ("applicability", "result", "reason"))
        if outcome["family"] == "numeric" and reason == "table_empty":
            table = outcome["scope"]["table"]
            if table in _OPTIONAL:
                applicability, reason = "not_applicable", "no_stored_optional_rows"
            else:
                j, presence_outcome = by_id[_PRESENCE_TABLES[table].rule_id]
                refs.append(qc.EvidenceRef(source, digest, f"/outcomes/{j}"))
                if presence_outcome["applicability"] == "not_applicable":
                    applicability, reason = "not_applicable", "table_not_required"
                # Required and unknown applicability are intentionally left
                # not evaluated, never a numeric pass from an empty table.
        observations.append(qc.RuleObservation(identity.sha256, rule.rule_id, rule.version,
                                               applicability, "complete", result, reason, tuple(refs)))
    run = qc.QCRun(identity, "complete", tuple(observations))
    # Validate associations; do not return or publish an eligibility verdict.
    qc.evaluate(rules, profile, identity, run)
    return FluidPolicyPreview(PolicySnapshot(rules, profile, run), evidence, digest)
