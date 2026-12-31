"""Review-only exact well dataset source-emission scope audit (#778).

Expected identities are enumerated from independently supplied captured
records, not from the dataset findings being audited. Neither matching
identities nor absent source emissions establish engineering eligibility.
"""
from __future__ import annotations

from collections import Counter
import json

from .well_policy_review import review_dataset

SCHEMA = "arsnt.well_scope_audit.v1"
_CAPTURE_TABLES = (
    "well_groups", "wells", "well_trajectory", "well_completions",
    "well_events", "well_econ_limits",
)
_HEADER_FIELDS = (
    ("id", "version_id"), ("well_model_id", "well_model_id"),
    ("version", "version"), ("model_name", "model_name"),
    ("unit_system", "unit_system"), ("origin", "origin"),
    ("start_date", "start_date"), ("geo_version_id", "geo_version_id"),
)
_AUDITED_KEYS = (
    ("trajectory", "md_monotonic"), ("trajectory", "tvd_le_md"),
    ("completions", "completion_md_bounds"), ("completions", "completion_ijk_bounds"),
    ("completions", "completion_diameter_positive"), ("events", "event_well_reference"),
    ("events", "event_control_consistency"), ("events", "event_date_uniqueness"),
)
_IDS = {key: f"well.source.{key[0]}.{key[1]}" for key in _AUDITED_KEYS}


def _canonical(value):
    # Exact JSON type comparison; True must not compare equal to revision 1.
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _validate_revision(header, geo_revision, revision):
    for field in ("id", "well_model_id", "version"):
        if type(header.get(field)) is not int or header[field] < (0 if field == "version" else 1):
            raise ValueError(f"invalid captured well revision field: {field}")
    for field in ("model_name", "unit_system", "origin"):
        if not isinstance(header.get(field), str) or not header[field]:
            raise ValueError(f"invalid captured well revision field: {field}")
    geo_version = header.get("geo_version_id")
    if geo_version is not None and (type(geo_version) is not int or geo_version < 1):
        raise ValueError("invalid captured linked geo version")
    for field, target in _HEADER_FIELDS:
        # Only start_date and geo_version_id are optional in source build.
        value = header.get(field) if field in ("start_date", "geo_version_id") else header[field]
        if target not in revision or _canonical(value) != _canonical(revision[target]):
            raise ValueError(f"well capture revision mismatch: {target}")
    if geo_revision is not None:
        if (not isinstance(geo_revision, dict) or type(geo_revision.get("version_id")) is not int
                or geo_version is None or geo_revision["version_id"] != geo_version):
            raise ValueError("captured geo revision does not match well linkage")
    # The original capture may not resolve a linked revision. Preserve that
    # absence; never infer dimensions or substitute a different geo revision.
    if "geo_revision" not in revision or _canonical(geo_revision) != _canonical(revision["geo_revision"]):
        raise ValueError("well capture linked geo revision mismatch")


def _capture_names(tables):
    if not isinstance(tables, dict) or set(tables) != set(_CAPTURE_TABLES):
        raise ValueError("scope audit requires all six independently captured well tables")
    for table in _CAPTURE_TABLES:
        rows = tables[table]
        if not isinstance(rows, (list, tuple)) or any(not isinstance(r, dict) for r in rows):
            raise ValueError(f"invalid captured table: {table}")
        if table != "well_groups":
            for row in rows:
                if not isinstance(row.get("well_name"), str) or not row["well_name"]:
                    raise ValueError(f"invalid captured well scope: {table}")
    names = [r["well_name"] for r in tables["wells"]]
    if len(names) != len(set(names)):
        raise ValueError("duplicate captured well scope")
    return set(names)


def _record(key):
    review_id, version, name = key
    return {"review_id": review_id, "review_version": version,
            "scope": {"kind": "revision"} if name is None else {"kind": "well", "well_name": name}}


def _key(area, check, name):
    return _IDS[area, check], 1, name


def _sorted(keys):
    return sorted(keys, key=lambda k: (k[0], k[1], k[2] is not None, k[2] or ""))


def _expected(tables, names):
    # Match only the audited evaluator's source-emission predicates. No
    # threshold, control validation, applicability or status is inferred.
    expected = set()
    if not names:
        return expected  # evaluator returns before any event-reference check

    for row in tables["well_trajectory"]:
        name = row["well_name"]
        if name in names:
            expected.add(_key("trajectory", "md_monotonic", name))
            expected.add(_key("trajectory", "tvd_le_md", name))

    for row in tables["well_completions"]:
        name = row["well_name"]
        if name not in names:
            continue
        if any(row.get(field) is not None for field in ("top_md", "bottom_md")):
            expected.add(_key("completions", "completion_md_bounds", name))
        if any(row.get(field) is not None for field in ("i", "j", "k1", "k2")):
            expected.add(_key("completions", "completion_ijk_bounds", name))
        value = row.get("diameter")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            expected.add(_key("completions", "completion_diameter_positive", name))

    for row in tables["well_events"]:
        name = row["well_name"]
        if name not in names:
            expected.add(_key("events", "event_well_reference", None))
            continue
        expected.add(_key("events", "event_control_consistency", name))
        if str(row.get("event_date") or "").strip():
            expected.add(_key("events", "event_date_uniqueness", name))
    return expected


def audit_stored_scopes(header: dict, geo_revision: dict | None, tables: dict, dataset: dict) -> dict:
    """Compare exact conditional source outcomes; do not evaluate QC policy.

    Inputs must come from independent capture, not reconstruction from
    observed findings. Tables use the original well build capture shape
    (all six tables, revision identity in the header). This function verifies
    scope only, not capture authenticity or computed numerical results.
    """
    review = review_dataset(dataset)
    rules = review["rules"]
    if (len(rules) != len(_IDS) or
            {(r["area"], r["check"]) for r in rules} != set(_IDS) or
            any(type(r["review_version"]) is not int or r["review_version"] != 1 or
                r["review_id"] != _IDS[r["area"], r["check"]] for r in rules)):
        raise ValueError("unsupported well scope review catalog")
    revision = review["revision"]
    _validate_revision(header, geo_revision, revision)
    names = _capture_names(tables)
    observed_names = {row["well_name"] for row in dataset["tables"]["wells"]}
    if names != observed_names:
        raise ValueError("captured well population does not match dataset")
    # review_dataset also enforces availability, known metadata/status, scope
    # type and uniqueness, and consistency of the recorded status counts.
    expected = _expected(tables, names)
    observed = {}
    for rule in review["rules"]:
        for row in rule["outcomes"]:
            identity = _key(rule["area"], rule["check"], row["well_name"])
            observed[identity] = row

    missing = expected - observed.keys()
    unexpected = observed.keys() - expected
    matched = expected & observed.keys()
    by_rule = Counter(key[0] for key in expected)
    return {
        "schema": SCHEMA,
        "revision": {target: revision[target] for _, target in _HEADER_FIELDS},
        "source_function_sha256": review["source_function_sha256"],
        "audited_definition_count": len(_IDS),
        "expected_by_rule": {ident: by_rule[ident] for ident in sorted(_IDS.values())},
        "excluded_source_families": ["legacy_validator", "recorded_notebook"],
        "expected_count": len(expected),
        "observed_count": len(observed),
        "matched_count": len(matched),
        "missing": [_record(key) for key in _sorted(missing)],
        "unexpected": [_record(key) for key in _sorted(unexpected)],
        "matched_observations": [
            {**_record(key), "status": observed[key]["status"], "detail": observed[key]["detail"]}
            for key in _sorted(matched)
        ],
        "source_scope_coverage": "exact_match" if not missing and not unexpected else "mismatch",
        "full_policy_scope_completeness": "not_evaluated",
        "engineering_eligibility": "not_evaluated",
    }
