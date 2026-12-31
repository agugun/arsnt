"""Review mapping of real legacy and notebook Well sources (#770)."""
from collections import Counter
import ast
import copy
import hashlib
from pathlib import Path
import sqlite3
import unittest

import pandas as pd

from arsnt.notebooks import well_qc_lib as nb
from arsnt.validators import well
from arsnt.validators.well_extended_policy_review import (
    LEGACY, NOTEBOOK, SOURCE_SHA256, review_catalog, review_observations,
)


class ExtendedWellTests(unittest.TestCase):
    def test_source_pins_and_legacy_call_signatures(self):
        root = Path(__file__).resolve().parent.parent
        for path, digest in SOURCE_SHA256.items():
            self.assertEqual(hashlib.sha256((root / path).read_bytes()).hexdigest(), digest)
        tree = ast.parse((root / "arsnt/validators/well.py").read_text())
        pairs = Counter((n.args[0].value, "error" if n.func.attr == "error" else "warning")
                        for n in ast.walk(tree) if isinstance(n, ast.Call)
                        and isinstance(n.func, ast.Attribute)
                        and isinstance(n.func.value, ast.Name) and n.func.value.id == "iss"
                        and n.func.attr in ("error", "warn"))
        self.assertEqual(pairs, Counter((r.key, r.severity) for r in LEGACY))
        self.assertEqual(len(LEGACY), 21)

    def test_notebook_literal_and_dynamic_labels(self):
        root = Path(__file__).resolve().parent.parent
        tree = ast.parse((root / "arsnt/notebooks/well_qc_lib.py").read_text())
        calls = [n.args[1] for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Name) and n.func.id == "finding"]
        labels = {n.value for n in calls if isinstance(n, ast.Constant)} - {"check could run"}
        dynamic = {f"Dogleg severity within {nb.DLS_WARN:g} deg/30 m",
                   f"Perforated cells have PERMX above {nb.LOW_PERM:g} mD",
                   "Producers not perforated below the OWC", "Producers not perforated above the GOC",
                   f"No monthly rate above {nb.SPIKE:g}x the well's median",
                   f"Prediction targets within {nb.PRED_JUMP:g}x the last history rates"}
        self.assertEqual(sum(isinstance(n, ast.JoinedStr) for n in calls), 5)
        self.assertEqual(labels | dynamic, {r.label for r in NOTEBOOK})
        self.assertEqual(len(NOTEBOOK), 28)

    def test_actual_legacy_shared_keys_and_vfp(self):
        with sqlite3.connect(":memory:") as con:
            con.row_factory = sqlite3.Row
            con.executescript("""
                CREATE TABLE well_model_versions(id,geo_version_id,start_date);
                CREATE TABLE wells(version_id,well_name,group_name,well_type);
                CREATE TABLE well_groups(version_id,group_name,parent_group);
                CREATE TABLE well_trajectory(version_id,well_name,md,tvd);
                CREATE TABLE well_completions(version_id,well_name,id,event_date,top_md,bottom_md,i,j,k1,k2);
                CREATE TABLE vfp_tables(version_id,table_no,kind);
                CREATE TABLE well_events(version_id,well_name,event_date,mode,status,control,
                    oil_rate,water_rate,gas_rate,liquid_rate,bhp,thp,inj_rate,vfp_table);
                CREATE TABLE group_controls(version_id,group_name);
                INSERT INTO well_model_versions VALUES(1,NULL,'2025-01-01');
                INSERT INTO wells VALUES(1,'P1','GHOST','PRODUCER'),(1,'I1','FIELD','INJECTOR');
                INSERT INTO well_groups VALUES(1,'G','G');
                INSERT INTO well_trajectory VALUES(1,'P1',100,101);
                INSERT INTO well_completions VALUES(1,'P1',1,'bad',90,120,NULL,NULL,NULL,NULL);
                INSERT INTO well_events VALUES
                    (1,'P1','2024-12-01','PREDICTION','OPEN','THP',NULL,NULL,NULL,NULL,NULL,NULL,NULL,9),
                    (1,'I1','2025-01-01','PREDICTION','OPEN','RATE',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL);
                INSERT INTO group_controls VALUES(1,'UNKNOWN');
            """)
            issues = list(well.validate(con, 1))
        result = review_observations(legacy_issues=issues)
        rows = result["legacy_observations"]["observations"]
        self.assertEqual([r["observation"] for r in rows], issues)
        self.assertTrue(any(r["observation"]["rule"] == "vfp" for r in rows))
        ambiguous = [r for r in rows if r["observation"]["rule"] in ("date", "control_value", "group_tree")]
        self.assertTrue(ambiguous)
        self.assertTrue(all(r["mapping"] == "ambiguous_source_branches" for r in ambiguous))
        self.assertFalse(result["legacy_observations"]["absence_means_pass"])

    def test_real_notebook_well_trajectory_and_control_findings(self):
        data = {
            "wells": pd.DataFrame([dict(well_name="P1", well_type="PRODUCER", preferred_phase="OIL", head_x=0., head_y=0.),
                                   dict(well_name="I1", well_type="INJECTOR", preferred_phase="OIL", head_x=0., head_y=0.)]),
            "trajectory": pd.DataFrame([dict(well_name="P1", md=0., x=100., y=0., tvd=0.),
                                        dict(well_name="P1", md=10., x=100., y=0., tvd=20.)]),
            "completions": pd.DataFrame(),
            "events": pd.DataFrame([dict(well_name="P1", mode="PREDICTION", event_date="2024-12-01", status="OPEN")]),
            "geo": None, "header": {"start_date": "2025-01-01"},
        }
        findings = nb.run_all_checks(data)
        report = review_observations(notebook_findings=findings)
        self.assertFalse(report["notebook_source"]["execution_diagnostics"])
        by_id = {r["id"]: r for r in report["notebook_findings"]}
        expected = {"head_offset": "warn", "injector_phase": "fail", "trajectory_present": "fail",
                    "station_spacing": "fail", "completions_missing": "fail", "history_missing": "n/a",
                    "start_date": "fail", "well_opens": "warn"}
        for key, value in expected.items():
            self.assertEqual(by_id[key]["observations"][0]["status"], value)
        self.assertCountEqual([o["check"] for r in by_id.values() for o in r["observations"]],
                              [o["check"] for o in findings])

    def test_real_history_controls_and_missing_placement(self):
        dates = ["2025-01-01", "2025-03-01", "2025-04-01", "2025-05-01", "2025-06-01", "2025-07-01"]
        hist = [dict(well_name="P1", event_date=d, mode="HISTORY", status="OPEN", control="ORAT",
                     oil_rate=10.0 if n == 5 else 1.0, water_rate=0.0, gas_rate=0.0, inj_rate=0.0, bhp=None)
                for n, d in enumerate(dates)]
        pred = dict(hist[-1], event_date="2025-06-15", mode="PREDICTION", oil_rate=100.0)
        data = {"wells": pd.DataFrame([dict(well_name="P1", well_type="PRODUCER")]),
                "events": pd.DataFrame(hist + [pred]),
                "measured": pd.DataFrame([dict(well_name="P1", date=pd.Timestamp(d), oil=1.0) for d in dates]),
                "completions": pd.DataFrame([dict(well_name="P1", event_date="2025-01-01",
                                                 state="OPEN", top_md=100., bottom_md=110.)]),
                "geo": None, "header": {"start_date": "2025-01-01"}}
        findings = nb.history_checks(data) + nb.control_checks(data) + nb.completion_checks(data)
        report = review_observations(notebook_findings=findings)
        by_id = {r["id"]: r for r in report["notebook_findings"]}
        for name, status in {"measured_volume": "fail", "history_months": "warn", "rate_spike": "warn",
                             "history_bhp": "warn", "history_prediction_overlap": "warn",
                             "prediction_jump": "warn", "placement_missing": "n/a"}.items():
            self.assertEqual(by_id[name]["observations"][0]["status"], status)
        self.assertEqual(by_id["perforated_length"]["coverage"], "no_observations")

    def test_real_notebook_execution_warnings_separate(self):
        findings = nb.run_all_checks({"geo": None})
        report = review_observations(notebook_findings=findings)
        self.assertEqual(report["notebook_source"]["execution_diagnostics"], findings)
        self.assertTrue(findings)
        self.assertEqual(len(report["notebook_source"]["entries_without_observations"]), 28)

    def test_absent_sources_and_conditional_results(self):
        report = review_observations(legacy_issues=[], notebook_findings=None)
        self.assertEqual(report["legacy_observations"]["source_status"], "supplied")
        self.assertEqual(report["notebook_source"]["source_status"], "not_supplied")
        self.assertTrue(all(r["coverage"] == "no_observations" for r in report["notebook_findings"]))
        self.assertEqual(report["engineering_eligibility"], "not_evaluated")
        self.assertEqual(report["expected_scope_completeness"], "not_evaluated")

    def test_unknown_mismatched_and_execution_status_refused(self):
        for row in (dict(area="wells", check="new", status="pass", detail="x"),
                    dict(area="wells", check="Injectors inject water or gas", status="pass", detail="x"),
                    dict(area="wells", check="check could run", status="warn", detail="x")):
            with self.assertRaises(ValueError):
                review_observations(notebook_findings=[row])
        with self.assertRaises(ValueError):
            review_observations(legacy_issues=[dict(rule="events", severity="error", message="x")])

    def test_evidence_preserved_no_alias(self):
        row = dict(area="completions", check="Producers not perforated below the OWC", status="warn",
                   detail="source", affects={"wells": ["P1"]}, evidence={"source": "recorded"})
        original = copy.deepcopy(row)
        report = review_observations(notebook_findings=[row])
        item = next(r for r in report["notebook_findings"] if r["id"] == "below_owc")
        self.assertEqual(item["observations"], [row])
        item["observations"][0]["affects"].clear()
        self.assertEqual(row, original)

    def test_catalog_unclassified_availability_separate(self):
        cat = review_catalog()
        self.assertEqual(len({r["review_id"] for r in cat["legacy_branches"] + cat["notebook_findings"]}), 49)
        for item in cat["notebook_findings"]:
            self.assertEqual(item["policy_classification"],
                             "pending_engineering_review" if item["kind"] == "predicate" else "not_a_policy_predicate")


if __name__ == "__main__":
    unittest.main()
