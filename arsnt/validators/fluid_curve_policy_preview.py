"""Draft scoped actual-source curve policy preview (#559), not an approval gate.

Expand existing source rule definitions by region/branch so each exact finding
has its own policy identity. This run-specific catalog is not a production
catalog/profile or an authoritative completeness/acceptance claim.
"""
from __future__ import annotations

from ..core import qc_policy as qc
from ..core.qc_snapshot import PolicySnapshot
from . import fluid_curves as curves, fluid_presence as presence
from .fluid_policy_preview import FluidPolicyPreview, _bytes, _sha
from .fluid_qc_dataset import FINGERPRINT_HEADER, read_fluid_qc_dataset

SCOPE = "fluid.stored_curves.preview"
SCHEMA = "arsnt.fluid_curve_policy_preview.v1"
_RULES = curves.PVTO_RULES + tuple(r for rules in curves.SIMPLE_RULES.values() for r in rules)
_BY_ID = {r.rule_id: r for r in _RULES}
_PRESENCE = {r.table: r for r in presence.RULES}
_BRANCH_RULES = (curves.SAT_COUNT, curves.SAT_FIRST, curves.UNDER_BO, curves.UNDER_MU)
_LINE_RULES = (curves.SAT_P, curves.SAT_BO)


def _expected_instances(tables):
    """Derive coverage from the captured grouping fields, not outcome count.

    The source projection emits one whole-table unavailable record per rule if
    grouping/flags are invalid or no rows exist. Otherwise enumerate each
    branch, region line and highest-Rs branch independently of its results.
    """
    expected = set()
    for table, rules in (("pvto", curves.PVTO_RULES), *curves.SIMPLE_RULES.items()):
        rows = [row["values"] for row in tables[table]["rows"]]
        groups = {}
        valid = bool(rows)
        for row in rows:
            reg = row["pvtnum"]["number"]
            rs = row["rs"]["number"] if table == "pvto" else None
            flag = row["is_saturated"]["number"] if table == "pvto" else None
            if (type(reg) is not int or reg < 1 or row["pressure"]["number"] is None
                    or (table == "pvto" and (rs is None or type(flag) is not int or flag not in (0, 1)))):
                valid = False
                break
            groups.setdefault(reg, set()).add(rs)
        if not valid:
            expected.update((r.rule_id, None, None) for r in rules)
        elif table == "pvto":
            for reg, branches in groups.items():
                expected.update((r.rule_id, reg, rs) for rs in branches for r in _BRANCH_RULES)
                expected.update((r.rule_id, reg, None) for r in _LINE_RULES)
                expected.add((curves.TOP_ROWS.rule_id, reg, max(branches)))
        else:
            expected.update((r.rule_id, reg, None) for reg in groups for r in rules)
    return expected


def _instance_id(rule_id, scope):
    return f"{rule_id}.instance.{_sha(_bytes(scope))}"


def _spec(rule, scope, instance_id):
    if rule.legacy_severity not in ("error", "warning"):
        raise qc.PolicyError(f"unmapped curve severity: {rule.rule_id}")
    return qc.RuleSpec(
        instance_id, rule.version, "physical" if rule.relation else "structural",
        "mandatory" if rule.legacy_severity == "error" else "material",
        f"{rule.criterion}; scope {_bytes(scope).decode('ascii')}",
        f"fluid_curves.evaluate_curves; {rule.rule_id}",
        "Stored region/branch; absent table N/A only with matching phase/switch proof",
        ("table_not_required",),
    )


def _project(data, run_id):
    revision = data["revision"]
    vid = revision["id"]
    tables = {t["table"]: t for t in data["tables"]}
    selected = [o for o in data["outcomes"] if o["family"] == "curve_region" and o["rule_id"] in _BY_ID]
    presence_outcomes = [o for o in data["outcomes"] if o["family"] == "presence"
                         and o["scope"]["table"] in ("pvto", "pvdo", "pvdg")]
    by_table = {o["scope"]["table"]: (i, o) for i, o in enumerate(presence_outcomes)}
    if len(presence_outcomes) != 3 or set(by_table) != {"pvto", "pvdo", "pvdg"}:
        raise qc.PolicyError("missing or duplicate curve table presence proof")

    specs, ids, instances = [], [], set()
    for outcome in selected:
        rule = _BY_ID[outcome["rule_id"]]
        scope = outcome["scope"]
        expected_keys = {"table", "pvtnum", "branch_rs"} | ({"column"} if rule.column else set())
        if (outcome["rule_version"] != rule.version or set(scope) != expected_keys
                or scope["table"] != rule.table or scope.get("column") != rule.column
                or outcome["legacy_severity"] != rule.legacy_severity):
            raise qc.PolicyError(f"stale or malformed curve source rule: {rule.rule_id}")
        key = (rule.rule_id, scope["pvtnum"], scope["branch_rs"])
        if key in instances:
            raise qc.PolicyError("duplicate curve instance")
        instances.add(key)
        instance_id = _instance_id(rule.rule_id, scope)
        ids.append(instance_id)
        specs.append(_spec(rule, scope, instance_id))
    if instances != _expected_instances(tables):
        raise qc.PolicyError("incomplete or unexpected curve instance coverage")

    catalog = qc.RuleCatalog(SCOPE, 1, SCOPE, tuple(specs))
    profile = qc.RuleProfile(SCOPE, 1, catalog.sha256, "ARSNT draft mapping",
                             "Proposed existing error/material warning mapping; not approved for activation")
    manifest = {"scope": SCOPE, "external_dependencies_evaluated": [],
                "excluded": ["presence_numeric_policy", "region_coverage", "pvtg_curves",
                             "depth_consistency", "plausibility", "laboratory", "case_dependencies"]}
    evidence = _bytes({
        "schema": SCHEMA, "revision": {k: revision[k] for k in FINGERPRINT_HEADER},
        "stored_source_fingerprint": data["stored_source_fingerprint"], "dependencies": manifest,
        "tables": data["tables"], "presence_outcomes": presence_outcomes,
        "presence_rule_catalog": [r for r in data["rule_catalog"]
                                  if r["rule_id"] in {_PRESENCE[t].rule_id for t in by_table}],
        "rule_catalog": [r for r in data["rule_catalog"] if r["rule_id"] in _BY_ID],
        "instances": [{"policy_rule_id": iid, "source_outcome": o} for iid, o in zip(ids, selected)],
    })
    digest = _sha(evidence)
    identity = qc.RunIdentity(run_id, SCOPE, f"fluid:{vid}", data["stored_source_fingerprint"]["sha256"],
                              _sha(_bytes(manifest)), profile.sha256)
    source = f"fluid-curve-preview:{vid}"
    observations = []
    for i, (spec, outcome) in enumerate(zip(specs, selected)):
        refs = [qc.EvidenceRef(source, digest, f"/instances/{i}/source_outcome")]
        applicability, result, reason = (outcome[k] for k in ("applicability", "result", "reason"))
        if reason == "table_empty":
            table = outcome["scope"]["table"]
            j, proof = by_table[table]
            p = _PRESENCE[table]
            if proof["rule_id"] != p.rule_id or proof["rule_version"] != p.version:
                raise qc.PolicyError("stale curve presence proof")
            refs.append(qc.EvidenceRef(source, digest, f"/presence_outcomes/{j}"))
            if (proof["applicability"] == "not_applicable" and proof["result"] == "not_evaluated"
                    and proof["reason"] in ("phase_absent", "alternate_pvt_family")
                    and tables[table]["row_count"] == 0):
                applicability, reason = "not_applicable", "table_not_required"
        observations.append(qc.RuleObservation(identity.sha256, spec.rule_id, spec.version,
                                               applicability, "complete", result, reason, tuple(refs)))
    run = qc.QCRun(identity, "complete", tuple(observations))
    qc.evaluate(catalog, profile, identity, run)
    return FluidPolicyPreview(PolicySnapshot(catalog, profile, run), evidence, digest)


def read_curve_preview(con, version_id: int, run_id: str) -> FluidPolicyPreview:
    """Read one consistent stored source capture; no file/DB writes or decision."""
    return _project(read_fluid_qc_dataset(con, version_id), run_id)
