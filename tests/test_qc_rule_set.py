"""#811: the approved QC classification as a pinned rule set."""
from collections import Counter
from pathlib import Path

import pytest

from arsnt.validators import qc_rule_set as Q

ROOT = Path(__file__).resolve().parents[1]
# rows per topic, as the two decisions on #439 state them
SIZES = {"A1": 8, "A2": 17, "A3": 6, "A4": 3, "A5": 2, "A6": 6, "A7": 2, "A8": 4, "A9": 5, "A10": 2,
         "B1": 26, "B2": 16, "B3": 9, "B4": 15, "B5": 10, "B6": 11, "B7": 13, "B8": 12, "B9": 11, "B10": 2, "B11": 5}


def by_id():
    return {r["rule_id"]: r for r in Q.pinned()["rules"]}


def test_every_topic_has_the_rules_decided_on():
    assert Counter(d["decision"] for d in Q.decided().values()) == SIZES and sum(SIZES.values()) == 185
    rules = Q.pinned()["rules"]
    assert len(by_id()) == len(rules) == 187
    assert Counter(r["severity"] for r in rules) == {"mandatory": 129, "material": 51, "advisory": 7}


@pytest.mark.parametrize("rule, severity, on, reasons", [
    ("rock.numeric.swof.krw", "mandatory", None, ["table_not_normalized"]),
    ("rock.notebook.scal.swof_present", "advisory", None, []),
    ("geo.built.kvkh", "mandatory", None, ["imported_grid"]),
    ("geo.imported.kvkh", "material", None, []),
    ("well.notebook.grid_extent", "material", None, []),
    ("well.notebook.producer_rates", "advisory", None, []),
    ("well.notebook.trajectory_present", "mandatory", None, ["completions_by_cell"]),
    ("well.legacy.completion_required", "mandatory", None, ["well_never_opens"]),
    ("well.notebook.perforated_length.outside", "mandatory", "fail", []),
    ("well.notebook.perforated_length.partly_outside", "material", "warn", []),
    ("well.source.events.event_control_consistency.invalid", "mandatory", "fail", []),
    ("well.source.events.event_control_consistency.no_control", "material", "warn", []),
    ("well.notebook.well_opens", "material", None, []),
])
def test_what_was_decided_one_by_one(rule, severity, on, reasons):
    r = by_id()[rule]
    assert (r["severity"], r["on"], r["not_applicable_reasons"]) == (severity, on, reasons)


def test_a_split_check_covers_each_outcome_it_can_give():
    outcomes = {r["source_id"]: set(r["source_signal"].split()) - {"pass"} for r in Q.source_rows()}
    for source, parts in Q.SPLIT.items():
        assert {on for on, _, _ in parts} == outcomes[source]


def test_a_changed_definition_or_decision_is_refused(monkeypatch):
    monkeypatch.setitem(Q.EXCEPTIONS, "well.notebook.dogleg", "advisory")
    with pytest.raises(ValueError, match="needs a new version"):
        Q.pinned()
    monkeypatch.undo()
    rows = list(Q.source_rows())
    monkeypatch.setattr(Q, "source_rows", lambda: [
        dict(r, source_definition_sha256="0" * 64) if r["source_id"] == "geo.built.kvkh" else r for r in rows])
    with pytest.raises(ValueError, match="needs a new version"):
        Q.pinned()


def test_only_the_justifications_use_it():
    assert Q.STATUS == "material_in_use_mandatory_inactive"
    users = [p.name for p in (ROOT / "arsnt").rglob("*.py")
             if p.name != "qc_rule_set.py" and "qc_rule_set" in p.read_text()]
    assert users == ["warning_review.py"]
