"""Imported notebook emission scopes tested against the actual source helpers."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import sqlite3
import unittest

import numpy as np
import pandas as pd

from arsnt.geo.cells import CornerGrid
from arsnt.notebooks import geo_import_qc_lib as source
from arsnt.validators.geo_policy_review import IMPORTED
from arsnt.validators.geo_import_scope_audit import audit_imported_scopes


def fixture(*, active=(1, 0, 0, 0), no_grid=False, missing_populations=False,
            unit="METRIC", origin="built"):
    nx, ny, nz = 2, 1, 2
    coord = [v for j in range(ny + 1) for i in range(nx + 1)
             for v in (i, j, 100., i, j, 120.)]
    zcorn = [v for z in (100., 110., 110., 120.) for v in [z] * (nx * ny * 4)]
    grid = None if no_grid else CornerGrid(nx, ny, nz, coord, zcorn, active)
    shape = (nz, ny, nx)
    arrays = {} if missing_populations else {
        k: np.full(shape, n) for k, n in {"PORO": .20, "PERMX": 100., "PERMZ": 10., "NTG": .8}.items()
    }
    marker = {"format": "grdecl", "files": ["synthetic.grdecl"]}
    paths = (pd.DataFrame(columns=["well_name", "md", "x", "y", "tvd"]) if missing_populations else
             pd.DataFrame([dict(well_name=w, md=md, x=x, y=.5, tvd=101. + md)
                           for w, x in (("A", .5), ("B", 1.5), ("C", 3.))
                           for md in (0., 5.)]))
    data = {
        "header": dict(id=3, geo_model_id=7, version=2, origin=origin, unit_system=unit,
                       spec_json=json.dumps({"grid_import": marker}), nx=nx, ny=ny, nz=nz),
        "version_id": 3, "version": 2, "model_name": "synthetic", "unit_system": unit,
        "tables_from_db": True, "import": marker, "nx": nx, "ny": ny, "nz": nz,
        "grid": grid, "arrays": arrays,
        "faults": [] if missing_populations else [
            dict(fault_name="F1", i1=1, j1=1, k1=1, i2=1, j2=1, k2=1)
        ],
        "multipliers": [] if missing_populations else [{"fault_name": "F1", "mult": .5}],
        "files": [{"keyword": "GRID (COORD/ZCORN)", "same": not no_grid}],
        "well_paths": paths,
    }
    data["wells"] = source.place_wells(data)
    return data


def summary(data, findings=None):
    if findings is None:
        findings = source.run_all_checks(data)
    with tempfile.TemporaryDirectory() as folder:
        return source.write_summary(Path(folder) / "qc_summary.json", findings, data)


def ids(records):
    return {r["source_id"] for r in records}


class GeoImportedScopeAuditTests(unittest.TestCase):
    def test_actual_import_loader_payload_and_summary_identity(self):
        # Minimal independently captured SQLite database in the actual shape
        # consumed by geo_import_qc_lib.load, including its provenance marker.
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            grid = root / "GRID.GRDECL"
            coord = " ".join(str(v) for j in (0, 1) for i in (0, 1)
                             for v in (i, j, 100, i, j, 110))
            grid.write_text(f"SPECGRID\n1 1 1 1 F /\nCOORD\n{coord} /\nZCORN\n4*100 4*110 /\n")
            marker = {"format": "grdecl", "files": [str(grid)]}
            db = root / "workspace.db"
            with sqlite3.connect(db) as con:
                con.executescript("""
                    CREATE TABLE geo_model_versions(id,geo_model_id,version,origin,unit_system,spec_json,nx,ny,nz,grid_file_id);
                    CREATE TABLE faults(id,version_id);
                    CREATE TABLE fault_multipliers(version_id);
                    CREATE TABLE files(id,path,sha256);
                    CREATE TABLE geo_properties(version_id,keyword,const_value,file_id);
                    INSERT INTO geo_properties VALUES(3,'PORO',.2,NULL),(3,'PERMX',100,NULL);
                """)
                con.execute("INSERT INTO files VALUES(?,?,?)",
                            (1, str(grid), hashlib.sha256(grid.read_bytes()).hexdigest()))
                con.execute("INSERT INTO geo_model_versions VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (3, 7, 2, "built", "METRIC", json.dumps({"grid_import": marker}), 1, 1, 1, 1))
            payload = root / "payload.json"
            payload.write_text(json.dumps({"model_name": "test", "version": 2, "version_id": 3,
                                           "db_path": str(db), "unit_system": "METRIC", "import": marker}))
            capture = source.load(payload, db, 3)
            observed = summary(capture)
            report = audit_imported_scopes(capture, observed)
            self.assertEqual(report["source_scope_coverage"], "exact_match")
            self.assertEqual(report["execution_status"], "no_execution_diagnostic")
            self.assertEqual(capture["header"]["origin"], "built")
            self.assertTrue(capture["wells"].empty)

    def test_all_22_source_definitions_across_real_helper_paths(self):
        captures = (fixture(), fixture(no_grid=True), fixture(missing_populations=True),
                    fixture(active=(0, 0, 0, 0)), fixture(active=(1, 1, 1, 1), unit="FIELD"),
                    fixture(origin="imported"))
        union = set()
        for data in captures:
            with self.subTest(grid=data["grid"] is not None, unit=data["unit_system"],
                              properties=tuple(data["arrays"])):
                report = audit_imported_scopes(data, summary(data))
                self.assertEqual(report["source_scope_coverage"], "exact_match")
                self.assertFalse(report["missing"] or report["unexpected"])
                self.assertEqual(report["audited_source_definitions"], 22)
                self.assertEqual(report["excluded_source_definitions"], {"built": 20, "legacy": 14})
                self.assertEqual(report["full_policy_scope_completeness"], "not_evaluated")
                self.assertEqual(report["engineering_eligibility"], "not_evaluated")
                union.update(r["source_id"] for r in report["expected"] if r["kind"] == "source_finding")
        self.assertEqual(union, {f"geo.imported.{r.id}" for r in IMPORTED})

    def test_partial_active_layers_and_placement_scopes(self):
        data = fixture()
        report = audit_imported_scopes(data, summary(data))
        found = ids(report["observed"])
        self.assertIn("geo.imported.active_layers", found)
        self.assertIn("geo.imported.well_grid_intersection", found)
        self.assertIn("geo.imported.well_active_intersection", found)
        self.assertEqual(report["execution_status"], "no_execution_diagnostic")
        row = next(r["finding"] for r in report["observed"]
                   if r["source_id"] == "geo.imported.well_active_intersection")
        self.assertEqual(row["affects"]["wells"], ["B"])

    def test_grid_absent_and_empty_placement_not_a_pass(self):
        data = fixture(no_grid=True)
        self.assertTrue(data["wells"].empty)
        report = audit_imported_scopes(data, summary(data))
        self.assertEqual(report["source_scope_coverage"], "exact_match")
        self.assertEqual(report["unresolved_execution_areas"], ["volume"])
        self.assertEqual(report["execution_status"], "unresolved")
        self.assertIn("geo.imported.grid_readable", ids(report["observed"]))
        self.assertIn("geo.imported.well_grid_intersection", ids(report["observed"]))
        self.assertNotIn("geo.imported.positive_pv", ids(report["observed"]))
        self.assertEqual(report["engineering_eligibility"], "not_evaluated")

    def test_no_active_properties_diagnostic_is_not_numeric_rule(self):
        data = fixture(active=(0, 0, 0, 0))
        report = audit_imported_scopes(data, summary(data))
        self.assertEqual(report["unresolved_execution_areas"], ["property"])
        self.assertEqual(report["execution_status"], "unresolved")
        self.assertIn("geo.imported.execution.property", ids(report["expected"]))
        self.assertNotIn("geo.imported.high_poro", ids(report["expected"]))
        # No applicable property reductions: no property diagnostic.
        data = fixture(active=(0, 0, 0, 0), missing_populations=True)
        report = audit_imported_scopes(data, summary(data))
        self.assertEqual(report["execution_status"], "no_execution_diagnostic")
        self.assertIn("geo.imported.ntg_missing", ids(report["expected"]))

    def test_missing_optional_and_conditional_scopes_not_inferred(self):
        data = fixture(missing_populations=True)
        report = audit_imported_scopes(data, summary(data))
        self.assertIn("geo.imported.faults_missing", ids(report["expected"]))
        self.assertIn("geo.imported.well_paths_missing", ids(report["expected"]))
        self.assertIn("geo.imported.ntg_missing", ids(report["expected"]))
        self.assertIn("geo.imported.kvkh", report["definitions_without_expected_finding"])
        self.assertEqual(report["engineering_eligibility"], "not_evaluated")

    def test_same_count_substitution_refused_by_scope_comparison(self):
        data = fixture()
        findings = source.run_all_checks(data)
        bad = copy.deepcopy(findings)
        i = next(i for i, row in enumerate(bad) if row["check"] == "Net to gross within 0-1")
        bad[i] = source.finding("properties", "Net to gross", "n/a", "substitution")
        report = audit_imported_scopes(data, summary(data, bad))
        self.assertEqual(report["expected_count"], report["observed_count"])
        self.assertEqual(report["source_scope_coverage"], "mismatch")
        self.assertEqual(ids(report["missing"]), {"geo.imported.ntg_range"})
        self.assertEqual(ids(report["unexpected"]), {"geo.imported.ntg_missing"})

    def test_unexpected_execution_does_not_suppress_missing_expected_findings(self):
        data = fixture()
        findings = [r for r in source.run_all_checks(data) if r["area"] != "properties"]
        findings.append(source.finding("property", "check could run", "warn", "test exception"))
        report = audit_imported_scopes(data, summary(data, findings))
        self.assertEqual(report["source_scope_coverage"], "mismatch")
        self.assertIn("geo.imported.high_poro", ids(report["missing"]))
        self.assertEqual(ids(report["unexpected"]), {"geo.imported.execution.property"})
        self.assertEqual(report["unresolved_execution_areas"], ["property"])

    def test_known_missing_diagnostic_is_still_missing_and_unresolved(self):
        data = fixture(no_grid=True)
        findings = [r for r in source.run_all_checks(data) if r["check"] != "check could run"]
        report = audit_imported_scopes(data, summary(data, findings))
        self.assertEqual(ids(report["missing"]), {"geo.imported.execution.volume"})
        self.assertEqual(report["execution_status"], "unresolved")

    def test_duplicate_findings_and_diagnostics_refused(self):
        for data in (fixture(), fixture(no_grid=True)):
            findings = source.run_all_checks(data)
            duplicate = next(r for r in findings if r["check"] == "check could run") if data["grid"] is None else findings[0]
            with self.assertRaisesRegex(ValueError, "duplicate"):
                audit_imported_scopes(data, summary(data, findings + [duplicate]))

    def test_revision_route_summary_identity_and_counts_refused(self):
        data = fixture()
        observed = summary(data)
        for field, value in (("version_id", True), ("version", 1), ("model_name", "other"),
                             ("tables_from_db", False)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "summary identity"):
                audit_imported_scopes(data, {**observed, field: value})
        with self.assertRaisesRegex(ValueError, "counts"):
            audit_imported_scopes(data, {**observed, "counts": dict.fromkeys(observed["counts"], 0)})
        with self.assertRaisesRegex(ValueError, "grid-import"):
            audit_imported_scopes({**data, "import": {"format": "other"}}, observed)
        with self.assertRaisesRegex(ValueError, "capture.*dimension"):
            audit_imported_scopes({**data, "nx": 4}, observed)
        with self.assertRaisesRegex(ValueError, "malformed captured property"):
            audit_imported_scopes({**data, "arrays": {"PORO": np.ones((1, 1, 1))}}, observed)

    def test_preserves_observations_and_capture(self):
        data = fixture()
        recorded = summary(data)
        before = copy.deepcopy(recorded)
        arrays = {k: a.copy() for k, a in data["arrays"].items()}
        report = audit_imported_scopes(data, recorded)
        report["observed"][0]["finding"].clear()
        self.assertEqual(recorded, before)
        for k, a in arrays.items():
            np.testing.assert_array_equal(a, data["arrays"][k])


if __name__ == "__main__":
    unittest.main()
