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
ALL_SOURCE_SCHEMA = "arsnt.rock_scope_audit.v2"
INCLUDED = ("presence", "numeric", "region_key", "table")
EXCLUDED = ("region", "notebook")
_REVISION_FIELDS = ("id", "res_model_id", "version", "unit_system", "geo_version_id")


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _typed(value):
    stored = stored_value(value)
    return {"kind": stored.kind, "value": stored.value}


def _notebook_satnums(tables):
    # Source diagnostics select the family globally; mixed and empty sources
    # use the SWOF/SGOF view. A valid integer in any selected table seeds a
    # group, but four detailed diagnostics emit only if that group has water
    # rows (also when invalid cells prevent endpoint calculation).
    family2 = ("swfn", "sgfn", "sof3")
    used = family2 if not (tables["swof"] or tables["sgof"]) and any(
        tables[t] for t in family2) else ("swof", "sgof")
    seeds = {row["satnum"] for table in used for row in tables[table]
             if type(row["satnum"]) is int and row["satnum"] >= 1}
    # Match the source's raw equality when selecting rows, including a real
    # key equal to an integer seed elsewhere. Do not seed from real keys.
    water_keys = {row["satnum"] for row in tables[used[0]]}
    return sorted(s for s in seeds if s in water_keys)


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
    return _audit(header, tables, dataset, all_source=False)


def audit_all_source_scopes(header: dict, tables: dict, dataset: dict) -> dict:
    """Audit all 86 pinned source definitions (schema v2).

    Region definitions emit one keyword/table scope independent of array
    read state. Notebook scopes follow water-row emission and ROCK keys,
    not inferred policy applicability or reconstructed numerical outcomes.
    """
    return _audit(header, tables, dataset, all_source=True)


def _audit(header, tables, dataset, *, all_source):
    review = review_dataset(dataset)
    included = (*INCLUDED, *EXCLUDED) if all_source else INCLUDED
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
    notebook_satnums = _notebook_satnums(tables) if all_source else ()
    family_counts = Counter()
    for item in review["rules"]:
        rule = item["source_definition"]
        family = rule["family"]
        if family in EXCLUDED and not all_source:
            out_of_scope.append(rule["rule_id"])
            continue
        if family not in included:
            raise ValueError("unrecognized rock source family")
        definition = rule["definition"]
        scope = {"table": definition["table"]}
        if family in ("numeric", "region_key"):
            scope["column"] = definition["column"]
        if family == "table":
            scopes = [{**scope, "satnum": json.loads(value)}
                      for value in groups[definition["table"]]]
        elif family == "region":
            scopes = [{**scope, "keyword": definition["keyword"]}]
        elif family == "notebook":
            rule_id = rule["rule_id"]
            if rule_id == "rock.notebook.scal.swof_present":
                scopes = [scope]
            elif rule_id == "rock.notebook.rock.cr_range":
                scopes = [{**scope, "region": _typed(row["region"])}
                          for row in tables["rock"]]
            elif rule_id in ("rock.notebook.scal.mobile_oil_window",
                             "rock.notebook.scal.kro_connate",
                             "rock.notebook.scal.sgof_within_room",
                             "rock.notebook.scal.pcow_trend"):
                scopes = [{**scope, "satnum": _typed(s)} for s in notebook_satnums]
            else:
                raise ValueError("unrecognized rock notebook source rule")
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
        "schema": ALL_SOURCE_SCHEMA if all_source else SCHEMA, "revision": {k: header[k] for k in _REVISION_FIELDS},
        "catalog_sha256": review["catalog_sha256"],
        "audited_rule_families": list(included),
        "excluded_rule_ids": sorted(out_of_scope),
        "expected_by_family": {f: family_counts[f] for f in included},
        "expected_count": len(expected), "observed_count": len(observed),
        "matched_count": len(matched),
        "missing": [_record(key) for key in sorted(missing)],
        "unexpected": [_record(key) for key in sorted(unexpected)],
        "matched_unresolved": unresolved,
        ("source_scope_coverage" if all_source else "stored_scope_coverage"): "exact_match" if not missing and not unexpected else "mismatch",
        "full_policy_scope_completeness": "not_evaluated",
        "engineering_eligibility": "not_evaluated",
    }
