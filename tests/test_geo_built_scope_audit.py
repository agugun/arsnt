"""Built notebook exact scope audit against actual source emissions."""
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

import numpy as np
import pandas as pd

from arsnt.notebooks import geo_qc_lib as source
from arsnt.validators.geo_built_scope_audit import audit_built_scopes
from arsnt.validators.geo_policy_review import BUILT


def fixture(*, missing=False, unplaced=False, unit="METRIC", origin="built"):
    nx, ny, nz = 2, 1, 2
    shape = (nz, ny, nx)
    spec = {"surfaces": ["Upper A", "Lower B", "Base"], "layers": [1, 1],
            "contacts": {"owc_depth": 120.}}
    areal = {"x0": 0., "y0": 0., "dx": 1., "dy": 1.}
    arrays = {} if missing else {k: np.full(shape, v) for k, v in
                                {"PORO": .2, "PERMX": 100., "PERMY": 100.,
                                 "PERMZ": 10., "NTG": .8}.items()}
    tops = pd.DataFrame([dict(well_name=w, surface=s, x=x, y=.5, tvd=z)
                         for w, x in (("A", .1), ("B", .3), ("C", 1.5))
                         for s, z in zip(spec["surfaces"], (100., 110., 120.))])
    logs = pd.DataFrame([dict(well_name=w, tvd=105., phi=.2, perm=100., vsh=.1)
                         for w in ("A", "B", "C", "unlogged-tops")])
    upscaled = pd.DataFrame([dict(well_name=w, layer=1, phi=.2, perm=100., ntg=.8)
                             for w in ("A", "B", "C")])
    if unplaced:
        upscaled.loc[:, "well_name"] = "not-placed"
    if missing:
        tops, logs, upscaled = tops.iloc[:0], logs.iloc[:0], upscaled.iloc[:0]
    return {
        "header": dict(id=3, geo_model_id=7, version=2, origin=origin, unit_system=unit,
                       spec_json=json.dumps({"geo_spec": spec, "areal": areal}), nx=nx, ny=ny, nz=nz),
        "version_id": 3, "version": 2, "model_name": "synthetic", "tables_from_db": True,
        "spec": spec, "areal": areal, "nx": nx, "ny": ny, "nz": nz, "arrays": arrays,
        "layer_depths": None if missing else np.array([100., 110., 120.])[:, None, None] * np.ones((3, 1, 2)),
        "layer_nodes": None, "tops": tops, "logs": logs, "upscaled": upscaled,
        "files": [{"keyword": "PORO", "same": True}], "zones": [
            {"zone": "Upper A", "pore_volume_rm3": 3.2}, {"zone": "Lower B", "pore_volume_rm3": 3.2}],
        "contacts": [{"owc_depth": 120., "eqlnum": 1}],
    }


def summary(data, findings=None):
    if findings is None:
        findings = source.run_all_checks(data)
    with tempfile.TemporaryDirectory() as folder:
        return source.write_summary(Path(folder) / "qc_summary.json", findings, data)


def ids(records):
    return {r["source_id"] for r in records}


class GeoBuiltScopeAuditTests(unittest.TestCase):
    def test_actual_loader_and_summary(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            db = root / "workspace.db"
            d = fixture()
            layerfile = root / "layers.npy"
            np.save(layerfile, d["layer_depths"])
            grid = root / "GRID.GRDECL"
            grid.write_text("Synthetic registered grid fixture\n")
            header = json.loads(d["header"]["spec_json"])
            header["layer_depths_file"] = str(layerfile)
            with sqlite3.connect(db) as con:
                con.executescript("""
                    CREATE TABLE geo_model_versions(id,geo_model_id,version,origin,unit_system,spec_json,nx,ny,nz,grid_file_id);
                    CREATE TABLE faults(id,version_id);
                    CREATE TABLE files(id,path,sha256);
                    CREATE TABLE geo_properties(version_id,keyword,const_value,file_id);
                    INSERT INTO geo_properties VALUES(3,'PORO',.2,NULL),(3,'PERMX',100,NULL),
                        (3,'PERMY',100,NULL),(3,'PERMZ',10,NULL),(3,'NTG',.8,NULL);
                """)
                con.execute("INSERT INTO files VALUES(?,?,?)",
                            (1, str(grid), hashlib.sha256(grid.read_bytes()).hexdigest()))
                con.execute("INSERT INTO geo_model_versions VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (3, 7, 2, "built", "METRIC", json.dumps(header), 2, 1, 2, 1))
            d["logs"].to_csv(root / "logs.csv", index=False)
            payload = root / "payload.json"
            payload.write_text(json.dumps({
                k: d[k] for k in ("model_name", "version", "version_id", "spec", "zones")
            } | {"tops": d["tops"].to_dict("records"), "upscaled": d["upscaled"].to_dict("records"),
                 "db_path": str(db)}))
            capture = source.load(payload, db, 3)
            report = audit_built_scopes(capture, summary(capture))
            self.assertEqual(report["source_scope_coverage"], "exact_match")
            self.assertEqual(report["execution_status"], "no_execution_diagnostic")

    def test_all_20_source_definitions_across_real_helper_paths(self):
        union = set()
        for data in (fixture(), fixture(missing=True), fixture(unit="FIELD", origin="demo"),
                     fixture(unplaced=True)):
            with self.subTest(data=data["header"]):
                report = audit_built_scopes(data, summary(data))
                self.assertEqual(report["source_scope_coverage"], "exact_match")
                self.assertEqual(report["audited_source_definitions"], 20)
                self.assertEqual(report["excluded_source_definitions"], {"imported": 22, "legacy": 14})
                self.assertEqual(report["engineering_eligibility"], "not_evaluated")
                self.assertEqual(report["full_policy_scope_completeness"], "not_evaluated")
                union.update(r["source_id"] for r in report["expected"] if r["kind"] == "source_finding")
        self.assertEqual(union, {f"geo.built.{r.id}" for r in BUILT})

    def test_zone_identity_on_pass_and_warn(self):
        data = fixture()
        data["layer_depths"][1] = 100.5
        report = audit_built_scopes(data, summary(data))
        rows = [r for r in report["observed"] if r["source_id"] == "geo.built.zone_pinched"]
        self.assertEqual({r["scope"]["zone"]: r["finding"]["status"] for r in rows},
                         {"Upper A": "warn", "Lower B": "pass"})
        self.assertEqual(report["source_scope_coverage"], "exact_match")

    def test_same_count_zone_substitution(self):
        data = fixture()
        found = source.run_all_checks(data)
        row = next(r for r in found if r["check"].startswith("Zone Upper A "))
        row["check"] = row["check"].replace("Upper A", "Unknown Z")
        report = audit_built_scopes(data, summary(data, found))
        self.assertEqual(report["expected_count"], report["observed_count"])
        self.assertEqual(report["source_scope_coverage"], "mismatch")
        self.assertEqual(report["missing"][0]["scope"]["zone"], "Upper A")
        self.assertEqual(report["unexpected"][0]["scope"]["zone"], "Unknown Z")

    def test_missing_geometry_is_not_policy_pass(self):
        data = fixture(missing=True)
        report = audit_built_scopes(data, summary(data))
        self.assertIn("geo.built.logs_missing", ids(report["expected"]))
        self.assertIn("geo.built.volume_missing", ids(report["expected"]))
        self.assertIn("geo.built.zone_pinched", report["definitions_without_expected_finding"])
        self.assertEqual(report["engineering_eligibility"], "not_evaluated")

    def test_conditional_permeability_ntg_and_reproduction(self):
        data = fixture()
        del data["arrays"]["PERMX"], data["arrays"]["NTG"]
        data["zones"] = []
        report = audit_built_scopes(data, summary(data))
        self.assertEqual(report["source_scope_coverage"], "exact_match")
        for name in ("log_perm", "log_ntg", "pore_volume_reproduction", "kvkh"):
            self.assertIn(f"geo.built.{name}", report["definitions_without_expected_finding"])

    def test_unplaced_upscaled_is_execution_diagnostic_not_absence(self):
        data = fixture(unplaced=True)
        found = source.run_all_checks(data)
        report = audit_built_scopes(data, summary(data, found))
        self.assertEqual(report["unresolved_execution_areas"], ["well"])
        self.assertEqual(report["execution_status"], "unresolved")
        self.assertIn("geo.built.execution.well", ids(report["expected"]))
        self.assertNotIn("geo.built.logs_missing", ids(report["expected"]))
        removed = [x for x in found if x["check"] != "check could run"]
        report = audit_built_scopes(data, summary(data, removed))
        self.assertEqual(ids(report["missing"]), {"geo.built.execution.well"})
        self.assertEqual(report["execution_status"], "unresolved")

    def test_unexpected_execution_does_not_erase_missing(self):
        data = fixture()
        found = [x for x in source.run_all_checks(data) if x["area"] != "properties"]
        found.append(source.finding("property", "check could run", "warn", "test exception"))
        report = audit_built_scopes(data, summary(data, found))
        self.assertIn("geo.built.poro_clip", ids(report["missing"]))
        self.assertEqual(ids(report["unexpected"]), {"geo.built.execution.property"})
        self.assertEqual(report["execution_status"], "unresolved")

    def test_duplicate_finding_and_execution_refused(self):
        for data in (fixture(), fixture(unplaced=True)):
            found = source.run_all_checks(data)
            row = next((x for x in found if x["check"] == "check could run"), found[0])
            with self.assertRaisesRegex(ValueError, "duplicate"):
                audit_built_scopes(data, summary(data, found + [row]))

    def test_revision_and_capture_refused(self):
        data = fixture()
        observed = summary(data)
        for field, value in (("version_id", True), ("version", 1), ("model_name", "other"),
                             ("tables_from_db", False)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "summary identity"):
                audit_built_scopes(data, {**observed, field: value})
        with self.assertRaisesRegex(ValueError, "counts"):
            audit_built_scopes(data, {**observed, "counts": dict.fromkeys(observed["counts"], 0)})
        with self.assertRaisesRegex(ValueError, "unsupported built notebook route"):
            audit_built_scopes({**data, "header": {**data["header"], "origin": "imported"}}, observed)
        with self.assertRaisesRegex(ValueError, "grid dimension"):
            audit_built_scopes({**data, "nx": 10}, observed)
        with self.assertRaisesRegex(ValueError, "malformed captured property"):
            audit_built_scopes({**data, "arrays": {"PORO": np.ones((1, 1, 1))}}, observed)
        with self.assertRaisesRegex(ValueError, "malformed or ambiguous surface"):
            spec = {**data["spec"], "surfaces": ["A", "A", "B"]}
            h = {**data["header"], "spec_json": json.dumps({"geo_spec": spec, "areal": data["areal"]})}
            audit_built_scopes({**data, "spec": spec, "header": h}, observed)

    def test_preserve_observations_and_capture(self):
        data = fixture()
        observed = summary(data)
        before = copy.deepcopy(observed)
        arrays = {k: a.copy() for k, a in data["arrays"].items()}
        report = audit_built_scopes(data, observed)
        report["observed"][0]["finding"].clear()
        self.assertEqual(observed, before)
        for k, a in arrays.items():
            np.testing.assert_array_equal(a, data["arrays"][k])


if __name__ == "__main__":
    unittest.main()
