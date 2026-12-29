"""Render the source-derived *draft* fluid policy review inventory, not a gate.

Run from a checkout: python tools/render_fluid_policy_review.py
Redirect stdout only when intentionally refreshing the review artifact. No
workspace access, evaluation, publication, approval or mutation is performed.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arsnt.fluid import lab_policy_preview as lab_preview
from arsnt.validators import (
    fluid_curve_policy_preview as curve_preview,
    fluid_curves as curves,
    fluid_depth as depth,
    fluid_header_policy as header_policy,
    fluid_lab_match as lab,
    fluid_numeric as numeric,
    fluid_plausibility as plausibility,
    fluid_plausibility_policy_preview as plausibility_preview,
    fluid_policy_preview as stored_preview,
    fluid_presence as presence,
    fluid_pvtg_policy_preview as pvtg_preview,
    fluid_region_depth_policy_preview as region_preview,
)
from arsnt.validators.fluid_review_inventory import SCOPES

# Scope of this source inventory, not a transitive dependency signature or an
# approval identity. A change requires regenerating the matrix for review.
SOURCE_PATHS = (
    "arsnt/core/qc_policy.py",
    "arsnt/validators/_util.py",
    "arsnt/validators/fluid.py",
    "arsnt/validators/fluid_presence.py",
    "arsnt/validators/fluid_numeric.py",
    "arsnt/validators/fluid_curves.py",
    "arsnt/validators/fluid_depth.py",
    "arsnt/validators/fluid_plausibility.py",
    "arsnt/validators/fluid_lab_match.py",
    "arsnt/validators/fluid_policy_preview.py",
    "arsnt/validators/fluid_header_policy.py",
    "arsnt/validators/fluid_component_dependencies.py",
    "arsnt/validators/fluid_source_integrity.py",
    "arsnt/validators/fluid_curve_policy_preview.py",
    "arsnt/validators/fluid_region_depth_policy_preview.py",
    "arsnt/validators/fluid_pvtg_policy_preview.py",
    "arsnt/validators/fluid_plausibility_policy_preview.py",
    "arsnt/validators/fluid_qc_dataset.py",
    "arsnt/validators/fluid_review_inventory.py",
    "arsnt/fluid/lab_policy_preview.py",
    "arsnt/fluid/review_inventory.py",
    "arsnt/deck/units.py",
)


@dataclass(frozen=True)
class Row:
    scope: str
    rule_id: str
    version: int
    severity: str
    criterion: str
    instance: str
    na: tuple[str, ...]


def _row(scope, rule_id, spec, criterion, instance):
    return Row(scope, rule_id, spec.version, spec.severity, criterion,
               instance, spec.na_reasons)


def rows():
    """One record per source rule definition, not per revision/run instance."""
    out = []
    static = {r.rule_id: r for r in stored_preview.catalog().rules}
    for r in presence.RULES:
        spec = static[r.rule_id]
        out.append(_row(stored_preview.SCOPE, r.rule_id, spec,
                        f"{spec.description}; {spec.applicability_description}", "Revision/table"))
    for r in numeric.RULES:
        spec = static[r.rule_id]
        out.append(_row(stored_preview.SCOPE, r.rule_id, spec, spec.description,
                        "Revision/table/column; all stored rows"))
    for spec in header_policy.specs():
        out.append(_row(stored_preview.SCOPE, spec.rule_id, spec, spec.description, "Revision/header"))
    curve_rules = curves.PVTO_RULES + tuple(r for rs in curves.SIMPLE_RULES.values() for r in rs)
    for r in curve_rules:
        spec = curve_preview._spec(r, {}, r.rule_id)
        if r in curve_preview._BRANCH_RULES:
            population = "PVTNUM/Rs branch"
        elif r == curves.TOP_ROWS:
            population = "Highest Rs branch per PVTNUM"
        else:
            population = "PVTNUM"
        criterion = r.criterion
        if spec.version != r.version:
            criterion += f"; source predicate v{r.version}, policy applicability v{spec.version}"
        out.append(_row(curve_preview.SCOPE, r.rule_id, spec, criterion, population))
    for r in (curves.REGION_UNION, *curves.REGION_RULES.values(), *depth.RULES):
        spec = region_preview._spec(r, {})
        population = "EQLNUM" if r in (depth.RSVD_RANGE, depth.PBVD_RANGE) else "Revision/table set"
        out.append(_row(region_preview.SCOPE, r.rule_id, spec, r.criterion, population))
    for r in pvtg_preview.RULES:
        # The current producer constructs this spec directly from BranchRule.
        population = "PVTNUM" if r == pvtg_preview.REGION_SIZE else "PVTNUM/pressure branch"
        out.append(Row(pvtg_preview.SCOPE, r.rule_id, r.version, "mandatory",
                       r.criterion, population, ("table_not_required",)))
    numeric_by_column = {(r.table, r.column): r for r in numeric.RULES}
    for r in plausibility.RULES:
        spec = plausibility_preview._spec(r, None)
        n = numeric_by_column[r.table, r.column]
        criterion = "; ".join(f"{system} inclusive {r.bounds(system)} {n.unit(system)}"
                              for system in ("METRIC", "FIELD"))
        out.append(_row(plausibility_preview.SCOPE, r.rule_id, spec, criterion,
                        "Typed property row / PVTNUM"))
    lab_specs = {r.rule_id: r for r in lab_preview._catalog().rules}
    for r in lab.RULES:
        spec = lab_specs[r.rule_id]
        out.append(_row(lab_preview.SCOPE, r.rule_id, spec, spec.description,
                        "Captured experiment series"))
    if len({r.rule_id for r in out}) != len(out):
        raise ValueError("duplicate source rule ID")
    if {r.scope for r in out} != {s.scope for s in SCOPES}:
        raise ValueError("scope inventory changed")
    return tuple(out)


def _escape(s):
    return s.replace("|", "\\|").replace("\n", " ")


def render():
    definitions = rows()
    counts = Counter(r.severity for r in definitions)
    lines = [
        "# Fluid production policy review — source rule inventory",
        "",
        "Generated by `tools/render_fluid_policy_review.py`. Review candidate only;",
        "every displayed severity is the existing **draft** classification. This",
        "inventory is not an approved catalog/profile, eligibility token or decision.",
        "See [engineering decisions and coverage gaps](fluid-production-policy-review.md).",
        "",
        f"**{len(definitions)} base definitions:** {counts['mandatory']} mandatory,",
        f"{counts['material']} material, {counts['advisory']} advisory. Dynamic scope",
        "instances are expanded at runtime; these counts are not finding counts.",
        "Missing populations have explicit unavailable instances where implemented.",
        "N/A reasons below are the currently declared codes, not proposed changes.",
        "",
    ]
    for scope in SCOPES:
        selected = tuple(r for r in definitions if r.scope == scope.scope)
        lines.extend((f"## {scope.scope} ({len(selected)})", "",
                      "| Source rule ID | Policy version | Draft severity | Criterion / basis | Instance | Declared N/A codes |",
                      "| --- | ---: | --- | --- | --- | --- |"))
        for r in selected:
            cols = (f"`{r.rule_id}`", str(r.version), r.severity, r.criterion,
                    r.instance, ", ".join(f"`{x}`" for x in r.na) or "None")
            lines.append("| " + " | ".join(_escape(x) for x in cols) + " |")
        lines.append("")
    lines.extend((
        "## Source identity (review aid only)", "",
        "SHA-256 of exact source bytes for the explicitly listed modules, not a",
        "complete dependency digest or human authorization. Regenerate and review",
        "the matrix when these sources change. No runtime uses this document.", "",
        "| Source | SHA-256 |", "| --- | --- |",
    ))
    for path in SOURCE_PATHS:
        lines.append(f"| `{path}` | `{sha256((ROOT / path).read_bytes()).hexdigest()}` |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.stdout.write(render())
