"""testing/deck_study_check.py (#182): a deck-only compare passes when every difference left is a drop the import
reported (items OPM Flow refuses); any other difference fails it."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("deck_study_check",
                                              Path(__file__).parent.parent / "testing" / "deck_study_check.py")
dsc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dsc)

DROP = "dropped as OPM Flow doesn't support them: EQLOPTS MOBILE, EQLOPTS QUIESC, PRIORITY (in the original)"


def _report(*schedule_diffs, arrays_ok=True):
    return {"passed": False, "deck": {"sections": [
        {"section": "grid", "passed": True, "differences": []},
        {"section": "arrays", "passed": arrays_ok, "differences": [] if arrays_ok else ["PORV: max relative 0.09"]},
        {"section": "schedule", "passed": not schedule_diffs, "differences": list(schedule_diffs)}]}}


def test_only_reported_drops_pass_and_are_named():
    assert dsc.judge(_report(DROP)) == (True, ["EQLOPTS MOBILE", "EQLOPTS QUIESC", "PRIORITY"], [])


def test_any_other_difference_fails():
    passed, drops, other = dsc.judge(_report(DROP, "passthrough: same keywords, different text in EDIT:PORV"))
    assert not passed and drops and other == ["passthrough: same keywords, different text in EDIT:PORV"]
    passed, _, other = dsc.judge(_report(DROP, arrays_ok=False))
    assert not passed and other == ["PORV: max relative 0.09"]


def test_no_report_fails():
    assert dsc.judge({})[0] is False
