"""All pinned Rock/SCAL source scopes versus the real dataset builder."""
import copy
import unittest

from arsnt.validators.rock_qc_dataset import build
from arsnt.validators.rock_regions import ArrayRead
from arsnt.validators.rock_scope_audit import audit_all_source_scopes, audit_stored_scopes
from tests.test_rock_scope_audit import source


def result(h, t, props=None, reads=None):
    ds = build(h, props or {}, t, reads)
    return ds, audit_all_source_scopes(h, t, ds)


def region_property(keyword, *, file):
    return dict(keyword=keyword, file_id=1 if file else None,
                const_value=None if file else 1, file_kind="property" if file else None,
                sha256="a" * 64 if file else None, size_bytes=8 if file else None,
                min_value=1, max_value=1, path="/unused")


class RockAllScopes(unittest.TestCase):
    def test_both_stored_families_and_units(self):
        for unit in ("METRIC", "FIELD"):
            for family2 in (False, True):
                with self.subTest(unit=unit, family2=family2):
                    h, t = source(unit, family2=family2)
                    ds, report = result(h, t)
                    self.assertEqual(report["schema"], "arsnt.rock_scope_audit.v2")
                    self.assertEqual(report["source_scope_coverage"], "exact_match")
                    self.assertEqual(report["expected_by_family"]["region"], 18)
                    self.assertEqual(report["expected_by_family"]["notebook"], 10)
                    self.assertEqual(report["expected_count"], len(ds["outcomes"]))
                    self.assertEqual(report["excluded_rule_ids"], [])
                    self.assertEqual(report["full_policy_scope_completeness"], "not_evaluated")
                    self.assertEqual(report["engineering_eligibility"], "not_evaluated")
                    self.assertEqual(audit_stored_scopes(h, t, ds)["schema"], "arsnt.rock_scope_audit.v1")

    def test_empty_has_global_notebook_and_fixed_region_scopes(self):
        h, t = source(populated=False)
        ds, report = result(h, t)
        self.assertEqual(report["source_scope_coverage"], "exact_match")
        self.assertEqual(report["expected_by_family"]["notebook"], 1)
        self.assertEqual(report["expected_count"], 49)
        self.assertEqual(next(o for o in ds["outcomes"] if o["rule_id"] ==
                              "rock.notebook.scal.swof_present")["result"], "fail")

    def test_region_states_do_not_change_expected_instances(self):
        h, t = source()
        props = {"SATNUM": region_property("SATNUM", file=True),
                 "ROCKNUM": region_property("ROCKNUM", file=False)}
        for read in (None, ArrayRead("unavailable", "file_missing"),
                     ArrayRead("refused", "hash_mismatch"),
                     ArrayRead("verified", "registered_bytes_match", (1.,) * 8),
                     ArrayRead("verified", "registered_bytes_match", (1.,))):
            with self.subTest(read=read):
                ds, report = result(h, t, props, {} if read is None else {"SATNUM": read})
                self.assertEqual(report["expected_by_family"]["region"], 18)
                self.assertEqual(report["source_scope_coverage"], "exact_match")
                if read is None or read.state == "refused":
                    self.assertTrue(any(o["rule_id"] == "rock.region.satnum.array_read"
                                        for o in report["matched_unresolved"]))

    def test_mixed_family_gas_only_and_invalid_keys(self):
        h, t = source()
        t["sgof"] = [dict(version_id=1, satnum=9, sg=0., krg=0., krog=1., pcog=0.)]
        t["swof"].append(dict(version_id=1, satnum=-2, sw=.5, krw=.5, krow=.5, pcow=0.))
        t["swfn"] = [dict(version_id=1, satnum=10, sw=.4, krw=0., pcow=0.)]
        ds, report = result(h, t)
        self.assertEqual(report["source_scope_coverage"], "exact_match")
        self.assertEqual(report["expected_by_family"]["notebook"], 10)

    def test_family2_missing_sof3_and_gas_only(self):
        h, t = source(family2=True)
        t["sof3"] = []
        t["sgfn"] = [dict(version_id=1, satnum=9, sg=0., krg=0., pcog=0.)]
        ds, report = result(h, t)
        self.assertEqual(report["source_scope_coverage"], "exact_match")
        self.assertEqual(report["expected_by_family"]["notebook"], 10)

    def test_invalid_water_input_still_emits_four_unresolved(self):
        h, t = source()
        t["swof"][0]["krw"] = None
        ds, report = result(h, t)
        self.assertEqual(report["source_scope_coverage"], "exact_match")
        self.assertEqual(sum(x["rule_id"].startswith("rock.notebook.scal.")
                             for x in report["matched_unresolved"]), 4)

    def test_typed_rock_key_and_missing_compressibility(self):
        h, t = source()
        t["rock"].append(dict(version_id=1, region=-2, p_ref=260., cr=None))
        ds, report = result(h, t)
        self.assertEqual(report["source_scope_coverage"], "exact_match")
        self.assertEqual(report["expected_by_family"]["notebook"], 11)
        self.assertTrue(any(x["rule_id"] == "rock.notebook.rock.cr_range"
                            for x in report["matched_unresolved"]))

    def test_missing_region_and_equal_count_notebook_substitution(self):
        h, t = source()
        ds = build(h, {}, t)
        region = next(o for o in ds["outcomes"] if o["rule_id"] == "rock.region.satnum.array_read")
        region["scope"]["keyword"] = "ROCKNUM"
        notebook = next(o for o in ds["outcomes"] if o["rule_id"] == "rock.notebook.scal.pcow_trend")
        notebook["scope"]["satnum"] = {"kind": "integer", "value": "17"}
        report = audit_all_source_scopes(h, t, ds)
        self.assertEqual(report["expected_count"], report["observed_count"])
        self.assertEqual(report["source_scope_coverage"], "mismatch")
        self.assertEqual(len(report["missing"]), 2)
        self.assertEqual(len(report["unexpected"]), 2)
        self.assertEqual(audit_stored_scopes(h, t, ds)["stored_scope_coverage"], "exact_match")

    def test_missing_all_additional_families(self):
        h, t = source()
        ds = build(h, {}, t)
        ds["outcomes"] = [o for o in ds["outcomes"] if o["family"] not in ("region", "notebook")]
        report = audit_all_source_scopes(h, t, ds)
        self.assertEqual(len(report["missing"]), 28)
        self.assertEqual(report["source_scope_coverage"], "mismatch")

    def test_real_water_key_needs_independent_integer_seed(self):
        h, t = source()
        for row in t["swof"]:
            if row["satnum"] == 3:
                row["satnum"] = 3.0
        ds, report = result(h, t)
        self.assertEqual(report["source_scope_coverage"], "exact_match")
        self.assertEqual(report["expected_by_family"]["notebook"], 6)
        t["sgof"] = [dict(version_id=1, satnum=3, sg=0., krg=0., krog=1., pcog=0.)]
        ds, report = result(h, t)
        self.assertEqual(report["source_scope_coverage"], "exact_match")
        self.assertEqual(report["expected_by_family"]["notebook"], 10)

    def test_no_mutation_and_duplicate_rejection(self):
        h, t = source()
        ds = build(h, {}, t)
        before = copy.deepcopy((h, t, ds))
        audit_all_source_scopes(h, t, ds)
        self.assertEqual((h, t, ds), before)
        ds["outcomes"].append(copy.deepcopy(next(o for o in ds["outcomes"] if o["family"] == "notebook")))
        with self.assertRaises(ValueError):
            audit_all_source_scopes(h, t, ds)


if __name__ == "__main__":
    unittest.main()
