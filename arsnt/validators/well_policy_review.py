"""Review-only mapping of existing well dataset consistency diagnostics (#764).

Not a QC policy, a new validator, an authenticated receipt, or acceptance.
The source emits conditional checks; an omitted outcome is never a pass.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import asdict, dataclass
import json

from .well_qc_schema import SCHEMA_NAME, SCHEMA_VERSION

REVIEW_SCHEMA = "arsnt.well_policy_review.v1"
SOURCE = "arsnt/validators/well_qc_dataset.py:evaluate_well_checks"
# Test pin for the exact source function audited below. If the evaluator
# changes, re-audit this review inventory rather than silently changing policy.
SOURCE_FUNCTION_SHA256 = "07c3f6557c55012683a24c7af896885a62afc27f6a0bf9470f1d16427a490d06"


@dataclass(frozen=True)
class ReviewRule:
    area: str
    check: str
    scope: str
    possible_source_statuses: tuple[str, ...]
    criterion: str
    emission: str
    limitation: str


RULES = (
    ReviewRule("trajectory", "md_monotonic", "well", ("pass", "fail"),
               "MD must be numeric and strictly increase through supplied station order",
               "one outcome for a registered well with stored stations",
               "does not require stations for every well or check absolute MD range"),
    ReviewRule("trajectory", "tvd_le_md", "well", ("pass", "fail"),
               "numeric TVD must not exceed numeric MD + 1e-6 in stored length units",
               "one outcome for a registered well with stored stations",
               "missing/non-numeric TVD or invalid MD is skipped; pass does not establish TVD coverage"),
    ReviewRule("completions", "completion_md_bounds", "well", ("pass", "fail"),
               "top MD <= bottom MD; top >= minimum trajectory MD - 1e-6; bottom <= maximum trajectory MD + 1e-6",
               "one outcome if at least one completion MD endpoint is present",
               "trajectory comparisons only when valid trajectory MD bounds exist; endpoints can be absent"),
    ReviewRule("completions", "completion_ijk_bounds", "well", ("pass", "fail"),
               "k1 <= k2 when both exist; each supplied integer-converted index >= 1 and <= linked dimension if present",
               "one outcome if any completion I/J/K endpoint is present",
               "missing coordinates/dimensions are skipped; no active-cell or connection-factor validation"),
    ReviewRule("completions", "completion_diameter_positive", "well", ("pass", "fail"),
               "numeric supplied diameter > 0 in stored diameter units",
               "one outcome if at least one numeric completion diameter is present",
               "missing/non-numeric diameter skipped; no coverage or unit conversion asserted"),
    ReviewRule("events", "event_well_reference", "revision", ("fail",),
               "every event must refer to a stored registered well",
               "violation-only outcome, when wells exist and at least one unknown event well is found",
               "no outcome when references are valid, events absent or no wells exist; never infer pass"),
    ReviewRule("events", "event_control_consistency", "well", ("pass", "warn", "fail"),
               "negative numeric oil/water/gas/liquid rates, BHP or THP fail; injector ORAT/LRAT fails; "
               "producer RATE or otherwise OPEN with no control warns; failures take precedence",
               "one outcome for registered well with events",
               "missing/nonnumeric numeric inputs skipped; not exhaustive control, target or unit validation"),
    ReviewRule("events", "event_date_uniqueness", "well", ("pass", "warn"),
               "duplicate nonblank stripped date and uppercased mode pairs warn",
               "one outcome if at least one nonblank event date exists for a registered well",
               "blank dates skipped; no date parsing, chronological or schedule completeness check"),
)


def review_catalog() -> dict:
    """Expose audited source semantics with review-local IDs, not production rules."""
    return {
        "schema": REVIEW_SCHEMA, "source": SOURCE, "source_function_sha256": SOURCE_FUNCTION_SHA256,
        "rules": [{"review_id": f"well.source.{r.area}.{r.check}", "review_version": 1,
                   **asdict(r), "policy_classification": "pending_engineering_review"} for r in RULES],
        "engineering_eligibility": "not_evaluated",
        "expected_scope_completeness": "not_evaluated",
    }


def review_dataset(dataset: dict) -> dict:
    """Map exact observed source records; omitted well scopes remain unknown.

    Scope lists refer to stored wells, not rule-defined applicability. The
    supplied dataset is not authenticated, recomputed or judged.
    """
    schema = dataset.get("schema", {})
    if (not isinstance(schema, dict) or schema.get("name") != SCHEMA_NAME
            or type(schema.get("version")) is not int or schema["version"] != SCHEMA_VERSION):
        raise ValueError("unsupported well source dataset schema")
    names = [w["well_name"] for w in dataset["tables"]["wells"]]
    if any(not isinstance(name, str) or not name for name in names) or len(names) != len(set(names)):
        raise ValueError("invalid or duplicate stored well scope")
    names = sorted(names)
    source = dataset["well_checks"]
    if source["status"] not in ("available", "not_available"):
        raise ValueError("unknown well check source status")
    if not isinstance(source["checks"], list):
        raise ValueError("well check records must be a list")
    if source["status"] == "not_available" and source["checks"]:
        raise ValueError("unavailable well check source contains outcomes")
    if (source["status"] == "available") != bool(names):
        raise ValueError("well check source availability inconsistent with stored wells")

    by_key = {(r.area, r.check): r for r in RULES}
    observations = {key: {} for key in by_key}
    for row in source["checks"]:
        if not isinstance(row, dict) or set(row) != {"area", "check", "well_name", "status", "detail"}:
            raise ValueError("invalid well source check record")
        key = (row["area"], row["check"])
        rule = by_key.get(key)
        if rule is None:
            raise ValueError("unmapped well source check")
        name = row["well_name"]
        if (rule.scope == "revision" and name is not None
                or rule.scope == "well" and name not in names):
            raise ValueError("invalid well source check scope")
        if row["status"] not in rule.possible_source_statuses or not isinstance(row["detail"], str) or not row["detail"]:
            raise ValueError("invalid well source status or detail")
        if name in observations[key]:
            raise ValueError("duplicate well source check scope")
        observations[key][name] = deepcopy(row)
    counts = dict.fromkeys(("pass", "warn", "fail"), 0)
    counts.update(Counter(row["status"] for row in source["checks"]))
    if counts != source["counts"]:
        raise ValueError("well source counts inconsistent with observed checks")

    review = review_catalog()
    for item in review["rules"]:
        observed = observations[item["area"], item["check"]]
        population = names if item["scope"] == "well" else [None]
        # For each stored well or revision scope, list presence only; this
        # is intentionally not an expected-applicable scope calculation.
        item["outcomes"] = [observed[name] for name in population if name in observed]
        item["scopes_without_outcomes"] = [name for name in population if name not in observed]
        item["coverage"] = ("outcomes_present" if observed else
                            "no_outcomes" if population else "no_stored_well_scopes")
        item["observed_result_counts"] = {s: 0 for s in counts}
        item["observed_result_counts"].update(Counter(row["status"] for row in observed.values()))
    review.update(
        revision=deepcopy(dataset["revision"]),
        source_fingerprint=deepcopy(dataset["stored_source_fingerprint"]),
        source_status=source["status"],
        source_reason=source["reason"],
        source_scope_gaps=deepcopy(dataset["scope_gaps"]),
        observed_result_counts=counts,
        rules_without_outcomes=[r["review_id"] for r in review["rules"] if not r["outcomes"]],
        recorded_notebook_summary={**deepcopy(dataset["qc_summary"]),
                                   "mapping": "outside_review_catalog"},
    )
    json.dumps(review, sort_keys=True, allow_nan=False)
    return review
