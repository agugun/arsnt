"""Proposed stored PVTG branch structure checks (#564), not a production gate.

The source is the captured stored-table projection, not the original deck
record sequence. See OPM Flow Reference Manual 2023-04 Rev-0, §8.3.230,
Table 8.117, and ARSNT deck importer/render conventions. No Bg, viscosity
or saturated Rv-vs-pressure trend is imposed.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from ..core import qc_policy as qc
from ..core.qc_snapshot import PolicySnapshot
from .fluid_policy_preview import FluidPolicyPreview, _bytes, _sha
from .fluid_qc_dataset import FINGERPRINT_HEADER, read_fluid_qc_dataset
from .fluid_presence import RULES as PRESENCE_RULES

SCOPE = "fluid.stored_pvtg_structure.preview"
SCHEMA = "arsnt.fluid_pvtg_policy_preview.v1"
SOURCE = "OPM Flow Reference Manual 2023-04 Rev-0 §8.3.230 Table 8.117; ARSNT deck/importer.py and deck/render.py"
REFERENCE_URL = "https://opm-project.org/wp-content/uploads/2023/06/OPM_Flow_Reference_Manual_2023-04_Rev-0_Reduced.pdf#page=1069"


@dataclass(frozen=True)
class BranchRule:
    rule_id: str
    criterion: str
    version: int = 1


COUNT = BranchRule("fluid.pvtg.saturated_count", "Exactly one flagged saturated row at each region/pressure branch")
POSITION = BranchRule("fluid.pvtg.saturated_max_rv", "The flagged saturated row has the maximum stored Rv in its branch")
REGION_SIZE = BranchRule("fluid.pvtg.minimum_pressure_groups", "At least two distinct pressure groups per PVT region")
RULES = (COUNT, POSITION, REGION_SIZE)
_PRESENCE = next(r for r in PRESENCE_RULES if r.table == "pvtg")


def _number(row, column):
    return row["values"][column]["number"]


def _invalid(rows, column, predicate):
    return [{"row": r["ref"], "column": column, "observed": r["values"][column]}
            for r in rows if not predicate(_number(r, column))]


def _record(rule, rows, *, region=None, pressure=None, ok=None, reason=None, **details):
    return {
        "rule_id": rule.rule_id, "rule_version": rule.version,
        "scope": {"table": "pvtg", "pvtnum": region, "pressure": pressure},
        "applicability": "unknown" if ok is None else "applicable",
        "result": "not_evaluated" if ok is None else "pass" if ok else "fail",
        "reason": reason or ("criterion_met" if ok else "criterion_failed"),
        "evidence": {"row_refs": [r["ref"] for r in rows], **details},
    }


def _outcomes(table):
    rows = table["rows"]
    if not rows:
        return [_record(rule, rows, reason="table_empty") for rule in RULES]
    invalid = _invalid(rows, "pvtnum", lambda v: type(v) is int and v >= 1)
    invalid += _invalid(rows, "pressure", lambda v: v is not None and v > 0)
    if invalid:
        return [_record(rule, rows, reason="invalid_grouping_evidence", invalid_inputs=invalid) for rule in RULES]

    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        groups[_number(row, "pvtnum")][_number(row, "pressure")].append(row)
    outcomes = []
    for region, branches in sorted(groups.items()):
        region_rows = [r for _, branch in sorted(branches.items()) for r in branch]
        outcomes.append(_record(REGION_SIZE, region_rows, region=region, ok=len(branches) >= 2,
                                observed_pressure_count=len(branches), expected_minimum=2,
                                pressures=sorted(branches)))
        for pressure, branch in sorted(branches.items()):
            invalid = _invalid(branch, "is_saturated", lambda v: type(v) is int and v in (0, 1))
            if invalid:
                for rule in (COUNT, POSITION):
                    outcomes.append(_record(rule, branch, region=region, pressure=pressure,
                                            reason="invalid_saturation_flag", invalid_inputs=invalid))
                continue
            saturated = [r for r in branch if _number(r, "is_saturated") == 1]
            count_ok = len(saturated) == 1
            outcomes.append(_record(COUNT, branch, region=region, pressure=pressure, ok=count_ok,
                                    observed=len(saturated), expected=1,
                                    saturated_refs=[r["ref"] for r in saturated]))
            if not count_ok:
                outcomes.append(_record(POSITION, branch, region=region, pressure=pressure,
                                        reason="saturated_count_failed"))
                continue
            invalid_rv = _invalid(branch, "rv", lambda v: v is not None and v >= 0)
            if invalid_rv:
                outcomes.append(_record(POSITION, branch, region=region, pressure=pressure,
                                        reason="invalid_rv_evidence", invalid_inputs=invalid_rv))
                continue
            rv = _number(saturated[0], "rv")
            maximum = max(_number(r, "rv") for r in branch)
            outcomes.append(_record(POSITION, branch, region=region, pressure=pressure, ok=rv == maximum,
                                    observed_rv=rv, expected_maximum_rv=maximum,
                                    saturated_ref=saturated[0]["ref"],
                                    higher_rv_refs=[r["ref"] for r in branch if _number(r, "rv") > rv]))
    return outcomes


def read_pvtg_preview(con, version_id: int, run_id: str) -> FluidPolicyPreview:
    """Read one captured source and return exact draft findings/evidence; no writes."""
    return _project(read_fluid_qc_dataset(con, version_id), run_id)


def _project(data, run_id):
    version_id = data["revision"]["id"]
    table = next(t for t in data["tables"] if t["table"] == "pvtg")
    proofs = [o for o in data["outcomes"] if o["rule_id"] == _PRESENCE.rule_id]
    if len(proofs) != 1 or proofs[0]["rule_version"] != _PRESENCE.version:
        raise qc.PolicyError("missing, duplicate or stale PVTG presence proof")
    proof = proofs[0]
    outcomes = _outcomes(table)
    definitions = {r.rule_id: r for r in RULES}
    specs = []
    for outcome in outcomes:
        rule = definitions[outcome["rule_id"]]
        scope = outcome["scope"]
        iid = f"{rule.rule_id}.instance.{_sha(_bytes(scope))}"
        specs.append(qc.RuleSpec(iid, rule.version, "structural", "mandatory",
                                 f"{rule.criterion}; scope {_bytes(scope).decode('ascii')}",
                                 SOURCE, "Stored PVTG population; absent table N/A only with phase/switch proof",
                                 ("table_not_required",)))
    catalog = qc.RuleCatalog(SCOPE, 1, SCOPE, tuple(specs))
    profile = qc.RuleProfile(SCOPE, 1, catalog.sha256, "ARSNT draft mapping",
                             "Proposed PVTG structure only; engineering review and solver validation pending")
    manifest = {"scope": SCOPE, "external_dependencies_evaluated": [],
                "excluded": ["original_deck_order", "pvtg_physical_trends", "pvtg_solver_acceptance",
                             "other_fluid_checks", "laboratory", "case_dependencies"]}
    evidence = _bytes({
        "schema": SCHEMA, "revision": {k: data["revision"][k] for k in FINGERPRINT_HEADER},
        "stored_source_fingerprint": data["stored_source_fingerprint"], "dependencies": manifest,
        "source_reference": {"description": SOURCE, "url": REFERENCE_URL},
        "tables": data["tables"], "presence_outcome": proof,
        "presence_rule_catalog": [r for r in data["rule_catalog"] if r["rule_id"] == _PRESENCE.rule_id],
        "rule_catalog": [{"rule_id": r.rule_id, "rule_version": r.version, "criterion": r.criterion} for r in RULES],
        "instances": [{"policy_rule_id": spec.rule_id, "source_outcome": o} for spec, o in zip(specs, outcomes)],
    })
    digest = _sha(evidence)
    identity = qc.RunIdentity(run_id, SCOPE, f"fluid:{version_id}", data["stored_source_fingerprint"]["sha256"],
                              _sha(_bytes(manifest)), profile.sha256)
    source = f"fluid-pvtg-preview:{version_id}"
    observations = []
    for i, (spec, outcome) in enumerate(zip(specs, outcomes)):
        refs = [qc.EvidenceRef(source, digest, f"/instances/{i}/source_outcome")]
        applicability, result, reason = (outcome[k] for k in ("applicability", "result", "reason"))
        if reason == "table_empty":
            refs.append(qc.EvidenceRef(source, digest, "/presence_outcome"))
            if (proof["applicability"] == "not_applicable" and proof["result"] == "not_evaluated"
                    and proof["reason"] in ("phase_absent", "alternate_pvt_family")):
                applicability, reason = "not_applicable", "table_not_required"
        observations.append(qc.RuleObservation(identity.sha256, spec.rule_id, spec.version,
                                               applicability, "complete", result, reason, tuple(refs)))
    run = qc.QCRun(identity, "complete", tuple(observations))
    qc.evaluate(catalog, profile, identity, run)
    return FluidPolicyPreview(PolicySnapshot(catalog, profile, run), evidence, digest)
