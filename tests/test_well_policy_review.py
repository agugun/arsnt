"""Audit and review mapping of the actual pure well dataset source."""
import ast
import copy
import hashlib
import inspect
import json
import unittest

from arsnt.validators.well_policy_review import (
    RULES, SOURCE_FUNCTION_SHA256, review_catalog, review_dataset,
)
from arsnt.validators.well_qc_dataset import build, evaluate_well_checks


def source(*, wells=True, invalid=False, geo=True, notebook=None):
    header = dict(id=1, well_model_id=1, model_name="W", version=1, status="draft",
                  unit_system="METRIC", origin="import", geo_version_id=3 if geo else None)
    rows = [dict(well_name=name, well_type="PRODUCER", preferred_phase="OIL", group_name="G")
            for name in ("P1", "P2")] if wells else []
    tables = dict(wells=rows, well_groups=[], well_trajectory=[], well_completions=[],
                  well_events=[], well_econ_limits=[])
    if wells:
        tables["well_trajectory"] = [dict(well_name="P1", md=100, tvd=90),
                                     dict(well_name="P1", md=200, tvd=210 if invalid else 190)]
        tables["well_completions"] = [dict(well_name="P1", i=20 if invalid else 2, j=2,
                                           k1=1, k2=2, top_md=90 if invalid else 100,
                                           bottom_md=200, diameter=0 if invalid else 0.2)]
        tables["well_events"] = [dict(well_name="P1", event_date="2025-01-01", mode="HISTORY",
                                      status="OPEN", control="RATE" if invalid else "ORAT", oil_rate=10)]
        if invalid:
            tables["well_events"] += [dict(tables["well_events"][0]),
                                       dict(well_name="UNKNOWN", event_date="2025-01-01",
                                            mode="HISTORY", status="OPEN", control="ORAT")]
    return build(header, dict(nx=10, ny=10, nz=5) if geo else None, tables, notebook)


def by_check(report, name):
    return next(r for r in report["rules"] if r["check"] == name)


class WellPolicyReviewTests(unittest.TestCase):
    def test_exact_source_pin_and_emitted_keys(self):
        text = inspect.getsource(evaluate_well_checks)
        self.assertEqual(hashlib.sha256(text.encode("utf-8")).hexdigest(), SOURCE_FUNCTION_SHA256)
        calls = [n for n in ast.walk(ast.parse(text))
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_add"]
        keys = {(n.args[0].value, n.args[1].value) for n in calls}
        self.assertEqual(keys, {(r.area, r.check) for r in RULES})
        self.assertEqual(len(keys), 8)
        self.assertEqual({r["policy_classification"] for r in review_catalog()["rules"]},
                         {"pending_engineering_review"})

    def test_observed_results_exact_no_new_judgment(self):
        for invalid in (False, True):
            ds = source(invalid=invalid)
            report = review_dataset(ds)
            for item in report["rules"]:
                self.assertEqual(item["outcomes"], [row for row in ds["well_checks"]["checks"]
                                                   if (row["area"], row["check"]) == (item["area"], item["check"])])
            self.assertEqual(report["observed_result_counts"], ds["well_checks"]["counts"])
            self.assertEqual(report["engineering_eligibility"], "not_evaluated")
            self.assertEqual(report["expected_scope_completeness"], "not_evaluated")
            json.dumps(report, allow_nan=False)

    def test_absent_scope_not_a_pass_or_applicability_claim(self):
        report = review_dataset(source())
        item = by_check(report, "md_monotonic")
        self.assertEqual(item["scopes_without_outcomes"], ["P2"])
        self.assertEqual(item["observed_result_counts"]["pass"], 1)
        self.assertEqual(item["coverage"], "outcomes_present")
        item = by_check(report, "event_well_reference")
        self.assertEqual(item["scopes_without_outcomes"], [None])
        self.assertEqual(item["coverage"], "no_outcomes")
        self.assertEqual(item["observed_result_counts"]["pass"], 0)

    def test_violation_only_and_warning(self):
        report = review_dataset(source(invalid=True))
        self.assertEqual(by_check(report, "event_well_reference")["observed_result_counts"]["fail"], 1)
        self.assertEqual(by_check(report, "event_control_consistency")["observed_result_counts"]["warn"], 1)
        self.assertEqual(by_check(report, "event_date_uniqueness")["observed_result_counts"]["warn"], 1)
        self.assertEqual(by_check(report, "completion_diameter_positive")["observed_result_counts"]["fail"], 1)

    def test_no_wells(self):
        report = review_dataset(source(wells=False))
        self.assertEqual(report["source_status"], "not_available")
        self.assertEqual(len(report["rules_without_outcomes"]), 8)
        self.assertEqual(by_check(report, "md_monotonic")["coverage"], "no_stored_well_scopes")
        self.assertEqual(by_check(report, "event_well_reference")["coverage"], "no_outcomes")

    def test_source_geometry_not_invented(self):
        report = review_dataset(source(geo=False))
        self.assertIn("linked dimension if present", by_check(report, "completion_ijk_bounds")["criterion"])
        self.assertIsNone(report["revision"]["geo_revision"])
        self.assertEqual(report["expected_scope_completeness"], "not_evaluated")

    def test_notebook_diagnostics_kept_separate(self):
        notebook = {"status": "available", "findings": [{"area": "events", "check": "new",
                    "status": "fail", "detail": "source notebook"}], "reason": None}
        report = review_dataset(source(notebook=notebook))
        self.assertEqual(report["recorded_notebook_summary"]["mapping"], "outside_review_catalog")
        self.assertEqual(report["recorded_notebook_summary"]["findings"], notebook["findings"])
        self.assertEqual(report["observed_result_counts"]["fail"], 0)

    def test_unknown_metadata_scope_and_status_refused(self):
        for field, value in (("area", "other"), ("check", "new"), ("well_name", "GHOST"),
                             ("status", "warn"), ("detail", None)):
            with self.subTest(field=field):
                ds = source()
                ds["well_checks"]["checks"][0][field] = value
                with self.assertRaises(ValueError):
                    review_dataset(ds)

    def test_duplicate_scope_and_count_mismatch_refused(self):
        ds = source()
        ds["well_checks"]["checks"].append(copy.deepcopy(ds["well_checks"]["checks"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            review_dataset(ds)
        ds = source()
        ds["well_checks"]["counts"]["fail"] += 1
        with self.assertRaisesRegex(ValueError, "counts"):
            review_dataset(ds)

    def test_source_immutable_in_projection_schema_drift_refused(self):
        ds = source()
        original = copy.deepcopy(ds)
        report = review_dataset(ds)
        by_check(report, "md_monotonic")["outcomes"][0]["detail"] = "changed"
        self.assertEqual(ds, original)
        ds["schema"]["version"] = 2
        with self.assertRaisesRegex(ValueError, "schema"):
            review_dataset(ds)


if __name__ == "__main__":
    unittest.main()
