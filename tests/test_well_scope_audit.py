"""Source-instance audit checked against the real well dataset builder."""
import copy
import unittest
from collections import Counter
from unittest.mock import patch

from arsnt.validators.well_policy_review import review_catalog, review_dataset
from arsnt.validators.well_qc_dataset import build
from arsnt.validators.well_scope_audit import audit_stored_scopes


def source(*, geo=True, wells=True, unit="METRIC", version=0):
    header = dict(id=4, well_model_id=2, model_name="W", version=version,
                  status="draft", unit_system=unit, origin="built",
                  geo_version_id=3 if geo else None, start_date="2025-01-01")
    geo_revision = dict(version_id=3, model_name="G", version=0, status="draft",
                        unit_system=unit, nx=10, ny=10, nz=5) if geo else None
    tables = dict(well_groups=[], wells=[], well_trajectory=[],
                  well_completions=[], well_events=[], well_econ_limits=[])
    if wells:
        tables["wells"] = [dict(well_name=name, well_type="PRODUCER",
                                preferred_phase="OIL", group_name="G")
                           for name in ("P1", "P2")]
    return header, geo_revision, tables


def record(h, g, t):
    dataset = build(h, g, copy.deepcopy(t))
    return dataset, audit_stored_scopes(h, g, t, dataset)


def recount(dataset):
    counts = Counter(row["status"] for row in dataset["well_checks"]["checks"])
    dataset["well_checks"]["counts"] = {name: counts[name] for name in ("pass", "warn", "fail")}


def ids(rows):
    return {(r["review_id"].rsplit(".", 1)[-1], r["scope"].get("well_name")) for r in rows}


class WellScopeAuditTests(unittest.TestCase):
    def test_all_eight_definitions_with_actual_builder_and_both_units(self):
        for unit in ("METRIC", "FIELD"):
            with self.subTest(unit=unit):
                h, g, t = source(unit=unit)
                t["well_trajectory"] = [dict(well_name="P1", md=100, tvd=90)]
                t["well_completions"] = [dict(well_name="P1", i=11, k1=1,
                                               top_md=200, bottom_md=100, diameter=0)]
                t["well_events"] = [dict(well_name="P1", event_date="2025-01-01",
                                          mode="HISTORY", control="RATE"),
                                    dict(well_name="GHOST", event_date="2025-01-01")]
                ds, report = record(h, g, t)
                self.assertEqual(report["source_scope_coverage"], "exact_match")
                self.assertEqual(report["audited_definition_count"], 8)
                self.assertEqual(report["expected_count"], 8)
                self.assertEqual(set(report["expected_by_rule"].values()), {1})
                for row in report["matched_observations"]:
                    scope_name = row["scope"].get("well_name")
                    check = row["review_id"].rsplit(".", 1)[-1]
                    observed = next(r for r in ds["well_checks"]["checks"]
                                    if r["check"] == check and r["well_name"] == scope_name)
                    self.assertEqual((row["status"], row["detail"]), (observed["status"], observed["detail"]))
                self.assertEqual(report["engineering_eligibility"], "not_evaluated")
                self.assertEqual(report["full_policy_scope_completeness"], "not_evaluated")

    def test_empty_and_registered_well_without_records(self):
        for wells in (False, True):
            with self.subTest(wells=wells):
                h, g, t = source(wells=wells)
                ds, report = record(h, g, t)
                self.assertEqual(report["source_scope_coverage"], "exact_match")
                self.assertEqual(report["expected_count"], 0)
                self.assertEqual(ds["well_checks"]["status"], "available" if wells else "not_available")
                self.assertEqual(report["engineering_eligibility"], "not_evaluated")

    def test_optional_sparse_completion_fields_and_typed_numeric_diameter(self):
        h, g, t = source()
        t["well_completions"] = [
            dict(well_name="P1", top_md=0, diameter=True),
            dict(well_name="P2", j=1, diameter="0.2"),
        ]
        _, report = record(h, g, t)
        self.assertEqual(ids(report["matched_observations"]),
                         {("completion_md_bounds", "P1"), ("completion_ijk_bounds", "P2")})
        t["well_completions"].append(dict(well_name="P2", diameter=0))
        _, report = record(h, g, t)
        self.assertIn(("completion_diameter_positive", "P2"), ids(report["matched_observations"]))
        self.assertEqual(report["expected_count"], 3)

    def test_optional_dates_and_unknown_names(self):
        h, g, t = source()
        t["well_events"] = [dict(well_name="P1", event_date="  "),
                            dict(well_name="P2", event_date=0),
                            dict(well_name="ghost", event_date="2025-01-01"),
                            dict(well_name="GHOST", event_date="2025-01-01")]
        _, report = record(h, g, t)
        self.assertEqual(ids(report["matched_observations"]),
                         {("event_control_consistency", "P1"), ("event_control_consistency", "P2"),
                          ("event_well_reference", None)})
        t["well_events"].append(dict(well_name="P2", event_date=" 2025-01-02 "))
        _, report = record(h, g, t)
        self.assertIn(("event_date_uniqueness", "P2"), ids(report["matched_observations"]))
        # Source's no-wells early return suppresses all checks, even when
        # corrupt unknown event rows remain in the independent capture.
        t["wells"] = []
        _, report = record(h, g, t)
        self.assertEqual(report["expected_count"], 0)

    def test_orphan_trajectory_and_completion_not_registered_scope(self):
        h, g, t = source()
        t["well_trajectory"] = [dict(well_name="Ghost", md=100, tvd=100)]
        t["well_completions"] = [dict(well_name="Ghost", i=2, diameter=.3)]
        _, report = record(h, g, t)
        self.assertEqual(report["source_scope_coverage"], "exact_match")
        self.assertEqual(report["expected_count"], 0)

    def test_missing_and_same_count_substitution(self):
        h, g, t = source()
        t["well_trajectory"] = [dict(well_name="P1", md=100, tvd=90)]
        ds, _ = record(h, g, t)
        row = next(row for row in ds["well_checks"]["checks"] if row["check"] == "md_monotonic")
        row["well_name"] = "P2"
        report = audit_stored_scopes(h, g, t, ds)
        self.assertEqual(report["expected_count"], report["observed_count"])
        self.assertEqual(report["source_scope_coverage"], "mismatch")
        self.assertEqual(ids(report["missing"]), {("md_monotonic", "P1")})
        self.assertEqual(ids(report["unexpected"]), {("md_monotonic", "P2")})
        ds["well_checks"]["checks"] = []
        recount(ds)
        report = audit_stored_scopes(h, g, t, ds)
        self.assertEqual(ids(report["missing"]), {("md_monotonic", "P1"), ("tvd_le_md", "P1")})

    def test_additional_violation_and_omitted_expected_revision_outcome(self):
        h, g, t = source()
        ds, _ = record(h, g, t)
        ds["well_checks"]["checks"].append(dict(area="events", check="event_well_reference",
                                                well_name=None, status="fail", detail="unexpected"))
        recount(ds)
        self.assertEqual(ids(audit_stored_scopes(h, g, t, ds)["unexpected"]),
                         {("event_well_reference", None)})
        # Change only the independent capture; reference is now expected.
        t["well_events"] = [dict(well_name="GHOST")]
        ds["well_checks"]["checks"] = []
        recount(ds)
        self.assertEqual(ids(audit_stored_scopes(h, g, t, ds)["missing"]),
                         {("event_well_reference", None)})

    def test_independent_capture_source_change(self):
        h, g, t = source()
        t["well_completions"] = [dict(well_name="P1", diameter=0)]
        ds, _ = record(h, g, t)
        t["well_completions"][0]["well_name"] = "P2"
        report = audit_stored_scopes(h, g, t, ds)
        self.assertEqual(ids(report["missing"]), {("completion_diameter_positive", "P2")})
        self.assertEqual(ids(report["unexpected"]), {("completion_diameter_positive", "P1")})

    def test_revision_and_geo_mismatch_rejected(self):
        h, g, t = source()
        ds, _ = record(h, g, t)
        for key, value in (("id", 5), ("well_model_id", 3), ("version", True),
                           ("version", -1), ("unit_system", "FIELD"), ("geo_version_id", 9)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                audit_stored_scopes({**h, key: value}, g, t, ds)
        for changed in ({**g, "version_id": 2}, {**g, "nx": 20}, None):
            with self.subTest(geo=changed), self.assertRaises(ValueError):
                audit_stored_scopes(h, changed, t, ds)
        ds["revision"]["version_id"] = True
        with self.assertRaises(ValueError):
            audit_stored_scopes(h, g, t, ds)

    def test_unresolved_or_absent_geometry_not_inferred(self):
        for linked in (False, True):
            h, _, t = source(geo=linked)
            t["well_completions"] = [dict(well_name="P1", i=1000)]
            _, report = record(h, None, t)
            self.assertEqual(report["source_scope_coverage"], "exact_match")
            self.assertEqual(report["expected_count"], 1)
            self.assertEqual(report["engineering_eligibility"], "not_evaluated")

    def test_capture_and_observed_malformed_or_duplicate_refused(self):
        h, g, t = source()
        t["well_trajectory"] = [dict(well_name="P1", md=100, tvd=90)]
        ds, _ = record(h, g, t)
        bad_captures = [{k: v for k, v in t.items() if k != "well_groups"},
                        {**t, "well_events": [{"event_date": "x"}]},
                        {**t, "wells": t["wells"] + [dict(t["wells"][0])]},
                        {**t, "wells": t["wells"][:1]}]
        for capture in bad_captures:
            with self.subTest(capture=capture), self.assertRaises(ValueError):
                audit_stored_scopes(h, g, capture, ds)
        ds["well_checks"]["checks"].append(copy.deepcopy(ds["well_checks"]["checks"][0]))
        recount(ds)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit_stored_scopes(h, g, t, ds)

    def test_catalog_definition_or_review_version_change_refused(self):
        h, g, t = source()
        ds, _ = record(h, g, t)
        report = review_dataset(ds)
        for replacement in (report["rules"][:-1], report["rules"] + [report["rules"][0]],
                            [{**report["rules"][0], "review_version": 2}, *report["rules"][1:]]):
            with patch("arsnt.validators.well_scope_audit.review_dataset",
                       return_value={**report, "rules": replacement}):
                with self.assertRaisesRegex(ValueError, "catalog"):
                    audit_stored_scopes(h, g, t, ds)

    def test_determinism_non_mutation_and_notebook_exclusion(self):
        h, g, t = source()
        t["well_events"] = [dict(well_name="P2", event_date="x")]
        ds = build(h, g, copy.deepcopy(t),
                   qc_summary={"status": "available", "findings": [
                       {"area": "unrelated", "check": "notebook", "status": "fail"}]})
        before = copy.deepcopy((h, g, t, ds))
        report = audit_stored_scopes(h, g, t, ds)
        self.assertEqual((h, g, t, ds), before)
        self.assertEqual(report["excluded_source_families"], ["legacy_validator", "recorded_notebook"])
        self.assertEqual(report["expected_count"], 2)
        self.assertEqual(report["audited_definition_count"], len(review_catalog()["rules"]))
        ds["well_checks"]["checks"].reverse()
        self.assertEqual(audit_stored_scopes(h, g, t, ds), report)


if __name__ == "__main__":
    unittest.main()
