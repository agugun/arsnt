"""Consolidated version-1 fluid QA/QC source dataset (#465).

One current stored-table snapshot, plus optional separately anchored captured
lab experiment evidence. A source projection, not a complete policy catalog,
persisted QC run, acceptance decision or public transport endpoint.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from dataclasses import fields, is_dataclass

from . import fluid_curves as curves
from . import fluid_depth as depth
from . import fluid_lab_match as lab
from . import fluid_numeric as numeric
from . import fluid_plausibility as plausibility
from . import fluid_presence as presence

SCHEMA_NAME = "arsnt.fluid_qc_dataset"
SCHEMA_VERSION = 1
SOURCE_FORMAT = "arsnt.fluid_qc_source.v1"
TABLES = ("pvto", "pvdo", "pvdg", "pvtg", "pvtw", "density", "rsvd", "pbvd")
_NUMERIC = {(r.table, r.column): r for r in numeric.RULES}
_FAMILIES = (
    ("presence", presence.RULES), ("numeric", numeric.RULES),
    ("curve_region", curves.RULES), ("depth_profile", depth.RULES),
    ("plausibility", plausibility.RULES),
)
# The format hashes exactly these engineering header fields and the eight
# declared source populations, not review status, model name, or lab bytes.
FINGERPRINT_HEADER = (
    "id", "fluid_model_id", "version", "unit_system", "model_type",
    "phases", "has_disgas", "has_vapoil", "origin",
)
SCOPE_GAPS = (
    "incomplete_engineering_rule_catalog",
    "pvtg_branch_consistency_not_mapped",
    "laboratory_input_qc_separator_summary_and_report_specific_checks_not_mapped",
    "regional_spatial_initialization_dependencies_not_evaluated",
    "trusted_artifact_and_immutable_run_binding_not_implemented",
    "engineering_policy_and_acceptance_not_evaluated",
)


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _typed(value):
    if isinstance(value, numeric.StoredValue):
        return {"kind": value.kind, "value": value.value}
    return _typed(numeric.stored_value(value))


def _legacy_tag(tag):
    # Curve mapping predates StoredValue. Split once: text may contain ':'.
    kind, value = tag.split(":", 1)
    return numeric.StoredValue(kind, value)


def _ref(table, key):
    return {"table": table, "key": [
        {"column": column, **_typed(_legacy_tag(value) if isinstance(value, str) else value)}
        for column, value in key
    ]}


def _cell(value):
    # Finite numeric value for native plotting, exact typed scalar for
    # provenance. A number can still violate a numerical/physical rule.
    number = value if type(value) in (int, float) and math.isfinite(value) else None
    return {**_typed(value), "number": number}


def _encode(value):
    """Normalize every nested reference; preserve details without inventing policy."""
    if isinstance(value, (curves.RowRef, depth.RowRef)):
        return _ref(value.table, value.key)
    if isinstance(value, curves.InvalidInput):
        return {"row": _encode(value.row), "column": value.column, "observed": _typed(_legacy_tag(value.observed))}
    if isinstance(value, numeric.StoredValue):
        return _typed(value)
    if is_dataclass(value):
        return {f.name: _encode(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, (tuple, list)):
        return [_encode(item) for item in value]
    if isinstance(value, dict):
        return {k: _encode(v) for k, v in value.items()}
    if value is None or type(value) in (bool, str, int, float):
        return value
    raise ValueError(f"unsupported evidence value type: {type(value).__name__}")


def _table_columns(table):
    keys = numeric.source_key_columns(table)
    columns = (*keys, *(r.column for r in numeric.RULES if r.table == table))
    if table in ("pvto", "pvtg"):
        columns += ("is_saturated",)
    # Preserve declared key order followed by other mapped schema columns.
    return tuple(dict.fromkeys(columns))


def _ordered_rows(table, rows):
    # Numerical key ordering for engineering use, typed fallback for invalid
    # SQLite keys. Reject duplicate composite identities including SQLite
    # numeric equivalence, rather than allowing a reference to be ambiguous.
    seen, raw_keys = set(), set()
    captured = []
    for row in rows:
        key = numeric.stored_row_key(table, row)
        raw = tuple(row[column] for column, _ in key)
        if key in seen or raw in raw_keys:
            raise ValueError(f"{table} duplicate composite key")
        seen.add(key)
        raw_keys.add(raw)
        def order(item):
            if type(item) in (int, float) and math.isfinite(item):
                return (0, item)
            tagged = numeric.stored_value(item)
            return (1, tagged.kind, tagged.value)
        captured.append((tuple(order(item) for item in raw), row))
    return tuple(row for _, row in sorted(captured, key=lambda pair: pair[0]))


def _column_metadata(table, system):
    keys = numeric.source_key_columns(table)
    return [{
        "name": column, "is_key": column in keys,
        "unit": _NUMERIC[table, column].unit(system) if (table, column) in _NUMERIC else None,
        "role": ("revision" if column == "version_id" else
                 "region" if column in ("pvtnum", "eqlnum") else
                 "flag" if column == "is_saturated" else "quantity"),
    } for column in _table_columns(table)]


def _table_data(table, rows, system):
    keys = numeric.source_key_columns(table)
    columns = _column_metadata(table, system)
    return {
        "table": table, "key_columns": list(keys), "columns": columns, "row_count": len(rows),
        "rows": [
            {"ref": _ref(table, numeric.stored_row_key(table, row)),
             "values": {column["name"]: _cell(row[column["name"]]) for column in columns}}
            for row in rows
        ],
    }


def _rule_metadata(family, rule, system):
    metadata = {
        "rule_id": rule.rule_id, "rule_version": rule.version, "family": family,
        "legacy_key": ("required" if family == "presence" else getattr(rule, "legacy_key", None)),
        "legacy_severity": ("error" if family == "presence" else getattr(rule, "legacy_severity", None)),
        "definition": _encode(rule),
    }
    if family == "presence":
        metadata["definition"]["minimum_rows"] = rule.minimum_rows
        metadata["definition"]["category"] = rule.category
    elif family == "numeric":
        metadata["definition"]["criterion"] = rule.criterion
        metadata["definition"]["unit"] = rule.unit(system)
    elif family == "plausibility":
        metadata["definition"]["bounds_inclusive"] = list(rule.bounds(system))
        metadata["definition"]["unit"] = _NUMERIC[rule.table, rule.column].unit(system)
    return metadata


def _outcome(family, observation, rule_metadata):
    scope = {"table": observation.rule.table}
    column = getattr(observation.rule, "column", None)
    if column is not None:
        scope["column"] = column
    if family == "curve_region":
        scope.update(pvtnum=observation.region, branch_rs=observation.branch_rs)
    elif family == "depth_profile":
        scope["eqlnum"] = observation.eqlnum
    elif family == "plausibility":
        scope["pvtnum"] = observation.pvtnum
    common = {"rule", "version_id", "applicability", "result", "reason"}
    evidence = {}
    for f in fields(observation):
        name, value = f.name, getattr(observation, f.name)
        if name in common:
            continue
        if family == "numeric" and name == "issues":
            evidence[name] = [
                {"row": _ref(observation.rule.table, i.row_key), "column": observation.rule.column,
                 "observed": _typed(i.observed), "reason": i.reason} for i in value
            ]
        elif family == "plausibility" and name == "row_key":
            evidence["row_ref"] = _ref(observation.rule.table, value) if value is not None else None
        elif family == "presence" and name in ("has_disgas", "has_vapoil"):
            evidence[name] = _typed(value)
        else:
            evidence[name] = _encode(value)
    if family == "presence":
        evidence["legacy_error"] = observation.legacy_error
    return {
        "family": family, "rule_id": observation.rule.rule_id, "rule_version": observation.rule.version,
        "legacy_key": rule_metadata["legacy_key"], "legacy_severity": rule_metadata["legacy_severity"],
        "scope": scope, "applicability": observation.applicability, "result": observation.result,
        "reason": observation.reason, "evidence": evidence,
    }


def _counts(outcomes, field, values):
    observed = Counter(o[field] for o in outcomes)
    return {v: observed[v] for v in values}


def _fingerprint(header, tables):
    # Exact typed scalars only. The convenient finite plotting number,
    # schema metadata, findings and captured lab artifact are excluded.
    canonical_source = {
        "format": SOURCE_FORMAT,
        "header": {field: _typed(header[field]) for field in FINGERPRINT_HEADER},
        "tables": [
            {"table": table["table"], "rows": [
                {k: {"kind": v["kind"], "value": v["value"]} for k, v in row["values"].items()}
                for row in table["rows"]
            ]} for table in tables
        ],
    }
    return {"format": SOURCE_FORMAT, "algorithm": "sha256",
            "sha256": hashlib.sha256(_canonical(canonical_source).encode("utf-8")).hexdigest()}


def _build(header, tables, lab_match):
    vid, system = header["id"], header["unit_system"]
    for name in ("id", "fluid_model_id", "version"):
        if type(header[name]) is not int or header[name] < 1:
            raise ValueError(f"invalid revision {name}")
    for name in ("model_name", "model_type", "origin", "phases", "status", "unit_system"):
        if not isinstance(header[name], str):
            raise ValueError(f"invalid revision {name}")
    if set(tables) != set(TABLES):
        raise ValueError("dataset requires all eight stored source populations")
    tables = {table: _ordered_rows(table, tables[table]) for table in TABLES}
    # Every evaluator operates on the captured rows, not on a new DB query.
    projected = (
        ("presence", presence.evaluate_presence(header, {t: len(tables[t]) for t in presence.TABLES})),
        ("numeric", numeric.evaluate_numeric(vid, system, tables)),
        ("curve_region", curves.evaluate_curves(vid, system, {t: tables[t] for t in curves.KEYS})),
        ("depth_profile", depth.evaluate_depth_profiles(vid, system, {t: tables[t] for t in depth.TABLES})),
        ("plausibility", plausibility.evaluate_plausibility(vid, system, {t: tables[t] for t in plausibility.TABLES})),
    )
    catalog = [_rule_metadata(family, rule, system) for family, rules in _FAMILIES for rule in rules]
    by_rule = {entry["rule_id"]: entry for entry in catalog}
    outcomes = [_outcome(family, result, by_rule[result.rule.rule_id])
                for family, results in projected for result in results]
    source = [_table_data(t, tables[t], system) for t in TABLES]
    revision = {k: header[k] for k in ("id", "fluid_model_id", "version", "model_name", "unit_system",
                                      "model_type", "phases", "origin", "status")}
    revision.update(has_disgas=_typed(header["has_disgas"]), has_vapoil=_typed(header["has_vapoil"]))
    if lab_match.version_id != vid:
        raise ValueError("lab evidence belongs to another fluid version")
    lab_evidence = _encode(lab_match)
    lab_evidence["artifact_trust"] = ("caller_supplied_unverified" if lab_match.payload_sha256 is not None else "unavailable")
    result = {
        "schema": {"name": SCHEMA_NAME, "version": SCHEMA_VERSION},
        "revision": revision, "stored_source_fingerprint": _fingerprint(header, source),
        "tables": source, "rule_catalog": catalog, "outcomes": outcomes,
        "counts": {
            "outcome_instances": len(outcomes),
            "by_result": _counts(outcomes, "result", ("pass", "fail", "not_evaluated")),
            "by_applicability": _counts(outcomes, "applicability", ("applicable", "not_applicable", "unknown")),
        },
        "laboratory_matching": lab_evidence,
        "scope_gaps": list(SCOPE_GAPS),
        "engineering_eligibility": "not_evaluated",
    }
    # Enforce strict JSON at the contract boundary; never publish a partial
    # outcome with an invalid nonfinite numeric JSON value.
    _canonical(result)
    return result


def _capture_stored_source(con, version_id: int):
    """Materialize the header and eight populations; leave caller transactions open."""
    if type(version_id) is not int or version_id < 1:
        raise ValueError("fluid version ID must be a positive integer")
    own = not con.in_transaction
    if own:
        con.execute("BEGIN")
    try:
        header = con.execute(
            "SELECT v.id, v.fluid_model_id, v.version, v.unit_system, v.model_type, "
            "v.phases, v.has_disgas, v.has_vapoil, v.origin, v.status, v.qc_report_file_id, m.name AS model_name "
            "FROM fluid_model_versions v JOIN fluid_models m ON m.id = v.fluid_model_id "
            "WHERE v.id = ?", (version_id,),
        ).fetchone()
        if header is None:
            raise LookupError(f"fluid version {version_id} not found")
        header = dict(header)
        tables = {}
        for table in TABLES:
            columns = ", ".join(_table_columns(table))
            tables[table] = tuple(dict(row) for row in con.execute(
                f"SELECT {columns} FROM {table} WHERE version_id = ?", (version_id,),
            ).fetchall())
        if own:
            con.execute("COMMIT")
    except BaseException:
        if own and con.in_transaction:
            con.execute("ROLLBACK")
        raise
    # Rows are detached. Release our read lock before CPU-heavy projection;
    # without ever reading mutable source tables again. Caller may hold its
    # own transaction. Write/publish must reverify freshness in future work.
    return header, tables


def read_fluid_qc_dataset(con, version_id: int, *, lab_payload_bytes: bytes | None = None) -> dict:
    """Capture one SQLite snapshot then project it without DB writes.

    The caller must supply an original, selected captured lab payload if
    available; never follow file paths inside it. No implicit approval,
    persistence or freshness assertion. Caller transactions are left open.
    A supplied malformed payload is still a source error.
    """
    header, tables = _capture_stored_source(con, version_id)
    return _build(header, tables, lab.evaluate_lab_matches(version_id, lab_payload_bytes))
