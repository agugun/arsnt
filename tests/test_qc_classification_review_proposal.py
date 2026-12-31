"""Static review-only register tests: source identity, coverage, no approval.

No runtime module consumes this CSV. Tests check the exact source inventory
projection, not the correctness of a proposed engineering classification.
"""
import csv
import hashlib
import json
from pathlib import Path
import unittest
from collections import Counter

from arsnt.validators import (
    geo_policy_review as geo,
    rock_policy_review as rock,
    well_policy_review as well,
    well_extended_policy_review as extended,
)

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "docs/design/qc-classification-review-proposal.csv"

SOURCE_FIELDS = (
    "source_id", "source_inventory", "source_family", "source_criterion",
    "source_signal", "source_locator", "source_units", "source_definition_sha256",
)
PROPOSAL_FIELDS = (
    "proposed_disposition", "proposed_applicability", "missing_evidence",
    "review_rationale", "owner_review",
)
FIELDS = SOURCE_FIELDS + PROPOSAL_FIELDS
MISSING = {
    "candidate_mandatory": "not_evaluated; block if applicable",
    "candidate_material": "not_evaluated; visible; required evidence still blocks; no synthetic warning acknowledgment",
    "candidate_advisory": "not_evaluated; visible; required evidence still blocks",
    "unresolved": "not_evaluated; no eligibility inference; owner must decide",
    "source_only": "availability/descriptive only; never infer a pass; required evidence still blocks",
}


def _digest(value):
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def source_rows():
    """Project exact merged review-local source definitions, not runtime rules."""

    for metric, field in zip(rock.review_catalog("METRIC")["rules"],
                             rock.review_catalog("FIELD")["rules"], strict=True):
        m = metric["source_definition"]
        f = field["source_definition"]
        if m["rule_id"] != f["rule_id"]:
            raise ValueError("Rock review catalogs must share rule identities")
        definition = m["definition"]
        unit = definition.get("unit", "")
        field_unit = f["definition"].get("unit", "")
        yield dict(
            source_id=m["rule_id"], source_inventory="rock", source_family=m["family"],
            source_criterion=definition["criterion"],
            source_signal=(m["legacy_severity"] or "no legacy severity"),
            source_locator=(m["legacy_source"] or "arsnt/validators/rock_qc_dataset.py")
            + (f":{m['legacy_key']}" if m["legacy_key"] else ""),
            source_units=(f"METRIC={unit}; FIELD={field_unit}" if unit or field_unit else
                          "unit system dependent; see pinned definition" if "stored unit system" in definition["criterion"] else ""),
            source_definition_sha256=_digest([metric, field]),
        )

    def item(inventory, family, row, source):
        legacy = family == "legacy"
        return dict(
            source_id=row["review_id"], source_inventory=inventory, source_family=family,
            source_criterion=row["criterion"],
            source_signal=(row["severity"] if legacy else " ".join(row.get("statuses", row.get("possible_source_statuses", ())))),
            source_locator=source + ":" + (row["key"] if legacy else
                                              f"{row['area']}/{row.get('label', row.get('check'))}"),
            source_units="", source_definition_sha256=_digest(row),
        )

    catalog = geo.review_catalog()
    for row in catalog["legacy_branches"]:
        yield item("geo", "legacy", row, "arsnt/validators/geo.py")
    for family, rows in catalog["notebook_findings"].items():
        source = "arsnt/notebooks/geo_qc_lib.py" if family == "built" else "arsnt/notebooks/geo_import_qc_lib.py"
        for row in rows:
            yield item("geo", family, row, source)

    for row in well.review_catalog()["rules"]:
        yield item("well", "dataset", row, well.SOURCE)
    catalog = extended.review_catalog()
    for row in catalog["legacy_branches"]:
        yield item("well", "legacy", row, "arsnt/validators/well.py")
    for row in catalog["notebook_findings"]:
        yield item("well", "notebook", row, "arsnt/notebooks/well_qc_lib.py")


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

    def test_all_proposals_require_owner_review_and_have_missing_state(self):
        for row in self.rows:
            with self.subTest(source_id=row["source_id"]):
                self.assertEqual(row["owner_review"], "pending_engineering_review")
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
