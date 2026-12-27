"""Scoped stored fluid region/depth policy preview (#561), not an approval.

Existing global depth comparisons cannot prove local PVTNUM/EQLNUM mapping,
initialization acceptance, complete dependencies, or engineering eligibility.
"""
from __future__ import annotations

from ..core import qc_policy as qc
from ..core.qc_snapshot import PolicySnapshot
from . import fluid_curves as curves, fluid_depth as depth, fluid_presence as presence
from .fluid_policy_preview import FluidPolicyPreview, _bytes, _sha
from .fluid_qc_dataset import FINGERPRINT_HEADER, read_fluid_qc_dataset

SCOPE = "fluid.stored_region_depth.preview"
SCHEMA = "arsnt.fluid_region_depth_policy_preview.v1"
_REGION = (curves.REGION_UNION, *curves.REGION_RULES.values())
_BY_ID = {r.rule_id: r for r in (*_REGION, *depth.RULES)}
_REGION_IDS = {r.rule_id for r in _REGION}
_PRESENCE = {r.table: r for r in presence.RULES}
_RANGES = (depth.RSVD_RANGE, depth.PBVD_RANGE)


def _expected_instances(tables):
    expected = {(rule.rule_id, None) for rule in (*_REGION, depth.EXCLUSIVE)}
    for rule in _RANGES:
        rows = tables[rule.table]["rows"]
        groups = [row["values"]["eqlnum"]["number"] for row in rows]
        if not groups or any(type(reg) is not int or reg < 1 for reg in groups):
            expected.add((rule.rule_id, None))
        else:
            expected.update((rule.rule_id, reg) for reg in groups)
    return expected


def _spec(rule, scope):
    is_region = rule.rule_id in _REGION_IDS
    # Only depth range rules have multiple instances. Their source ID and
    # exact scope are encoded, not an aggregate warning for all EQLNUMs.
    instance_id = (f"{rule.rule_id}.instance.{_sha(_bytes(scope))}"
                   if rule in _RANGES else rule.rule_id)
    na = ()
    if is_region and rule.table in _PRESENCE and _PRESENCE[rule.table].phase:
        na = ("table_not_required",)
    elif rule == depth.EXCLUSIVE:
        na = ("both_optional_profiles_absent",)
    elif rule in _RANGES:
        na = ("optional_profile_absent",)
    if rule.legacy_severity not in ("error", "warning"):
        raise qc.PolicyError(f"unmapped regional/depth severity: {rule.rule_id}")
    return qc.RuleSpec(
        instance_id, rule.version, "structural" if is_region or rule == depth.EXCLUSIVE else "physical",
        "mandatory" if rule.legacy_severity == "error" else "material",
        f"{rule.criterion}; scope {_bytes(scope).decode('ascii')}",
        f"{'fluid_curves.evaluate_curves' if is_region else 'fluid_depth.evaluate_depth_profiles'}; {rule.rule_id}",
        "Stored region/profile consistency only; absence N/A requires scoped proof; no local initialization inference",
        na)


def _project(data, run_id):
    revision = data["revision"]
    vid = revision["id"]
    tables = {t["table"]: t for t in data["tables"]}
    selected = [o for o in data["outcomes"] if o["rule_id"] in _BY_ID]
    presence_outcomes = [o for o in data["outcomes"] if o["family"] == "presence"]
    by_table = {o["scope"]["table"]: (i, o) for i, o in enumerate(presence_outcomes)}
    if len(presence_outcomes) != len(_PRESENCE) or set(by_table) != set(_PRESENCE):
        raise qc.PolicyError("missing or duplicate region table presence proof")

    specs, instances = [], set()
    for outcome in selected:
        rule = _BY_ID[outcome["rule_id"]]
        scope = outcome["scope"]
        is_region = rule.rule_id in _REGION_IDS
        keys = {"table", "pvtnum", "branch_rs"} if is_region else {"table", "eqlnum"}
        if rule.column:
            keys.add("column")
        if (outcome["rule_version"] != rule.version or set(scope) != keys
                or scope["table"] != rule.table or scope.get("column") != rule.column
                or outcome["legacy_severity"] != rule.legacy_severity
                or outcome["family"] != ("curve_region" if is_region else "depth_profile")
                or (is_region and (scope["pvtnum"] is not None or scope["branch_rs"] is not None))):
            raise qc.PolicyError(f"stale or malformed regional/depth source rule: {rule.rule_id}")
        key = (rule.rule_id, scope.get("eqlnum"))
        if key in instances:
            raise qc.PolicyError("duplicate regional/depth instance")
        instances.add(key)
        specs.append(_spec(rule, scope))
    if instances != _expected_instances(tables):
        raise qc.PolicyError("incomplete or unexpected regional/depth instance coverage")

    catalog = qc.RuleCatalog(SCOPE, 1, SCOPE, tuple(specs))
    profile = qc.RuleProfile(SCOPE, 1, catalog.sha256, "ARSNT draft mapping",
                             "Existing region/depth rules only; severity proposed, not approved for activation")
    manifest = {"scope": SCOPE, "external_dependencies_evaluated": [],
                "excluded": ["presence_numeric_policy", "pvt_curves", "plausibility", "laboratory",
                             "local_pvtnum_eqlnum_mapping", "initialization", "case_dependencies"]}
    evidence = _bytes({
        "schema": SCHEMA, "revision": {k: revision[k] for k in FINGERPRINT_HEADER},
        "stored_source_fingerprint": data["stored_source_fingerprint"], "dependencies": manifest,
        "tables": data["tables"], "presence_outcomes": presence_outcomes,
        "rule_catalog": [r for r in data["rule_catalog"] if r["rule_id"] in _BY_ID
                         or r["rule_id"] in {p.rule_id for p in _PRESENCE.values()}],
        "instances": [{"policy_rule_id": spec.rule_id, "source_outcome": o} for spec, o in zip(specs, selected)],
    })
    digest = _sha(evidence)
    identity = qc.RunIdentity(run_id, SCOPE, f"fluid:{vid}", data["stored_source_fingerprint"]["sha256"],
                              _sha(_bytes(manifest)), profile.sha256)
    source = f"fluid-region-depth-preview:{vid}"
    observations = []
    for i, (spec, outcome) in enumerate(zip(specs, selected)):
        rule = _BY_ID[outcome["rule_id"]]
        refs = [qc.EvidenceRef(source, digest, f"/instances/{i}/source_outcome")]
        applicability, result, reason = (outcome[k] for k in ("applicability", "result", "reason"))
        if rule.rule_id in _REGION_IDS and rule.table in _PRESENCE and reason in ("table_empty", "all_tables_empty"):
            table = rule.table
            j, proof = by_table[table]
            p = _PRESENCE[table]
            if proof["rule_id"] != p.rule_id or proof["rule_version"] != p.version:
                raise qc.PolicyError("stale region presence proof")
            refs.append(qc.EvidenceRef(source, digest, f"/presence_outcomes/{j}"))
            if (proof["applicability"] == "not_applicable" and proof["result"] == "not_evaluated"
                    and proof["reason"] in ("phase_absent", "alternate_pvt_family")
                    and not tables[table]["rows"]):
                applicability, reason = "not_applicable", "table_not_required"
        elif rule == depth.EXCLUSIVE and reason == "both_profiles_empty":
            if not tables["rsvd"]["rows"] and not tables["pbvd"]["rows"]:
                applicability, reason = "not_applicable", "both_optional_profiles_absent"
        elif rule in _RANGES and reason == "profile_empty" and not tables[rule.table]["rows"]:
            applicability, reason = "not_applicable", "optional_profile_absent"
        observations.append(qc.RuleObservation(identity.sha256, spec.rule_id, spec.version,
                                               applicability, "complete", result, reason, tuple(refs)))
    run = qc.QCRun(identity, "complete", tuple(observations))
    qc.evaluate(catalog, profile, identity, run)
    return FluidPolicyPreview(PolicySnapshot(catalog, profile, run), evidence, digest)


def read_region_depth_preview(con, version_id: int, run_id: str) -> FluidPolicyPreview:
    """One consistent capture, no authoritative decision, no writes."""
    return _project(read_fluid_qc_dataset(con, version_id), run_id)
