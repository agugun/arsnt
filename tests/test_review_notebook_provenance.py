"""M0A #830: exact notebook route and explicit unclassified source evidence."""
import json
from pathlib import Path
import tempfile
import unittest

from arsnt.core import auto_qc, models, warning_review as W
from arsnt.core.config import Config
from arsnt.core.db import connect, init_db, transaction
from arsnt.core.errors import ToolError
from arsnt.core.files import register_file
from tests.test_validators_geo_well import make_geo

REGISTERED = ("files", "Grid and arrays are the registered files", "fail", "changed")
UNREADABLE = ("grid", "Grid file readable", "fail", "the grid file changed since it was registered")
HIGH_PORO = ("properties", "Porosity within 0-0.4", "warn", "active cells above 0.4")


class TestReviewNotebookProvenance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.cfg = Config(database=root / "opm.db", file_store=root / "files")
        init_db(self.cfg.database)
        (self.cfg.file_store / "qc").mkdir(parents=True)
        self.con = connect(self.cfg.database)
        self.addCleanup(self.con.close)

    def submit(self, findings, imported=False):
        # A valid disposable box with the same template selector as a grid
        # import. The notebook findings are synthetic source-label fixtures,
        # not an engineering validation of this box.
        vid = make_geo(self.con, spec_json={"grid_import": {"source": "fixture"}} if imported else {})
        folder = self.cfg.file_store / "qc" / str(vid)
        folder.mkdir()
        report = folder / "report.html"
        report.write_text("<html>fixture</html>")
        rid = register_file(self.con, report, "qc_report")
        h = models.submit_for_review(self.con, "geo", vid, rid)
        summary = folder / "qc_summary.json"
        summary.write_text(json.dumps({"version_id": vid, "findings": [
            dict(zip(("area", "check", "status", "detail"), f)) for f in findings]}))
        with transaction(self.con):
            auto_qc.record(self.con, "geo", vid, rid, h["qc_ready_at"], "captured", {
                "report_file_id": rid, "summary": "present", "summary_sha256": auto_qc.sha256_of(summary)})
        self.con.commit()
        return {"kind": "geo", "version_id": vid, "qc_report_file_id": rid, "qc_ready_at": h["qc_ready_at"]}

    def readiness(self, item):
        return models.review_readiness(self.con, "geo", item["version_id"])

    def decide(self, item, decision="approved", **kw):
        return models.decide(self.con, decision=decision, reviewer="tester", **item, **kw)

    def count(self):
        return self.con.execute("SELECT COUNT(*) FROM approvals").fetchone()[0]

    def test_shared_mandatory_label_keeps_both_source_families(self):
        for imported in (False, True):
            with self.subTest(imported=imported):
                item = self.submit([REGISTERED], imported)
                r = self.readiness(item)
                f, = r["qc_findings"]
                family = "imported" if imported else "built"
                self.assertEqual(f["rule"], f"geo.{family}.registered_files")
                self.assertEqual(f["class"], "mandatory")
                self.assertTrue(f["blocks_approval"])
                self.assertEqual(r["legacy_review"]["reason"], "mandatory_check_failed")
                for automatic in (False, True):
                    with self.assertRaisesRegex(ToolError, "failed a mandatory QC check"):
                        self.decide(item, automatic=automatic)
        self.assertEqual(self.count(), 0)

    def test_unclassified_availability_visible_without_downgrading_mandatory_failure(self):
        good = self.submit([])
        bad = self.submit([UNREADABLE, REGISTERED], imported=True)
        r = self.readiness(bad)
        unclassified, mandatory = r["qc_findings"]
        self.assertEqual(unclassified["rule"], "geo.imported.grid_readable")
        self.assertEqual(unclassified["status"], "fail")
        self.assertIsNone(unclassified["class"])
        self.assertFalse(unclassified["needs_justification"])
        self.assertFalse(unclassified["blocks_approval"])
        self.assertTrue(mandatory["blocks_approval"])
        self.assertEqual(r["legacy_review"]["reason"], "mandatory_check_failed")
        with self.assertRaisesRegex(ToolError, "failed a mandatory QC check"):
            models.approve_together(self.con, [good, bad], "tester")
        self.assertEqual(self.count(), 0)
        self.assertEqual(models.header(self.con, "geo", good["version_id"])["status"], "qc_ready")
        self.assertEqual(self.decide(bad, "rejected", comment="grid unavailable")["status"], "rejected")

    def test_imported_material_warning_requires_justification(self):
        item = self.submit([HIGH_PORO], imported=True)
        f, = self.readiness(item)["qc_findings"]
        self.assertEqual(f["rule"], "geo.imported.high_poro")
        self.assertEqual(f["class"], "material")
        with self.assertRaisesRegex(ToolError, "material warning"):
            self.decide(item)
        self.assertEqual(self.count(), 0)
        self.decide(item, justifications={f["finding"]: "fixture explanation"})
        recorded = self.readiness(item)["recorded_decision"]["justifications"]
        self.assertEqual(recorded[0]["rule"], "geo.imported.high_poro")

    def test_out_of_route_known_finding_refuses_instead_of_downgrading(self):
        item = self.submit([("properties", "NTG within 0-1", "fail", "1.2")], imported=True)
        r = self.readiness(item)
        self.assertEqual(r["legacy_review"]["reason"], "qc_summary_changed")
        self.assertIsNone(r["qc_findings"])
        with self.assertRaisesRegex(ToolError, "submitted imported notebook"):
            self.decide(item)
        self.assertEqual(self.count(), 0)

    def test_unclassified_well_availability_and_unknown_rule(self):
        rule = W._notebook_rule("well", "controls", "Controls")
        self.assertEqual(rule, "well.notebook.controls_missing")
        self.assertIsNone(W._class(rule, "warn"))
        with self.assertRaisesRegex(ToolError, "no approved classification"):
            W._class("geo.built.unexpected_predicate", "fail")


if __name__ == "__main__":
    unittest.main()
