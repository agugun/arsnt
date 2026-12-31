"""Source audit and representative real geological observations."""
from collections import Counter
import ast
import copy
import hashlib
from pathlib import Path
import sqlite3
import unittest

import numpy as np
import pandas as pd

from arsnt.notebooks import geo_qc_lib as built, geo_import_qc_lib as imported
from arsnt.validators import geo
from arsnt.validators.geo_policy_review import (
    LEGACY, BUILT, IMPORTED, SOURCE_SHA256, review_catalog, review_observations,
)


class GeoReviewTests(unittest.TestCase):
    def test_source_files_pinned_and_legacy_branch_signatures(self):
        root = Path(__file__).resolve().parent.parent
        for path, expected in SOURCE_SHA256.items():
            with self.subTest(path=path):
                self.assertEqual(hashlib.sha256((root / path).read_bytes()).hexdigest(), expected)
        tree = ast.parse((root / "arsnt/validators/geo.py").read_text())
        calls = Counter((node.args[0].value, "error" if node.func.attr == "error" else "warning")
                        for node in ast.walk(tree) if isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and isinstance(node.func.value, ast.Name) and node.func.value.id == "iss"
                        and node.func.attr in ("error", "warn"))
        self.assertEqual(calls, Counter((r.key, r.severity) for r in LEGACY))

    def test_notebook_catalog_covers_literal_and_dynamic_source_labels(self):
        root = Path(__file__).resolve().parent.parent
        for filename, rules, dynamic in (
            ("geo_qc_lib.py", BUILT, {
                "Zone .+ is not pinched to the minimum thickness",
                "Model phi matches the upscaled logs at the wells",
                "Model log10 perm matches the upscaled logs at the wells",
                "Model ntg matches the upscaled logs at the wells",
                "PORO not held at the build's clip limits",
                "PERMX not held at the build's clip limits",
            }),
            ("geo_import_qc_lib.py", IMPORTED, {
                f"Porosity within 0-{imported.PORO_HIGH:g}",
                f"Permeability up to {imported.PERM_HIGH:,.0f} mD",
            }),
        ):
            tree = ast.parse((root / "arsnt/notebooks" / filename).read_text())
            calls = [n.args[1] for n in ast.walk(tree) if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Name) and n.func.id == "finding"]
            literal = {n.value for n in calls if isinstance(n, ast.Constant)} - {"check could run"}
            self.assertEqual(literal | dynamic, {r.label for r in rules})
            self.assertEqual(sum(isinstance(n, ast.JoinedStr) for n in calls),
                             3 if filename == "geo_qc_lib.py" else 2)

    def test_catalog_counts_and_classifications(self):
        report = review_catalog()
        self.assertEqual((len(LEGACY), len(BUILT), len(IMPORTED)), (14, 20, 22))
        self.assertEqual(len({r["review_id"] for rows in report["notebook_findings"].values() for r in rows}), 42)
        for family in report["notebook_findings"].values():
            for row in family:
                expected = "pending_engineering_review" if row["kind"] == "predicate" else "not_a_policy_predicate"
                self.assertEqual(row["policy_classification"], expected)
        self.assertEqual(report["engineering_eligibility"], "not_evaluated")

    def test_legacy_actual_sqlite_ambiguity_and_no_mutation(self):
        with sqlite3.connect(":memory:") as con:
            con.row_factory = sqlite3.Row
            con.executescript("""
                CREATE TABLE geo_model_versions(id,nx,ny,nz,grid_type,dx,dy,dz,tops);
                CREATE TABLE geo_properties(version_id,keyword,const_value,file_id);
                CREATE TABLE files(id,path);
                CREATE TABLE faults(version_id,i2,j2,k2,fault_name);
                CREATE TABLE fault_multipliers(version_id,fault_name);
                INSERT INTO geo_model_versions VALUES(1,2,2,2,'cartesian',1,1,1,100);
                INSERT INTO geo_properties VALUES(1,'PORO',1.2,NULL),(1,'PERMX',0,NULL),
                    (1,'PERMY',1,NULL),(1,'ACTNUM',2,NULL);
                INSERT INTO faults VALUES(1,3,1,1,'F');
                INSERT INTO fault_multipliers VALUES(1,'GHOST');
            """)
            observations = list(geo.validate(con, 1))
            report = review_observations(legacy_issues=observations)
        mapped = report["legacy_observations"]["observations"]
        self.assertEqual([m["observation"] for m in mapped], observations)
        ambiguous = [m for m in mapped if m["observation"]["rule"] == "range"
                     and m["observation"]["severity"] == "error"]
        self.assertTrue(ambiguous)
        self.assertTrue(all(m["mapping"] == "ambiguous_source_branches" for m in ambiguous))
        self.assertTrue(all(len(m["candidate_review_ids"]) == 4 for m in ambiguous))
        self.assertFalse(report["legacy_observations"]["absence_means_pass"])

    def test_real_built_property_and_availability_findings(self):
        shape = (1, 1, 2)
        data = {
            "arrays": {"PORO": np.array([0.45, 0.25]).reshape(shape),
                       "PERMX": np.array([100., 100.]).reshape(shape),
                       "PERMY": np.array([100., 110.]).reshape(shape),
                       "PERMZ": np.array([10., 10.]).reshape(shape),
                       "NTG": np.array([1., 1.2]).reshape(shape)},
            "spec": {"surfaces": ["T", "B"]}, "logs": pd.DataFrame(columns=["phi", "vsh"]),
            "tops": pd.DataFrame(), "upscaled": pd.DataFrame(), "layer_depths": None,
            "files": [{"keyword": "PORO", "same": False}],
        }
        findings = built.run_all_checks(data)
        report = review_observations(built_findings=findings)
        self.assertFalse(report["built_source"]["execution_diagnostics"])
        rows = {r["id"]: r for r in report["notebook_findings"]["built"]}
        self.assertEqual(rows["permy_permx"]["observations"][0]["status"], "fail")
        self.assertEqual(rows["tops_misfit"]["observations"][0]["status"], "n/a")
        self.assertEqual(rows["logs_missing"]["observations"][0]["status"], "n/a")
        self.assertTrue(rows["poro_clip"]["observations"][0]["observed"])
        self.assertTrue(rows["ntg_range"]["observations"][0]["affects"])
        for row in rows.values():
            for observation in row["observations"]:
                self.assertIn(observation, findings)

    def test_real_import_property_and_fault_findings(self):
        shape = (1, 1, 2)
        data = {"grid": None, "nx": 2, "ny": 1, "nz": 1, "arrays": {
            "PORO": np.array([0.0, 0.5]).reshape(shape),
            "PERMX": np.array([100., 21000.]).reshape(shape),
            "PERMZ": np.array([200., 10.]).reshape(shape)},
            "faults": [], "files": [], "well_paths": pd.DataFrame(), "wells": pd.DataFrame()}
        findings = (imported.grid_checks(data) + imported.property_checks(data)
                    + imported.fault_checks(data) + imported.well_checks(data) + imported.file_checks(data))
        report = review_observations(imported_findings=findings)
        rows = {r["id"]: r for r in report["notebook_findings"]["imported"]}
        for name in ("high_poro", "high_perm", "kvkh", "nonpositive_poro"):
            self.assertEqual(rows[name]["observations"][0]["status"], "warn")
        self.assertEqual(rows["grid_readable"]["observations"][0]["status"], "fail")
        self.assertEqual(rows["ntg_missing"]["observations"][0]["status"], "n/a")
        self.assertEqual(rows["ntg_range"]["coverage"], "no_observations")

    def test_execution_diagnostic_separate_from_rules(self):
        findings = built.run_all_checks({"files": []})
        report = review_observations(built_findings=findings)
        errors = [r for r in findings if r["check"] == "check could run"]
        self.assertTrue(errors)
        self.assertEqual(report["built_source"]["execution_diagnostics"], errors)
        self.assertEqual(report["engineering_eligibility"], "not_evaluated")

    def test_zone_scope_kept_and_no_source_inferred(self):
        findings = [dict(area="surfaces", check=f"Zone {name} is not pinched to the minimum thickness",
                         status="warn", detail="source", affects={"zones": [name]})
                    for name in ("Upper A", "Lower B")]
        report = review_observations(built_findings=findings)
        row = next(r for r in report["notebook_findings"]["built"] if r["id"] == "zone_pinched")
        self.assertEqual(row["observations"], findings)
        self.assertEqual(report["imported_source"]["source_status"], "not_supplied")
        self.assertEqual(report["expected_scope_completeness"], "not_evaluated")

    def test_missing_and_empty_distinct_no_pass(self):
        report = review_observations(legacy_issues=[], built_findings=[])
        self.assertEqual(report["legacy_observations"]["source_status"], "supplied")
        self.assertEqual(report["built_source"]["source_status"], "supplied")
        self.assertEqual(report["imported_source"]["source_status"], "not_supplied")
        self.assertEqual(len(report["built_source"]["entries_without_observations"]), 20)
        self.assertTrue(all(r["coverage"] == "no_observations" for r in report["notebook_findings"]["built"]))

    def test_unmapped_wrong_family_status_and_legacy_refused(self):
        row = dict(area="grid", check="Grid orientation", status="pass", detail="source")
        with self.assertRaises(ValueError):
            review_observations(built_findings=[row])
        with self.assertRaises(ValueError):
            review_observations(imported_findings=[dict(row, status="warn")])
        with self.assertRaises(ValueError):
            review_observations(legacy_issues=[dict(rule="new", severity="error", message="unmapped")])
        with self.assertRaises(ValueError):
            review_observations(imported_findings=[dict(area="grid", check="check could run", status="fail", detail="x")])

    def test_evidence_copy_preserved(self):
        row = dict(area="files", check="Grid and arrays are the registered files", status="fail",
                   detail="source", evidence={"source": "registered file"}, limits=[{"value": 0}])
        input_rows = [row]
        initial = copy.deepcopy(input_rows)
        report = review_observations(built_findings=input_rows)
        mapped = next(r for r in report["notebook_findings"]["built"] if r["id"] == "registered_files")
        mapped["observations"][0]["evidence"].clear()
        self.assertEqual(input_rows, initial)


if __name__ == "__main__":
    unittest.main()
