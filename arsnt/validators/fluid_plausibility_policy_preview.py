"""Proposed exact-instance policy mapping of existing fluid warnings (#566).

Screening ranges are indicative, not universal limits. Materiality is a
draft classification; no new gate, publication or authenticated acceptance.
"""
from __future__ import annotations

from ..core import qc_policy as qc
from ..core.qc_snapshot import PolicySnapshot
from . import fluid_numeric as numeric, fluid_plausibility as plausibility, fluid_presence as presence
from .fluid_policy_preview import FluidPolicyPreview, _bytes, _sha
from .fluid_qc_dataset import FINGERPRINT_HEADER, read_fluid_qc_dataset

SCOPE = "fluid.stored_plausibility.preview"
SCHEMA = "arsnt.fluid_plausibility_policy_preview.v1"
_RULES = {r.rule_id: r for r in plausibility.RULES}
_NUMERIC = {(r.table, r.column): r for r in numeric.RULES}
_PRESENCE = {r.table: r for r in presence.RULES if r.table in plausibility.TABLES}


def _instance_key(rule_id, row_ref):
    return rule_id, _bytes(row_ref)


def _spec(rule, row_ref):
    numeric_rule = _NUMERIC[rule.table, rule.column]
    ranges = "; ".join(f"{system} {rule.bounds(system)} {numeric_rule.unit(system)}"
                       for system in ("METRIC", "FIELD"))
    return qc.RuleSpec(
        f"{rule.rule_id}.instance.{_sha(_bytes(row_ref))}", rule.version, "diagnostic", "material",
        f"{rule.table}.{rule.column} existing inclusive indicative range: {ranges}",
        "fluid_plausibility.evaluate_plausibility; existing fluid.validate warning",
        f"Stored property row {_bytes(row_ref).decode('ascii')}; absent PVTW N/A only with phase proof",
        ("table_not_required",) if rule.table == "pvtw" else (),
    )


def _project(data, run_id):
    revision = data["revision"]
    system, vid = revision["unit_system"], revision["id"]
    tables = {t["table"]: t for t in data["tables"]}
    selected = [o for o in data["outcomes"] if o["family"] == "plausibility"]
    proofs = [o for o in data["outcomes"] if o["family"] == "presence" and o["scope"]["table"] in _PRESENCE]
    by_table = {o["scope"]["table"]: (i, o) for i, o in enumerate(proofs)}
    if len(proofs) != len(_PRESENCE) or set(by_table) != set(_PRESENCE):
        raise qc.PolicyError("missing or duplicate plausibility table presence proof")

    # Independent enumeration: every property of every stored typed row.
    # A missing population has one explicit unavailable placeholder per rule.
    expected = {_instance_key(r.rule_id, row_ref) for r in _RULES.values()
                for row_ref in ([row["ref"] for row in tables[r.table]["rows"]] or [None])}
    specs, observed = [], set()
    for o in selected:
        rule = _RULES.get(o["rule_id"])
        if rule is None:
            raise qc.PolicyError("unknown plausibility source rule")
        evidence = o["evidence"]
        row_ref = evidence["row_ref"]
        scope = o["scope"]
        if (o["rule_version"] != rule.version or o["legacy_severity"] != "warning"
                or set(scope) != {"table", "column", "pvtnum"}
                or scope["table"] != rule.table or scope["column"] != rule.column
                or (evidence["lower"], evidence["upper"]) != rule.bounds(system)
                or evidence["unit"] != _NUMERIC[rule.table, rule.column].unit(system)
                or evidence["unit_system"] != system):
            raise qc.PolicyError(f"stale or malformed plausibility source rule: {rule.rule_id}")
        ident = _instance_key(rule.rule_id, row_ref)
        if ident in observed:
            raise qc.PolicyError("duplicate plausibility instance")
        observed.add(ident)
        specs.append(_spec(rule, row_ref))
    if observed != expected:
        raise qc.PolicyError("incomplete or unexpected plausibility row coverage")

    catalog = qc.RuleCatalog(SCOPE, 1, SCOPE, tuple(specs))
    profile = qc.RuleProfile(SCOPE, 1, catalog.sha256, "ARSNT draft mapping",
                             "Proposed materiality of legacy indicative ranges; engineering review pending")
    manifest = {"scope": SCOPE, "external_dependencies_evaluated": [],
                "excluded": ["mandatory_presence_numeric_region_policy", "pvt_curves",
                             "depth_consistency", "laboratory", "case_dependencies"]}
    evidence = _bytes({
        "schema": SCHEMA, "revision": {k: revision[k] for k in FINGERPRINT_HEADER},
        "stored_source_fingerprint": data["stored_source_fingerprint"], "dependencies": manifest,
        "tables": data["tables"], "presence_outcomes": proofs,
        "rule_catalog": [r for r in data["rule_catalog"] if r["rule_id"] in _RULES
                         or r["rule_id"] in {p.rule_id for p in _PRESENCE.values()}],
        "instances": [{"policy_rule_id": s.rule_id, "source_outcome": o} for s, o in zip(specs, selected)],
    })
    digest = _sha(evidence)
    identity = qc.RunIdentity(run_id, SCOPE, f"fluid:{vid}", data["stored_source_fingerprint"]["sha256"],
                              _sha(_bytes(manifest)), profile.sha256)
    source = f"fluid-plausibility-preview:{vid}"
    observations = []
    for i, (spec, o) in enumerate(zip(specs, selected)):
        refs = [qc.EvidenceRef(source, digest, f"/instances/{i}/source_outcome")]
        applicability, result, reason = (o[k] for k in ("applicability", "result", "reason"))
        if reason == "table_empty":
            table = o["scope"]["table"]
            j, proof = by_table[table]
            p = _PRESENCE[table]
            if proof["rule_id"] != p.rule_id or proof["rule_version"] != p.version:
                raise qc.PolicyError("stale plausibility presence proof")
            refs.append(qc.EvidenceRef(source, digest, f"/presence_outcomes/{j}"))
            if (table == "pvtw" and not tables[table]["rows"]
                    and proof["applicability"] == "not_applicable" and proof["result"] == "not_evaluated"
                    and proof["reason"] == "phase_absent"):
                applicability, reason = "not_applicable", "table_not_required"
        observations.append(qc.RuleObservation(identity.sha256, spec.rule_id, spec.version,
                                               applicability, "complete", result, reason, tuple(refs)))
    run = qc.QCRun(identity, "complete", tuple(observations))
    qc.evaluate(catalog, profile, identity, run)
    return FluidPolicyPreview(PolicySnapshot(catalog, profile, run), evidence, digest)


def read_plausibility_preview(con, version_id: int, run_id: str) -> FluidPolicyPreview:
    """One coherent read, exact evidence bytes, no production decision or writes."""
    return _project(read_fluid_qc_dataset(con, version_id), run_id)
