"""Real source replay and adversarial observation substitutions (#787)."""
import copy
import sqlite3
import unittest

import numpy as np
import pandas as pd

from arsnt.notebooks import well_qc_lib as nb
from arsnt.validators import well
from arsnt.validators.well_extended_scope_audit import (
    audit_legacy_emissions, audit_notebook_emissions,
)


def legacy_snapshot():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE well_model_versions(id,geo_version_id,start_date);
        CREATE TABLE geo_model_versions(id,nx,ny,nz);
        CREATE TABLE wells(version_id,well_name,group_name,well_type);
        CREATE TABLE well_groups(version_id,group_name,parent_group);
        CREATE TABLE well_trajectory(version_id,well_name,md,tvd);
        CREATE TABLE well_completions(version_id,well_name,id,event_date,top_md,bottom_md,i,j,k1,k2);
        CREATE TABLE vfp_tables(version_id,table_no,kind);
        CREATE TABLE well_events(version_id,well_name,event_date,mode,status,control,
            oil_rate,water_rate,gas_rate,liquid_rate,bhp,thp,inj_rate,vfp_table);
        CREATE TABLE group_controls(version_id,group_name);
        INSERT INTO well_model_versions VALUES(1,2,'2025-01-01'),(3,NULL,'2025-01-01');
        INSERT INTO geo_model_versions VALUES(2,2,2,2);
        INSERT INTO wells VALUES(1,'P1','GHOST','PRODUCER'),(1,'I1','FIELD','INJECTOR'),
            (1,'P2','FIELD','PRODUCER');
        INSERT INTO well_groups VALUES(1,'G','G'),(1,'X','MISSING');
        INSERT INTO well_trajectory VALUES(1,'P1',100,101),(1,'P1',110,120);
        INSERT INTO well_completions VALUES(1,'P1',1,'bad',90,120,NULL,NULL,NULL,NULL),
            (1,'P2',2,'2025-01-01',100,120,NULL,NULL,NULL,NULL),
            (1,'P2',3,'2025-01-01',NULL,NULL,5,1,1,3);
        INSERT INTO well_events VALUES
            (1,'P1','2024-12-01','PREDICTION','OPEN','THP',NULL,NULL,NULL,NULL,NULL,NULL,NULL,9),
            (1,'I1','2025-01-01','PREDICTION','OPEN','RATE',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL),
            (1,'P1','bad','HISTORY','OPEN','ORAT',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL),
            (1,'P1','2025-01-02','PREDICTION','OPEN','RATE',NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL);
        INSERT INTO group_controls VALUES(1,'UNKNOWN');
    """)
    con.execute("PRAGMA query_only = ON")
    con.execute("BEGIN")
    return con


def notebook_capture():
    return {
        "header": {"id": 1, "start_date": "2025-01-01", "geo_version_id": None},
        "version_id": 1, "geo": None,
        "wells": pd.DataFrame([
            dict(well_name="P1", well_type="PRODUCER", preferred_phase="OIL", head_x=0., head_y=0.),
            dict(well_name="I1", well_type="INJECTOR", preferred_phase="OIL", head_x=0., head_y=0.)]),
        "trajectory": pd.DataFrame([dict(well_name="P1", md=0., x=100., y=0., tvd=0.),
                                    dict(well_name="P1", md=10., x=100., y=0., tvd=20.)]),
        "completions": pd.DataFrame(),
        "events": pd.DataFrame([dict(well_name="P1", mode="PREDICTION", event_date="2024-12-01",
                                     status="OPEN")]),
    }


class WellExtendedScopeAuditTests(unittest.TestCase):
    def test_actual_legacy_replay_preserves_multiplicity_and_ambiguity(self):
        con = legacy_snapshot()
        try:
            expected = list(well.validate(con, 1))
            before = con.total_changes
            report = audit_legacy_emissions(con, 1, list(reversed(expected)))
            self.assertEqual(report["audited_definition_count"], 21)
            self.assertEqual(report["emission_comparison"]["coverage"], "exact_match")
            self.assertEqual(con.total_changes, before)
            self.assertTrue(con.in_transaction)
            rows = report["recorded_observations"]["observations"]
            self.assertEqual([r["observation"] for r in rows], list(reversed(expected)))
            self.assertTrue(any(r["mapping"] == "ambiguous_source_branches" for r in rows))
            shared = [e for e in report["emission_comparison"]["expected_instances"]
                      if e["identity"]["rule"] == "group_tree"]
            self.assertTrue(all(len(e["identity"]["candidate_review_ids"]) > 1 for e in shared))
            self.assertEqual(report["engineering_eligibility"], "not_evaluated")
        finally:
            con.close()

    def test_legacy_same_count_and_duplicate_substitution(self):
        con = legacy_snapshot()
        try:
            rows = list(well.validate(con, 1))
            # group_tree has no where field; opaque message distinguishes it.
            selected = [i for i, r in enumerate(rows) if r["rule"] == "group_tree"]
            rows[selected[0]] = copy.deepcopy(rows[selected[1]])
            report = audit_legacy_emissions(con, 1, rows)["emission_comparison"]
            self.assertEqual(report["expected_count"], report["observed_count"])
            self.assertEqual(report["coverage"], "mismatch")
            self.assertEqual(sum(e["count"] for e in report["missing"]), 1)
            self.assertEqual(sum(e["count"] for e in report["unexpected"]), 1)
        finally:
            con.close()

    def test_legacy_omission_absence_missing_revision_and_transaction(self):
        con = legacy_snapshot()
        try:
            absent = audit_legacy_emissions(con, 1, None)["emission_comparison"]
            self.assertEqual(absent["coverage"], "not_supplied")
            self.assertIsNone(absent["missing"])
            empty = audit_legacy_emissions(con, 1, [])["emission_comparison"]
            self.assertEqual(empty["coverage"], "mismatch")
            no_version = list(well.validate(con, 100))
            self.assertEqual(no_version[0]["rule"], "exists")
            self.assertEqual(audit_legacy_emissions(con, 100, no_version)["emission_comparison"]["coverage"],
                             "exact_match")
            no_wells = list(well.validate(con, 3))
            self.assertEqual(no_wells[0]["rule"], "required")
            self.assertEqual(audit_legacy_emissions(con, 3, no_wells)["emission_comparison"]["coverage"],
                             "exact_match")
            con.rollback()
            with self.assertRaisesRegex(ValueError, "transaction"):
                audit_legacy_emissions(con, 1, [])
        finally:
            con.close()

    def test_exact_legacy_where_and_source_change(self):
        con = legacy_snapshot()
        try:
            rows = list(well.validate(con, 1))
            row = next(r for r in rows if r.get("where") and r["rule"] == "date")
            row["where"] = "other"
            report = audit_legacy_emissions(con, 1, rows)["emission_comparison"]
            self.assertEqual(report["coverage"], "mismatch")
            self.assertTrue(report["missing"])
            self.assertTrue(report["unexpected"])
        finally:
            con.close()

    def test_notebook_real_replay_and_reordered_results(self):
        data = notebook_capture()
        rows = nb.run_all_checks(data)
        result = audit_notebook_emissions(data, 1, list(reversed(rows)))
        self.assertEqual(result["audited_definition_count"], 28)
        self.assertEqual(result["emission_comparison"]["coverage"], "exact_match")
        self.assertEqual(result["execution_comparison"]["coverage"], "exact_match")
        self.assertFalse(result["execution_diagnostics_present"])
        self.assertEqual(result["emitted_record_replay"], "exact_match")
        self.assertEqual(result["recorded_observations"], list(reversed(rows)))
        self.assertEqual(result["full_policy_scope_completeness"], "not_evaluated")

    def test_notebook_same_count_label_substitution(self):
        data = notebook_capture()
        rows = nb.run_all_checks(data)
        rows[0] = copy.deepcopy(rows[1])
        result = audit_notebook_emissions(data, 1, rows)
        cmp = result["emission_comparison"]
        self.assertEqual(cmp["expected_count"], cmp["observed_count"])
        self.assertEqual(cmp["coverage"], "mismatch")
        self.assertEqual(cmp["missing"][0]["count"], 1)
        self.assertEqual(cmp["unexpected"][0]["count"], 1)
        self.assertEqual(result["emitted_record_replay"], "mismatch")

    def test_notebook_same_scope_changed_record_separate(self):
        data = notebook_capture()
        rows = nb.run_all_checks(data)
        rows[0]["detail"] = "other source detail"
        rows[0]["affects"] = {"wells": ["UNKNOWN"]}
        result = audit_notebook_emissions(data, 1, rows)
        self.assertEqual(result["emission_comparison"]["coverage"], "exact_match")
        self.assertEqual(result["emitted_record_replay"], "mismatch")
        result["recorded_observations"][0]["affects"]["wells"].append("OTHER")
        self.assertEqual(rows[0]["affects"]["wells"], ["UNKNOWN"])

    def test_notebook_execution_diagnostics_not_predicate_matches(self):
        data = {"header": {"id": 1}, "geo": None}
        rows = nb.run_all_checks(data)
        result = audit_notebook_emissions(data, 1, rows)
        self.assertTrue(result["execution_diagnostics_present"])
        self.assertEqual(result["emission_comparison"]["expected_count"], 0)
        self.assertGreater(result["execution_comparison"]["expected_count"], 0)
        self.assertEqual(result["execution_comparison"]["coverage"], "exact_match")
        result = audit_notebook_emissions(data, 1, [])
        self.assertEqual(result["emission_comparison"]["coverage"], "exact_match")
        self.assertEqual(result["execution_comparison"]["coverage"], "mismatch")

    def test_notebook_grid_perforation_and_history_capture(self):
        data = notebook_capture()
        data["header"]["geo_version_id"] = 2
        data["geo"] = {
            "version_id": 2, "nx": 1, "ny": 1, "nz": 1,
            "areal": {"x0": 0., "y0": 0., "dx": 200., "dy": 200.},
            "layer_depths": np.array([[[0.]], [[30.]]]),
            "arrays": {"PERMX": np.array([[[0.5]]])}, "changed": ["PORO"],
            "contacts": [{"owc_depth": 8., "goc_depth": 5.}],
            "res": {"model_name": "fixture", "version": 1, "status": "draft"},
        }
        data["completions"] = pd.DataFrame([
            dict(id=1, well_name="P1", event_date="2025-01-01", state="OPEN",
                 top_md=0., bottom_md=6.),
            dict(id=2, well_name="P1", event_date="2025-01-01", state="OPEN",
                 top_md=5., bottom_md=10.),
        ])
        dates = ["2025-01-01", "2025-03-01", "2025-04-01", "2025-05-01",
                 "2025-06-01", "2025-07-01"]
        hist = [dict(well_name="P1", event_date=d, mode="HISTORY", status="OPEN",
                     control="ORAT", oil_rate=10. if i == 5 else 1., water_rate=0.,
                     gas_rate=0., inj_rate=0., bhp=None) for i, d in enumerate(dates)]
        data["events"] = pd.DataFrame(hist + [dict(hist[-1], mode="PREDICTION",
                                                 event_date="2025-06-15", oil_rate=100.)])
        data["measured"] = pd.DataFrame(
            [dict(well_name="P1", date=pd.Timestamp(d), oil=1.) for d in dates])
        rows = nb.run_all_checks(data)
        result = audit_notebook_emissions(data, 1, rows)
        self.assertFalse(result["execution_diagnostics_present"])
        self.assertEqual(result["emitted_record_replay"], "exact_match")
        identities = {e["identity"]["review_id"] for e in
                      result["emission_comparison"]["expected_instances"]}
        self.assertTrue({"well.notebook." + name for name in (
            "geo_files", "grid_extent", "overlap", "perforated_length",
            "perforated_perm", "below_owc", "above_goc", "measured_volume",
            "history_months", "rate_spike", "producer_rates", "history_bhp",
            "history_prediction_overlap", "prediction_jump",
        )} <= identities)
        # A separately changed capture affects the expected emission set.
        changed = copy.deepcopy(data)
        changed["geo"]["changed"] = []
        result = audit_notebook_emissions(changed, 1, rows)
        self.assertEqual(result["emission_comparison"]["coverage"], "mismatch")
        self.assertEqual(result["emission_comparison"]["unexpected"][0]["identity"]["review_id"],
                         "well.notebook.geo_files")
        self.assertEqual(result["emitted_record_replay"], "mismatch")

    def test_notebook_unknown_and_absent_sources_and_revision_mismatch(self):
        data = notebook_capture()
        absent = audit_notebook_emissions(data, 1, None)
        self.assertEqual(absent["emission_comparison"]["coverage"], "not_supplied")
        self.assertIsNone(absent["emission_comparison"]["missing"])
        with self.assertRaisesRegex(ValueError, "revision"):
            audit_notebook_emissions(data, 2, [])
        with self.assertRaisesRegex(ValueError, "payload"):
            audit_notebook_emissions({**data, "version_id": True}, 1, [])
        with self.assertRaisesRegex(ValueError, "geo"):
            audit_notebook_emissions({**data, "geo": {"version_id": 2}}, 1, [])
        with self.assertRaises(ValueError):
            audit_notebook_emissions(data, 1, [{"area": "history", "check": "new",
                                               "status": "pass", "detail": "x"}])


if __name__ == "__main__":
    unittest.main()
