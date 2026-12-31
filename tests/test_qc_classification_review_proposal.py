"""Static review-only register tests: source identity, coverage, the owner's decisions.

No runtime module consumes this CSV. Tests check the exact source inventory
projection, not the correctness of a proposed engineering classification.
"""
import csv
from pathlib import Path
import unittest
from collections import Counter

from arsnt.validators import geo_policy_review as geo, well_extended_policy_review as extended
from arsnt.validators.qc_rule_set import decided, source_rows

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "docs/design/qc-classification-review-proposal.csv"

SOURCE_FIELDS = (
    "source_id", "source_inventory", "source_family", "source_criterion",
    "source_signal", "source_locator", "source_units", "source_definition_sha256",
)
PROPOSAL_FIELDS = (
    "proposed_disposition", "proposed_applicability", "missing_evidence",
    "review_rationale", "owner_review", "owner_disposition", "owner_decision",
)
FIELDS = SOURCE_FIELDS + PROPOSAL_FIELDS
MISSING = {
    "candidate_mandatory": "not_evaluated; block if applicable",
    "candidate_material": "not_evaluated; visible; required evidence still blocks; no synthetic warning acknowledgment",
    "candidate_advisory": "not_evaluated; visible; required evidence still blocks",
    "unresolved": "not_evaluated; no eligibility inference; owner must decide",
    "source_only": "availability/descriptive only; never infer a pass; required evidence still blocks",
}


class ClassificationReviewRegisterTests(unittest.TestCase):
    def setUp(self):
        with REGISTER.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            self.assertEqual(reader.fieldnames, list(FIELDS))
            self.rows = list(reader)
        self.by_id = {row["source_id"]: row for row in self.rows}

    def test_exact_merged_source_inventory_coverage(self):
        expected = list(source_rows())
        self.assertEqual(len(expected), 199)
        self.assertEqual(len(self.rows), len(expected))
        self.assertEqual(len(self.by_id), len(self.rows))
        self.assertEqual([{field: row[field] for field in SOURCE_FIELDS} for row in self.rows], expected)
        self.assertEqual(Counter(row["source_inventory"] for row in self.rows),
                         {"rock": 86, "geo": 56, "well": 57})

    def test_every_row_has_its_missing_state_and_the_owner_s_decision(self):
        decisions = decided()
        for row in self.rows:
            with self.subTest(source_id=row["source_id"]):
                d = decisions.get(row["source_id"])
                self.assertEqual(d is None, row["proposed_disposition"] == "source_only")
                severity = d["severity"] if d else ""
                if isinstance(severity, dict):
                    severity = "; ".join(f"{on}: {s}" for on, s in severity.items())
                self.assertEqual((row["owner_review"], row["owner_disposition"], row["owner_decision"]),
                                 ("decided_2026-12-31" if d else "not_a_rule", severity, d["decision"] if d else ""))
                self.assertIn(row["proposed_disposition"], MISSING)
                self.assertEqual(row["missing_evidence"], MISSING[row["proposed_disposition"]])
                self.assertTrue(row["proposed_applicability"].strip())
                self.assertTrue(row["review_rationale"].strip())
        self.assertEqual(set(row["proposed_disposition"] for row in self.rows), set(MISSING))

    def test_nonpredicates_are_not_recast_as_policy_rules(self):
        expected = set()
        for family, rows in geo.review_catalog()["notebook_findings"].items():
            expected.update(row["review_id"] for row in rows if row["kind"] != "predicate")
        expected.update(row["review_id"] for row in extended.review_catalog()["notebook_findings"]
                        if row["kind"] != "predicate")
        self.assertEqual({row["source_id"] for row in self.rows if row["proposed_disposition"] == "source_only"}, expected)

    def test_representative_owner_decisions_are_not_derived_from_source_status(self):
        for source_id, disposition in {
            "rock.presence.single_saturation_family": "candidate_mandatory",
            "rock.presence.rock": "unresolved",
            "rock.numeric.swof.krw": "unresolved",
            "rock.table.swof.pcow_nonincreasing": "candidate_material",
            "geo.built.permy_permx": "unresolved",
            "geo.imported.orientation": "source_only",
            "geo.imported.depth_range": "candidate_advisory",
            "well.source.events.event_control_consistency": "unresolved",
            "well.notebook.measured_volume": "unresolved",
            "well.notebook.prediction_jump": "candidate_material",
        }.items():
            with self.subTest(source_id=source_id):
                self.assertEqual(self.by_id[source_id]["proposed_disposition"], disposition)


if __name__ == "__main__":
    unittest.main()
