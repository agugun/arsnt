"""Review-only inventory of the existing rock source catalog (#759).

Not a RuleProfile, eligibility evaluator or immutable QC receipt. No new
engineering comparisons, severity assignments or gate integration.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import hashlib
import json

from .rock_qc_dataset import _catalog, SCHEMA_NAME, SCHEMA_VERSION

REVIEW_SCHEMA = "arsnt.rock_policy_review.v1"
# Exact existing definitions, including unit labels, pinned for engineering
# review. Catalog drift requires a new explicitly reviewed inventory revision.
CATALOG_SHA256 = {
    "METRIC": "880714c8527b11a78588590624d6b2c05e349b8f6c99f99230dd17c77609911f",
    "FIELD": "eefa6957bda90c52e5a3c038f918a68abfbc2c38317f7b8f480dbefd6cb69f93",
}
OUTSIDE_CATALOG_SECTIONS = (
    "rocknum_rock_evidence", "derived_end_points", "simulator_endpoints",
    "rock_pore_volume", "rock_record_selection_qc", "rock_table_origin",
)
RESULTS = ("pass", "fail", "not_applicable", "not_evaluated")
APPLICABILITY = ("applicable", "not_applicable", "unknown")


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def review_catalog(unit_system: str) -> dict:
    """Return the exact source definition inventory; all classifications pending."""
    if unit_system not in CATALOG_SHA256:
        raise ValueError("unknown rock review unit system")
    catalog = _catalog(unit_system)
    digest = hashlib.sha256(_json(catalog).encode("utf-8")).hexdigest()
    if digest != CATALOG_SHA256[unit_system]:
        raise ValueError("rock source catalog drift; inventory review required")
    return {
        "schema": REVIEW_SCHEMA, "unit_system": unit_system,
        "catalog_sha256": digest, "rule_count": len(catalog),
        "rules": [{"source_definition": rule, "policy_classification": "pending_engineering_review"}
                  for rule in catalog],
        "engineering_eligibility": "not_evaluated",
    }


def review_dataset(dataset: dict) -> dict:
    """Join already computed source outcomes to pinned definitions, never recompute.

    A rule with no outcomes is explicitly absent; a rule with some outcomes
    does not assert expected-scope completeness. The source is not authenticated.
    """
    if dataset.get("schema") != {"name": SCHEMA_NAME, "version": SCHEMA_VERSION}:
        raise ValueError("unsupported rock source dataset schema")
    review = review_catalog(dataset["revision"]["unit_system"])
    expected = [r["source_definition"] for r in review["rules"]]
    if _json(dataset["rule_catalog"]) != _json(expected):
        raise ValueError("rock dataset catalog does not match pinned definitions")
    by_id = {r["rule_id"]: r for r in expected}
    observed = {rule_id: [] for rule_id in by_id}
    if not isinstance(dataset["outcomes"], list):
        raise ValueError("rock outcomes must be a list")
    seen = set()
    for outcome in dataset["outcomes"]:
        rule = by_id.get(outcome["rule_id"])
        if rule is None:
            raise ValueError("unknown rock outcome rule")
        for field in ("rule_version", "family", "legacy_key", "legacy_severity"):
            if _json(outcome[field]) != _json(rule[field]):
                raise ValueError(f"rock outcome metadata mismatch: {field}")
        if outcome["result"] not in RESULTS or outcome["applicability"] not in APPLICABILITY:
            raise ValueError("unknown rock source outcome vocabulary")
        if not isinstance(outcome["scope"], dict) or not isinstance(outcome["evidence"], dict):
            raise ValueError("rock outcome requires structured scope and evidence")
        if not isinstance(outcome["reason"], str) or not outcome["reason"]:
            raise ValueError("rock outcome requires source reason")
        scope_key = (rule["rule_id"], _json(outcome["scope"]))
        if scope_key in seen:
            raise ValueError("duplicate rock outcome scope")
        seen.add(scope_key)
        observed[rule["rule_id"]].append(deepcopy(outcome))

    missing = []
    for item in review["rules"]:
        rule_id = item["source_definition"]["rule_id"]
        outcomes = observed[rule_id]
        item["outcomes"] = outcomes
        item["observed_result_counts"] = {r: 0 for r in RESULTS}
        item["observed_result_counts"].update(Counter(o["result"] for o in outcomes))
        item["coverage"] = "outcomes_present" if outcomes else "no_outcomes"
        if not outcomes:
            missing.append(rule_id)
    review.update(
        revision=deepcopy(dataset["revision"]),
        source_fingerprint=deepcopy(dataset["stored_source_fingerprint"]),
        source_scope_gaps=deepcopy(dataset["scope_gaps"]),
        outside_catalog_sections={name: "present" if name in dataset else "absent"
                                for name in OUTSIDE_CATALOG_SECTIONS},
        rules_without_outcomes=missing,
        observed_outcome_count=sum(len(outcomes) for outcomes in observed.values()),
        expected_scope_completeness="not_evaluated",
    )
    _json(review)
    return review
