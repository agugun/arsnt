"""Review mapping against real in-memory rock source projection; no gate."""
import copy
import json
import unittest
from collections import Counter

from arsnt.validators.rock_policy_review import review_catalog, review_dataset
from arsnt.validators.rock_qc_dataset import TABLES, build


def dataset(unit="METRIC", *, populated=True, family2=False):
    header = dict(id=1, res_model_id=1, version=1, unit_system=unit, geo_version_id=1,
                  origin="import", model_name="R", status="draft", rock_selector="PVTNUM",
                  grid_cells=8)
    tables = {t: [] for t in TABLES}
    if populated:
        for sw, krw, krow, pcow in [(0.2, 0., 1., 3.), (0.8, 0.5, 0., 0.)]:
            if family2:
                tables["swfn"].append(dict(version_id=1, satnum=1, sw=sw, krw=krw, pcow=pcow))
            else:
                tables["swof"].append(dict(version_id=1, satnum=1, sw=sw, krw=krw, krow=krow, pcow=pcow))
        if family2:
            tables["sof3"] = [dict(version_id=1, satnum=1, so=s, krow=k, krog=k)
                              for s, k in [(0., 0.), (0.8, 1.)]]
        tables["rock"] = [dict(version_id=1, region=1, p_ref=260., cr=0.000045)]
    return build(header, {}, tables)


class RockReviewTests(unittest.TestCase):
    def test_pinned_inventory(self):
        for unit in ("METRIC", "FIELD"):
            with self.subTest(unit=unit):
                report = review_catalog(unit)
                self.assertEqual(report["rule_count"], 86)
                self.assertEqual(Counter(r["source_definition"]["family"] for r in report["rules"]),
                                 dict(table=32, numeric=19, region=18, region_key=6, notebook=6, presence=5))
                self.assertEqual({r["policy_classification"] for r in report["rules"]},
                                 {"pending_engineering_review"})

    def test_preserves_exact_source_for_both_families_and_units(self):
        for unit in ("METRIC", "FIELD"):
            for family2 in (False, True):
                with self.subTest(unit=unit, family2=family2):
                    ds = dataset(unit, family2=family2)
                    report = review_dataset(ds)
                    self.assertEqual(report["engineering_eligibility"], "not_evaluated")
                    self.assertEqual(report["expected_scope_completeness"], "not_evaluated")
                    self.assertEqual(report["observed_outcome_count"], len(ds["outcomes"]))
                    self.assertEqual(report["source_scope_gaps"], ds["scope_gaps"])
                    for item in report["rules"]:
                        source = item["source_definition"]
                        self.assertIn(source, ds["rule_catalog"])
                        self.assertEqual(item["outcomes"], [o for o in ds["outcomes"]
                                                            if o["rule_id"] == source["rule_id"]])
                    json.dumps(report, allow_nan=False)

    def test_missing_outcome_not_pass(self):
        ds = dataset(populated=False)
        ds["outcomes"] = []
        report = review_dataset(ds)
        self.assertEqual(len(report["rules_without_outcomes"]), 86)
        self.assertTrue(all(item["coverage"] == "no_outcomes" for item in report["rules"]))
        self.assertTrue(all(item["observed_result_counts"]["pass"] == 0 for item in report["rules"]))

    def test_empty_table_and_failed_presence_retained(self):
        report = review_dataset(dataset(populated=False))
        by_id = {item["source_definition"]["rule_id"]: item for item in report["rules"]}
        self.assertEqual(by_id["rock.presence.rock"]["observed_result_counts"]["fail"], 1)
        self.assertEqual(by_id["rock.numeric.rock.p_ref"]["observed_result_counts"]["not_evaluated"], 1)

    def test_mismatch_refusal(self):
        for field, value in (("rule_id", "unmapped.rule"), ("rule_version", 99), ("family", "other"),
                             ("legacy_severity", "made-up"), ("result", "warn"), ("scope", [])):
            with self.subTest(field=field):
                ds = dataset()
                ds["outcomes"][0][field] = value
                with self.assertRaises(ValueError):
                    review_dataset(ds)

    def test_duplicate_scope_refused(self):
        ds = dataset()
        ds["outcomes"].append(copy.deepcopy(ds["outcomes"][0]))
        with self.assertRaises(ValueError):
            review_dataset(ds)

    def test_catalog_drift_and_schema_refused(self):
        ds = dataset()
        ds["rule_catalog"][0]["definition"]["criterion"] = "changed criterion"
        with self.assertRaises(ValueError):
            review_dataset(ds)
        ds = dataset()
        ds["schema"]["version"] = 99
        with self.assertRaises(ValueError):
            review_dataset(ds)

    def test_source_not_mutated_or_aliased(self):
        ds = dataset()
        original = copy.deepcopy(ds)
        report = review_dataset(ds)
        next(x for x in report["rules"] if x["outcomes"])["outcomes"][0]["evidence"].clear()
        self.assertEqual(ds, original)


if __name__ == "__main__":
    unittest.main()
