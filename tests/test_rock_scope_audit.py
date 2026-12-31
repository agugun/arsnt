"""Exact source-instance audit against actual Rock QC builder."""
import copy
import unittest

from arsnt.validators.rock_qc_dataset import TABLES, build
from arsnt.validators.rock_scope_audit import audit_stored_scopes


def source(unit="METRIC", *, family2=False, populated=True):
    header = dict(id=1, res_model_id=2, version=1, unit_system=unit, geo_version_id=3,
                  origin="imported", model_name="R", status="draft", rock_selector="PVTNUM",
                  grid_cells=8)
    tables = {t: [] for t in TABLES}
    if populated:
        for region in (1, 3):
            for sw, krw, krow, pcow in [(0.2, 0., 1., 3.), (0.8, 0.5, 0., 0.)]:
                if family2:
                    tables["swfn"].append(dict(version_id=1, satnum=region, sw=sw, krw=krw, pcow=pcow))
                else:
                    tables["swof"].append(dict(version_id=1, satnum=region, sw=sw, krw=krw, krow=krow, pcow=pcow))
            if family2:
                tables["sof3"] += [dict(version_id=1, satnum=region, so=s, krow=k, krog=k)
                                   for s, k in [(0., 0.), (0.8, 1.)]]
        tables["rock"] = [dict(version_id=1, region=1, p_ref=260., cr=0.000045)]
    return header, tables


class RockScopeTests(unittest.TestCase):
    def test_exact_groups_both_units_and_families(self):
        for unit in ("METRIC", "FIELD"):
            for family2 in (False, True):
                with self.subTest(unit=unit, family2=family2):
                    h, t = source(unit, family2=family2)
                    ds = build(h, {}, t)
                    report = audit_stored_scopes(h, t, ds)
                    self.assertEqual(report["stored_scope_coverage"], "exact_match")
                    self.assertEqual(report["expected_count"], 30 + (24 if family2 else 14))
                    self.assertEqual(len(report["excluded_rule_ids"]), 24)
                    self.assertEqual(report["full_policy_scope_completeness"], "not_evaluated")
                    self.assertEqual(report["engineering_eligibility"], "not_evaluated")

    def test_same_count_substitution_is_not_exact(self):
        h, t = source()
        ds = build(h, {}, t)
        outcome = next(o for o in ds["outcomes"] if o["rule_id"] == "rock.table.swof.min_rows")
        outcome["scope"]["satnum"]["value"] = "9"
        report = audit_stored_scopes(h, t, ds)
        self.assertEqual(report["expected_count"], report["observed_count"])
        self.assertEqual(report["stored_scope_coverage"], "mismatch")
        self.assertEqual(len(report["missing"]), 1)
        self.assertEqual(len(report["unexpected"]), 1)

    def test_missing_aggregate_and_group(self):
        h, t = source()
        ds = build(h, {}, t)
        for rule in ("rock.numeric.rock.cr", "rock.table.swof.min_rows"):
            ds["outcomes"].remove(next(o for o in ds["outcomes"] if o["rule_id"] == rule))
        report = audit_stored_scopes(h, t, ds)
        self.assertEqual({r["rule_id"] for r in report["missing"]},
                         {"rock.numeric.rock.cr", "rock.table.swof.min_rows"})

    def test_empty_tables_do_not_become_applicable_passes(self):
        h, t = source(populated=False)
        ds = build(h, {}, t)
        report = audit_stored_scopes(h, t, ds)
        self.assertEqual(report["expected_count"], 30)
        self.assertEqual(report["stored_scope_coverage"], "exact_match")
        self.assertEqual(len(report["matched_unresolved"]), 25)
        self.assertEqual(report["engineering_eligibility"], "not_evaluated")

    def test_mixed_and_invalid_region_groups_retained(self):
        h, t = source()
        t["swfn"] = [dict(version_id=1, satnum=-2, sw=0.2, krw=0., pcow=1.)]
        ds = build(h, {}, t)
        report = audit_stored_scopes(h, t, ds)
        self.assertEqual(report["stored_scope_coverage"], "exact_match")
        self.assertTrue(any(r["rule_id"] == "rock.table.swfn.min_rows" for r in report["matched_unresolved"]))

    def test_capture_structure_and_exact_revision_refused(self):
        h, t = source()
        ds = build(h, {}, t)
        for changed in ({**h, "id": 2}, {**h, "id": True}, {**h, "unit_system": "FIELD"},
                        {**h, "geo_version_id": 9}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                audit_stored_scopes(changed, t, ds)
        for changed in ({k: v for k, v in t.items() if k != "rock"},
                        {**t, "rock": t["rock"] * 2},
                        {**t, "rock": [{**t["rock"][0], "version_id": 4}]},
                        {**t, "rock": [{"version_id": 1}]}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                audit_stored_scopes(h, changed, ds)

    def test_duplicate_observation_refused_and_no_mutation(self):
        h, t = source()
        ds = build(h, {}, t)
        before = copy.deepcopy((h, t, ds))
        report = audit_stored_scopes(h, t, ds)
        report["matched_unresolved"].clear()
        self.assertEqual((h, t, ds), before)
        ds["outcomes"].append(copy.deepcopy(ds["outcomes"][0]))
        with self.assertRaises(ValueError):
            audit_stored_scopes(h, t, ds)

    def test_excluded_observations_do_not_imply_full_coverage(self):
        h, t = source()
        ds = build(h, {}, t)
        ds["outcomes"] = [o for o in ds["outcomes"] if o["family"] not in ("region", "notebook")]
        report = audit_stored_scopes(h, t, ds)
        self.assertEqual(report["stored_scope_coverage"], "exact_match")
        self.assertEqual(len(report["excluded_rule_ids"]), 24)
        self.assertEqual(report["full_policy_scope_completeness"], "not_evaluated")

    def test_exact_typed_scope_and_extra_fields(self):
        h, t = source()
        for change in ({"satnum": {"kind": "real", "value": "1"}},
                       {"invented_scope": True}):
            with self.subTest(change=change):
                ds = build(h, {}, t)
                outcome = next(o for o in ds["outcomes"] if o["rule_id"] == "rock.table.swof.min_rows")
                outcome["scope"].update(change)
                report = audit_stored_scopes(h, t, ds)
                self.assertEqual(len(report["missing"]), 1)
                self.assertEqual(len(report["unexpected"]), 1)

    def test_legacy_metadata_and_rule_version_drift_refused(self):
        h, t = source()
        for field, value in (("rule_version", 2), ("legacy_severity", "changed")):
            ds = build(h, {}, t)
            ds["outcomes"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit_stored_scopes(h, t, ds)

    def test_independent_source_group_change_detected(self):
        h, t = source()
        ds = build(h, {}, t)
        for row in t["swof"]:
            if row["satnum"] == 3:
                row["satnum"] = 4
        report = audit_stored_scopes(h, t, ds)
        self.assertEqual(len(report["missing"]), 7)
        self.assertEqual(len(report["unexpected"]), 7)


if __name__ == "__main__":
    unittest.main()
