"""Review-only Well emitted-source replay against independent captures (#787).

The original source evaluators are reused, not replaced. Matching emissions
does not establish policy completeness, numeric validity, evidence provenance
or acceptance. Observations must not be used to reconstruct the inputs.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import json

from .well_extended_policy_review import (
    LEGACY, NOTEBOOK, SOURCE_SHA256, review_observations,
)

SCHEMA = "arsnt.well_extended_scope_audit.v1"


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _legacy_identity(row):
    # The old validator only carries location for some predicates. The
    # original message is opaque: preserve it to distinguish same-key
    # emissions without assigning any ambiguous source branch.
    candidates = sorted(f"well.legacy.{r.id}" for r in LEGACY
                        if (row["rule"], row["severity"]) == (r.key, r.severity))
    return {"kind": "legacy_emission", "rule": row["rule"],
            "severity": row["severity"], "where_present": "where" in row,
            "where": row.get("where"), "message": row["message"],
            "candidate_review_ids": candidates}


def _notebook_identity(row):
    if row["check"] == "check could run":
        return {"kind": "execution_diagnostic", "area": row["area"], "check": row["check"]}
    rule = next(r for r in NOTEBOOK if (r.area, r.label) == (row["area"], row["check"]))
    # Source findings are revision aggregates; any affected wells/evidence
    # are recorded in the observation, not invented as per-well rule IDs.
    return {"kind": "notebook_emission", "review_id": f"well.notebook.{rule.id}",
            "area": row["area"], "check": row["check"]}


def _counter(rows, identity):
    return Counter(_canonical(identity(row)) for row in rows)


def _entries(counts):
    return [{"identity": json.loads(key), "count": counts[key]} for key in sorted(counts)]


def _compare(expected, observed, identity):
    e = _counter(expected, identity)
    if observed is None:
        return {"coverage": "not_supplied", "expected_count": len(expected), "observed_count": None,
                "expected_instances": _entries(e), "missing": None, "unexpected": None}
    o = _counter(observed, identity)
    return {
        "coverage": "exact_match" if e == o else "mismatch",
        "expected_count": len(expected), "observed_count": len(observed),
        "expected_instances": _entries(e), "missing": _entries(e - o),
        "unexpected": _entries(o - e),
    }


def _base(version_id, source, count):
    if type(version_id) is not int or version_id < 1:
        raise ValueError("invalid exact well revision id")
    return {"schema": SCHEMA, "version_id": version_id, "source": source,
            "source_sha256": dict(SOURCE_SHA256), "audited_definition_count": count,
            "engineering_eligibility": "not_evaluated", "full_policy_scope_completeness": "not_evaluated"}


def audit_legacy_emissions(con, version_id: int, legacy_issues: list[dict] | None) -> dict:
    """Replay the legacy validator on a caller-owned consistent capture.

    The caller supplies an already active SQLite transaction over its own
    independently captured database with sqlite3.Row rows. This function
    neither starts/commits that transaction nor writes the database.
    Missing version is the actual validator's emitted exists failure.
    """
    from .well import validate

    result = _base(version_id, "legacy_validator", len(LEGACY))
    if not con.in_transaction:
        raise ValueError("legacy replay needs a caller-owned snapshot transaction")
    expected = list(validate(con, version_id))
    replay_review = review_observations(legacy_issues=expected)
    observed_review = review_observations(legacy_issues=legacy_issues)
    # Retain original issue records and candidate mappings including cases
    # where multiple source branches use the same key/severity pair.
    def rows(review):
        return [entry["observation"] for entry in review["legacy_observations"]["observations"]]
    result.update(
        emission_comparison=_compare(rows(replay_review),
                                     None if legacy_issues is None else rows(observed_review), _legacy_identity),
        replay_observations=replay_review["legacy_observations"],
        recorded_observations=observed_review["legacy_observations"],
        notebook_scope="not_evaluated",
    )
    return result


def audit_notebook_emissions(data: dict, version_id: int,
                             notebook_findings: list[dict] | None) -> dict:
    """Replay existing notebook checks against independently loaded data.

    Compare revision-aggregate finding labels and their multiplicity, and
    execution diagnostics separately. Exact record comparison is separately
    reported, but is only reproducibility with the same implementation.
    Caller owns loaded inputs, including external arrays and measured data.
    """
    from ..notebooks.well_qc_lib import run_all_checks

    result = _base(version_id, "notebook", len(NOTEBOOK))
    header = data.get("header")
    if not isinstance(header, dict) or type(header.get("id")) is not int or header["id"] != version_id:
        raise ValueError("notebook capture revision mismatch")
    if "version_id" in data and (type(data["version_id"]) is not int or data["version_id"] != version_id):
        raise ValueError("notebook payload revision mismatch")
    geo = data.get("geo")
    if geo is not None and (not isinstance(geo, dict) or type(geo.get("version_id")) is not int
                            or geo["version_id"] != header.get("geo_version_id")):
        raise ValueError("notebook capture linked geo revision mismatch")
    expected = run_all_checks(data)
    replay = review_observations(notebook_findings=expected)
    observed = review_observations(notebook_findings=notebook_findings)

    def split(report):
        findings = [row for item in report["notebook_findings"] for row in item["observations"]]
        return findings, report["notebook_source"]["execution_diagnostics"]
    expected_findings, expected_execution = split(replay)
    observed_findings, observed_execution = split(observed)
    supplied = notebook_findings is not None
    result.update(
        emission_comparison=_compare(expected_findings, observed_findings if supplied else None, _notebook_identity),
        execution_comparison=_compare(expected_execution, observed_execution if supplied else None, _notebook_identity),
        execution_diagnostics_present=bool(expected_execution or observed_execution),
        # A matched aggregate identity does not mean the reported value or
        # status matches. Keep a separate source reproducibility comparison.
        emitted_record_replay=("not_supplied" if not supplied else
                               "exact_match" if _counter(expected, lambda row: row) ==
                               _counter(notebook_findings, lambda row: row) else "mismatch"),
        replay_observations=deepcopy(expected), recorded_observations=deepcopy(notebook_findings),
        legacy_scope="not_evaluated",
    )
    return result
