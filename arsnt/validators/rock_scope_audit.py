"""Exact stored Rock/SCAL outcome-instance coverage review (#774).

The captured rows must come independently from a Core source capture, not
from the outcomes being audited. This compares identities only: matching
scope coverage neither proves source authenticity nor engineering eligibility.
"""
from __future__ import annotations

import json
from collections import Counter

from .fluid_numeric import stored_value
from .rock_policy_review import review_dataset
from .rock_qc_dataset import TABLES, _columns, _ordered_rows

SCHEMA = "arsnt.rock_scope_audit.v1"
INCLUDED = ("presence", "numeric", "region_key", "table")
EXCLUDED = ("region", "notebook")
_REVISION_FIELDS = ("id", "res_model_id", "version", "unit_system", "geo_version_id")


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _identity(rule, scope):
    return rule["rule_id"], rule["rule_version"], _json(scope)


def _record(key):
    rule_id, version, scope = key
    return {"rule_id": rule_id, "rule_version": version, "scope": json.loads(scope)}


def audit_stored_scopes(header: dict, tables: dict, dataset: dict) -> dict:
    """Compare source-emission instances, not policy-required applicability.

    Every presence/numeric/key rule emits one outcome, even for an empty
    population. Every table rule emits one per existing typed SATNUM group,
    including invalid keys and mixed families. No table group is invented for
    an empty source, and missing required tables are not deemed N/A.
    Region-array and notebook diagnostics are explicitly out of this audit.
    """
    review = review_dataset(dataset)
    for name in _REVISION_FIELDS:
        value = header[name]
        if name != "unit_system" and (type(value) is not int or
                                     value < (0 if name == "version" else 1)):
            raise ValueError(f"invalid capture revision field: {name}")
        if _json(value) != _json(dataset["revision"][name]):
            raise ValueError(f"capture revision mismatch: {name}")
    if set(tables) != set(TABLES):
        raise ValueError("scope audit requires all six independently captured tables")

    groups = {}
    for table in TABLES:
        rows = tables[table]
        if not isinstance(rows, (tuple, list)):
            raise ValueError("captured table must be a row sequence")
        for row in rows:
            if not isinstance(row, dict) or set(row) != set(_columns(table)):
                raise ValueError(f"malformed captured {table} row")
        # Reuse source validation of version and composite-key uniqueness;
        # enumerate group identities separately from outcome emission.
        ordered = _ordered_rows(table, rows, header["id"])
        if table != "rock":
            values = set()
            for row in ordered:
                value = stored_value(row["satnum"])
                values.add(_json({"kind": value.kind, "value": value.value}))
            groups[table] = values

    expected, observed = set(), {}
    out_of_scope = []
    family_counts = Counter()
    for item in review["rules"]:
        rule = item["source_definition"]
        family = rule["family"]
        if family in EXCLUDED:
            out_of_scope.append(rule["rule_id"])
            continue
        if family not in INCLUDED:
            raise ValueError("unrecognized rock source family")
        definition = rule["definition"]
        scope = {"table": definition["table"]}
        if family in ("numeric", "region_key"):
            scope["column"] = definition["column"]
        if family == "table":
            scopes = [{**scope, "satnum": json.loads(value)}
                      for value in groups[definition["table"]]]
        else:
            scopes = [scope]
        for instance in scopes:
            expected.add(_identity(rule, instance))
            family_counts[family] += 1
        for outcome in item["outcomes"]:
            key = _identity(rule, outcome["scope"])
            observed[key] = outcome  # review_dataset already rejects duplicates

    missing = expected - observed.keys()
    unexpected = observed.keys() - expected
    matched = expected & observed.keys()
    unresolved = [
        {**_record(key), "applicability": observed[key]["applicability"],
         "result": observed[key]["result"], "reason": observed[key]["reason"]}
        for key in sorted(matched)
        if observed[key]["result"] == "not_evaluated" or
        observed[key]["applicability"] == "unknown"
    ]
    return {
        "schema": SCHEMA, "revision": {k: header[k] for k in _REVISION_FIELDS},
        "catalog_sha256": review["catalog_sha256"],
        "audited_rule_families": list(INCLUDED),
        "excluded_rule_ids": sorted(out_of_scope),
        "expected_by_family": {f: family_counts[f] for f in INCLUDED},
        "expected_count": len(expected), "observed_count": len(observed),
        "matched_count": len(matched),
        "missing": [_record(key) for key in sorted(missing)],
        "unexpected": [_record(key) for key in sorted(unexpected)],
        "matched_unresolved": unresolved,
        "stored_scope_coverage": "exact_match" if not missing and not unexpected else "mismatch",
        "full_policy_scope_completeness": "not_evaluated",
        "engineering_eligibility": "not_evaluated",
    }
