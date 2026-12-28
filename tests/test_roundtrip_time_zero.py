"""The initial states of two runs are compared only at time zero (#393): report step 0, day 0, in both restart files.
A run whose restart file begins later (OPM Flow 2024.10 on a deck asking for restarts only in SCHEDULE) is not
compared at a later common step: both decks are run again for time zero, or the level is unavailable, with why. The
verdict keeps a comparison that couldn't be completed apart from one that matched or differed."""
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from arsnt import remaster
from arsnt.deck import roundtrip
from tests.spe1_template import DECK

SAME = {"PRESSURE": np.array([250.0, 251.0, 252.0]), "SWAT": np.array([0.12, 0.12, 0.2]),
        "SGAS": np.zeros(3), "RS": np.array([100.0, 100.0, 100.0])}


class Restart:
    """A restart file as ERst reads it: report steps, each with its day (DOUBHEAD[0]) and arrays."""

    def __init__(self, steps: dict):
        self.steps = steps                       # step -> (days, {name: array})
        self.report_steps = sorted(steps)

    def has(self, name, step):
        return name in self.steps[step][1]

    def __getitem__(self, key):
        name, step = key
        days, arrays = self.steps[step]
        return np.array([days]) if name == "DOUBHEAD" else arrays[name]


def runs(tmp_path, monkeypatch, original: dict | None, rebuilt: dict | None):
    """Two run folders whose restart files hold the given steps (None: no restart file)."""
    files = {}
    for key, steps in (("original", original), ("rebuilt", rebuilt)):
        d = tmp_path / key
        d.mkdir()
        if steps is not None:
            (d / "CASE.UNRST").write_bytes(b"")
            files[str(d / "CASE.UNRST")] = Restart(steps)
    monkeypatch.setattr(roundtrip, "_restart", lambda path: files[str(path)])
    return tmp_path / "original", tmp_path / "rebuilt"


def changed(**arrays):
    return {**SAME, **{k: np.asarray(v, dtype=float) for k, v in arrays.items()}}


def test_aligned_initial_states_are_compared(tmp_path, monkeypatch):
    a, b = runs(tmp_path, monkeypatch, {0: (0.0, SAME), 1: (31.0, SAME)}, {0: (0.0, SAME)})
    r = roundtrip.compare_init(a, b, "CASE", "CASE")
    assert (r["status"], r["passed"]) == ("done", True)
    assert (r["records"]["original"]["step"], r["records"]["rebuilt"]["days"], r["records"]["from"]) == \
        (0, 0.0, "the runs")


def test_different_initial_states_differ(tmp_path, monkeypatch):
    a, b = runs(tmp_path, monkeypatch, {0: (0.0, SAME)}, {0: (0.0, changed(PRESSURE=[250.0, 251.0, 262.0]))})
    r = roundtrip.compare_init(a, b, "CASE", "CASE")
    assert (r["status"], r["passed"], r["failed"]) == ("done", False, ["PRESSURE"])


def test_an_offset_record_is_never_compared_at_a_later_step(tmp_path, monkeypatch):
    """The original begins at step 1 (day 31), the rebuilt at 0; at their shared step 1 the arrays are the same, which
    proves nothing about time zero."""
    a, b = runs(tmp_path, monkeypatch, {1: (31.0, SAME), 2: (59.0, SAME)}, {0: (0.0, SAME), 1: (31.0, SAME)})
    r = roundtrip.compare_init(a, b, "CASE", "CASE")
    assert (r["status"], r["passed"]) == ("unavailable", None) and "arrays" not in r
    assert r["reason"] == ("no state at time zero to compare: the original run's restart file begins at report "
                           "step 1 (day 31)")


def test_a_missing_record_is_unavailable(tmp_path, monkeypatch):
    a, b = runs(tmp_path, monkeypatch, {0: (0.0, SAME)}, None)
    r = roundtrip.compare_init(a, b, "CASE", "CASE")
    assert (r["status"], r["reason"]) == ("unavailable", "no state at time zero to compare: the rebuilt run has no "
                                                         "restart file")


def test_an_offset_record_is_compared_from_time_zero_runs(tmp_path, monkeypatch):
    a, b = runs(tmp_path, monkeypatch, {1: (31.0, SAME)}, {0: (0.0, SAME)})
    for key, arrays in (("tz_a", SAME), ("tz_b", changed(SWAT=[0.12, 0.3, 0.2]))):
        (tmp_path / key).mkdir()
        (tmp_path / key / "CASE.UNRST").write_bytes(b"")
    files = {str(tmp_path / "original" / "CASE.UNRST"): Restart({1: (31.0, SAME)}),
             str(tmp_path / "rebuilt" / "CASE.UNRST"): Restart({0: (0.0, SAME)}),
             str(tmp_path / "tz_a" / "CASE.UNRST"): Restart({0: (0.0, SAME)}),
             str(tmp_path / "tz_b" / "CASE.UNRST"): Restart({0: (0.0, changed(SWAT=[0.12, 0.3, 0.2]))})}
    monkeypatch.setattr(roundtrip, "_restart", lambda path: files[str(path)])
    r = roundtrip.compare_init(a, b, "CASE", "CASE",
                               time_zero=lambda: (tmp_path / "tz_a", tmp_path / "tz_b", "CASE", "CASE"))
    assert (r["status"], r["passed"], r["failed"]) == ("done", False, ["SWAT"])   # a real difference still shows
    assert r["records"]["from"] == "time-zero runs of both decks" and "report step 1" in r["records"]["because"]


def test_time_zero_runs_that_fail_leave_the_level_unavailable(tmp_path, monkeypatch):
    a, b = runs(tmp_path, monkeypatch, {1: (31.0, SAME)}, {0: (0.0, SAME)})

    def fails():
        raise RuntimeError("OPM Flow failed on CASE.DATA: Error: no licence")
    r = roundtrip.compare_init(a, b, "CASE", "CASE", time_zero=fails)
    assert r["status"] == "unavailable" and r["reason"].endswith(
        "running both decks for time zero failed: OPM Flow failed on CASE.DATA: Error: no licence")


@pytest.mark.parametrize("levels, verdict", [
    ([("static", "done", True), ("init", "done", True), ("dynamic", "done", True)], "match"),
    ([("static", "done", True), ("init", "done", False)], "differs"),
    ([("static", "done", True), ("init", "unavailable", None), ("dynamic", "done", True)], "incomplete"),
    ([("static", "done", True), ("init", "unavailable", None), ("dynamic", "done", False)], "differs"),
])
def test_the_verdict(levels, verdict):
    assert roundtrip.verdict([{"level": lv, "status": st, "passed": ok} for lv, st, ok in levels]) == verdict


def test_the_time_zero_deck_asks_for_restarts_in_solution():
    text = roundtrip.time_zero_text(DECK.read_text())
    lines = [ln.strip() for ln in text.splitlines()]
    sol, sch = lines.index("SOLUTION"), lines.index("SCHEDULE")
    from arsnt.deck.init_view import RESTART_ASK              # #608: Flow's FVFs and pore volume too, unread here
    assert lines[sol + 1: sol + 3] == ["RPTRST", RESTART_ASK.strip()] and sol < sch
    assert "WELSPECS" not in lines[sch:] and "TSTEP" in lines[sch:]


# ---------------------------------------------------------------- with OPM Flow
def _flow():
    pytest.importorskip("opm.io")
    flow = shutil.which("flow")
    if not flow:
        pytest.skip("needs OPM Flow")
    return flow


def _hide_step_zero(monkeypatch, keep="time_zero_"):
    """Restart files as Flow 2024.10 writes them for a deck asking for restarts only in SCHEDULE: no report step 0;
    the time-zero runs' files as they are."""
    real = roundtrip._restart

    class Later:
        def __init__(self, rst):
            self.rst, self.report_steps = rst, [s for s in rst.report_steps if s != 0]

        def has(self, *a):
            return self.rst.has(*a)

        def __getitem__(self, key):
            return self.rst[key]
    monkeypatch.setattr(roundtrip, "_restart",
                        lambda path: real(path) if keep in str(path) else Later(real(path)))


def test_offset_runs_of_one_deck_match_through_time_zero_runs(tmp_path, monkeypatch):
    """SPE1 against itself, its runs' step 0 hidden: compared from real time-zero runs, at report step 0, day 0."""
    flow = _flow()
    from arsnt.sim.runner import run_deck
    src = tmp_path / "deck" / DECK.name
    src.parent.mkdir()
    shutil.copy2(DECK, src)
    for key in ("a", "b"):
        assert run_deck(src, tmp_path / key, flow)["ok"]
    _hide_step_zero(monkeypatch)
    c = roundtrip.compare(tmp_path / "a", tmp_path / "b", src.stem, src.stem, src, src, flow=flow,
                          work=tmp_path / "work")
    init = c["levels"][1]
    assert c["verdict"] == "match" and init["status"] == "done"
    assert init["records"]["from"] == "time-zero runs of both decks"
    assert (init["records"]["original"]["step"], init["records"]["original"]["days"]) == (0, 0.0)
    assert "begins at report step 1" in init["records"]["because"]
    assert src.read_bytes() == DECK.read_bytes()                     # the deck itself unchanged
    c = roundtrip.compare(tmp_path / "a", tmp_path / "b", src.stem, src.stem, src, src)     # no Flow given
    assert c["verdict"] == "incomplete" and c["levels"][1]["status"] == "unavailable"
    assert [lv["level"] for lv in c["levels"]] == ["static", "init", "dynamic"]     # unavailable explains nothing


def test_a_genuinely_different_initial_state_differs_at_time_zero(tmp_path):
    """A rebuilt deck with another datum pressure: its initial pressure differs, found at time zero."""
    flow = _flow()
    src = tmp_path / "a" / DECK.name
    other = tmp_path / "b" / DECK.name
    for d in (src, other):
        d.parent.mkdir()
    shutil.copy2(DECK, src)
    text = DECK.read_text()
    lines = text.splitlines()
    i = next(n for n, ln in enumerate(lines) if ln.strip() == "EQUIL")
    j = next(n for n in range(i + 1, len(lines)) if lines[n].strip() and not lines[n].lstrip().startswith("--"))
    vals = lines[j].split()
    vals[1] = str(float(vals[1]) * 1.1)                  # the pressure at the datum, 10% higher
    lines[j] = " " + " ".join(vals)
    other.write_text("\n".join(lines) + "\n")
    (ra, sa), (rb, sb) = (roundtrip.run_time_zero(src, tmp_path / "tz_a", flow),
                          roundtrip.run_time_zero(other, tmp_path / "tz_b", flow))
    r = roundtrip.compare_init(ra, rb, sa, sb)
    assert r["status"] == "done" and r["passed"] is False and "PRESSURE" in r["failed"]
    assert (r["records"]["original"]["step"], r["records"]["rebuilt"]["step"]) == (0, 0)


def test_a_remaster_with_offset_runs_records_its_times_and_verdict(cfg, tmp_path, monkeypatch):
    """The Remaster's record says which times were compared, and from where, and the verdict apart from the stage."""
    flow = _flow()
    pytest.importorskip("opm.simulators")
    monkeypatch.setattr(remaster, "_flow", lambda _cfg: flow)
    _hide_step_zero(monkeypatch)
    src = tmp_path / "source" / DECK.name
    src.parent.mkdir()
    shutil.copy2(DECK, src)
    r = remaster.run(cfg, src, "SPE1", rebuild=True)
    compare = next(s for s in r["stages"] if s["name"] == "compare")
    init = next(c for c in r["comparison"]["checks"] if c["check"] == "init")
    assert compare["status"] == "done" and r["comparison"]["verdict"] == "match"
    assert init["status"] == "done" and init["detail"]["records"]["from"] == "time-zero runs of both decks"
    saved = json.loads((Path(r["root"]) / "remaster.json").read_text())
    assert saved["comparison"] == json.loads(json.dumps(r["comparison"]))
    assert "**Verdict: match**" in Path(r["outputs"]["report"]).read_text()


def test_an_older_record_says_no_verdict_was_recorded(cfg, tmp_path):
    src = tmp_path / "source" / DECK.name
    src.parent.mkdir()
    shutil.copy2(DECK, src)
    r = remaster.run(cfg, src, "SPE1")
    path = Path(r["root"]) / "remaster.json"
    m = json.loads(path.read_text())
    assert m["comparison"]["verdict"] == "not_run"
    del m["comparison"]                         # as a Remaster run before #393 recorded it
    path.write_text(json.dumps(m))
    st = remaster.status(cfg, "SPE1")
    assert st["comparison"]["verdict"] == "not_recorded" and "run it again" in st["comparison"]["reason"]
    assert "Comparison: not_recorded" in st["spoken_summary"]


# ---------------------------------------------------------------- nothing compared is no match (#397)
class Summary:
    """A summary file as ESmry reads it: its vectors by name; a vector given as None can't be read."""

    def __init__(self, **vectors):
        self.vectors = vectors

    def keys(self):
        return list(self.vectors)

    def __getitem__(self, name):
        if self.vectors[name] is None:
            raise RuntimeError(f"can't read {name}")
        return np.asarray(self.vectors[name], dtype=float)


def summaries(monkeypatch, a: Summary, b: Summary):
    files = {"A.SMSPEC": a, "B.SMSPEC": b}
    monkeypatch.setattr(roundtrip, "_summary", lambda path: files[Path(path).name])
    return Path("A.SMSPEC"), Path("B.SMSPEC")


@pytest.mark.parametrize("a, b, why", [
    (Summary(TIME=[1], FOPT=[2]), Summary(TIME=[2], FOPT=[8]), "the runs share no report time"),
    (Summary(TIME=[0, 1], FOPT=[0, 7]), Summary(TIME=[0, 1], FGPT=[0, 9]), "the runs share no summary vector"),
    (Summary(TIME=[0, 1], FOPT=None), Summary(TIME=[0, 1], FOPT=[0, 7]),
     "none of the 1 summary vectors they share could be read"),
], ids=["no-common-time", "no-common-vector", "unreadable"])
def test_a_dynamic_level_that_compared_nothing_is_unavailable(monkeypatch, a, b, why):
    """Codex's two examples (#397) and an unreadable vector: none is a match, and the comparison is incomplete."""
    r = roundtrip.compare_summary(*summaries(monkeypatch, a, b))
    assert (r["status"], r["passed"], r["reason"]) == ("unavailable", None, f"nothing to compare: {why}")
    levels = [{"level": "static", "status": "done", "passed": True}, {"level": "init", "status": "done", "passed": True},
              r]
    assert roundtrip.verdict(levels) == "incomplete"


def test_a_dynamic_mismatch_and_match_with_real_samples(monkeypatch):
    r = roundtrip.compare_summary(*summaries(monkeypatch, Summary(TIME=[0, 1, 2], FOPT=[0, 7, 9], FGPT=None),
                                             Summary(TIME=[0, 1, 2], FOPT=[0, 7, 12], FGPT=[0, 1, 2])))
    assert (r["status"], r["passed"], r["failed"], r["vectors_compared"], r["times_compared"]) == \
        ("done", False, ["FOPT"], 1, 3)
    assert r["unreadable_vectors"] == ["FGPT"]                       # said, not hidden
    r = roundtrip.compare_summary(*summaries(monkeypatch, Summary(TIME=[0, 1], FOPT=[0, 7]),
                                             Summary(TIME=[0, 1, 2], FOPT=[0, 7, 9])))
    assert (r["status"], r["passed"], r["vectors_compared"], r["times_compared"]) == ("done", True, 1, 2)


def test_initial_states_that_share_no_array_are_unavailable(tmp_path, monkeypatch):
    a, b = runs(tmp_path, monkeypatch, {0: (0.0, {"PRESSURE": SAME["PRESSURE"]})}, {0: (0.0, {"SWAT": SAME["SWAT"]})})
    r = roundtrip.compare_init(a, b, "CASE", "CASE")
    assert r["status"] == "done" and r["passed"] is False         # one has PRESSURE, the other not: a difference
    other = tmp_path / "other"
    other.mkdir()
    a, b = runs(other, monkeypatch, {0: (0.0, {"OTHER": [1.0]})}, {0: (0.0, {"OTHER": [1.0]})})
    r = roundtrip.compare_init(a, b, "CASE", "CASE")
    assert (r["status"], r["passed"]) == ("unavailable", None) and "neither initial state holds" in r["reason"]


def test_a_remaster_whose_runs_compare_nothing_is_incomplete(cfg, tmp_path, monkeypatch):
    """Through the Remaster: the dynamic check unavailable, with why, and the verdict incomplete, not match."""
    _flow()
    pytest.importorskip("opm.simulators")
    monkeypatch.setattr(roundtrip, "_summary",          # the source's at day 1, the rebuilt's at day 2
                        lambda path: Summary(TIME=[1.0 if "run_source" in str(path) else 2.0], FOPT=[1.0]))
    src = tmp_path / "source" / DECK.name
    src.parent.mkdir()
    shutil.copy2(DECK, src)
    r = remaster.run(cfg, src, "SPE1", rebuild=True)
    dyn = next(c for c in r["comparison"]["checks"] if c["check"] == "dynamic")
    assert (dyn["status"], dyn["passed"], dyn["reason"]) == ("unavailable", None,
                                                             "nothing to compare: the runs share no report time")
    assert r["comparison"]["verdict"] == "incomplete" and dyn["detail"]["vectors_compared"] == 0
    assert dyn["detail"]["unreadable_vectors"] == []
    report = Path(r["outputs"]["report"]).read_text()
    assert "**Verdict: incomplete**" in report and "the runs share no report time" in report


# ---------------------------------------------------------------- invalid samples are no match (#400)
NAN, INF = float("nan"), float("inf")


@pytest.mark.parametrize("a, b, d, bad", [
    ([0.0, 1.0], [0.0, 1.0], 0.0, 0),
    ([1.0, NAN], [1.0, 1.0], 0.0, 1), ([1.0, 1.0], [1.0, NAN], 0.0, 1),
    ([1.0, INF], [1.0, 1.0], 0.0, 1), ([1.0, 1.0], [1.0, -INF], 0.0, 1),
    ([NAN, NAN], [NAN, NAN], None, 2), ([INF], [INF], None, 1),
], ids=["finite", "nan-a", "nan-b", "inf-a", "-inf-b", "nan-only", "inf-only"])
def test_rel_compares_finite_pairs_and_counts_the_rest(a, b, d, bad):
    got, _i, n = roundtrip._rel(a, b)
    assert (got, n) == (d, bad)


def test_a_finite_mismatch_is_never_masked_by_an_invalid_sample(monkeypatch):
    """Codex's example (#400): the first samples differ by 100, the second is NaN: it differs, and says so."""
    r = roundtrip.compare_summary(*summaries(monkeypatch, Summary(TIME=[0, 1], FOPT=[0.0, 1.0]),
                                             Summary(TIME=[0, 1], FOPT=[100.0, NAN])))
    assert (r["status"], r["passed"], r["failed"], r["invalid"]) == ("done", False, ["FOPT"], {"FOPT": 1})
    assert roundtrip.verdict([{"level": "static", "status": "done", "passed": True}, r]) == "differs"


@pytest.mark.parametrize("a, b, reason", [
    ([1.0, 2.0], [1.0, NAN], "invalid samples (NaN or infinite) in FOPT (1): those can't be shown to be the same"),
    ([1.0, INF], [1.0, 2.0], "invalid samples (NaN or infinite) in FOPT (1): those can't be shown to be the same"),
    ([NAN, NAN], [NAN, NAN], "nothing to compare: no summary vector has a finite sample in both runs"),
], ids=["nan-beside-a-match", "inf-beside-a-match", "invalid-only"])
def test_invalid_samples_without_a_difference_are_unavailable(monkeypatch, a, b, reason):
    r = roundtrip.compare_summary(*summaries(monkeypatch, Summary(TIME=[0, 1], FOPT=a), Summary(TIME=[0, 1], FOPT=b)))
    assert (r["status"], r["passed"], r["reason"]) == ("unavailable", None, reason)
    assert roundtrip.verdict([{"level": "static", "status": "done", "passed": True}, r]) == "incomplete"


def test_finite_controls_still_match_and_differ(monkeypatch):
    r = roundtrip.compare_summary(*summaries(monkeypatch, Summary(TIME=[0, 1], FOPT=[0.0, 7.0], FGPT=[1.0, 2.0]),
                                             Summary(TIME=[0, 1], FOPT=[0.0, 7.0], FGPT=[1.0, 2.0])))
    assert (r["status"], r["passed"], r["vectors_compared"]) == ("done", True, 2) and "invalid" not in r
    r = roundtrip.compare_summary(*summaries(monkeypatch, Summary(TIME=[0, 1], FOPT=[0.0, 7.0]),
                                             Summary(TIME=[0, 1], FOPT=[0.0, 8.0])))
    assert (r["status"], r["passed"], r["failed"]) == ("done", False, ["FOPT"])


@pytest.mark.parametrize("pressure, status, passed", [
    ([250.0, NAN, 252.0], "unavailable", None),          # the same where finite, one NaN: not shown to be the same
    ([260.0, NAN, 252.0], "done", False),                # a finite difference beside it: it differs
], ids=["nan-only", "nan-and-mismatch"])
def test_an_initial_state_with_invalid_samples(tmp_path, monkeypatch, pressure, status, passed):
    a, b = runs(tmp_path, monkeypatch, {0: (0.0, SAME)}, {0: (0.0, changed(PRESSURE=pressure))})
    r = roundtrip.compare_init(a, b, "CASE", "CASE")
    assert (r["status"], r["passed"], r["invalid"]) == (status, passed, {"PRESSURE": 1})
    assert r["arrays"]["PRESSURE"]["invalid_samples"] == 1


def test_a_static_array_with_invalid_samples_and_one_of_another_shape():
    out, fails, invalid = {}, [], {}
    roundtrip._judge("PORO", [0.2, NAN], [0.2, 0.2], 1e-6, out, fails, invalid)
    r = roundtrip._settle({"level": "static", "status": "done", "passed": True, "failed": fails, "arrays": out},
                          invalid, "")
    assert (r["status"], r["passed"]) == ("unavailable", None) and "PORO (1)" in r["reason"]
    roundtrip._judge("PERMX", [1.0, 2.0], [1.0, 2.0, 3.0], 1e-6, out, fails, invalid)
    assert out["PERMX"] == {"shape": [[2], [3]]} and fails == ["PERMX"]           # no Infinity in the record
    json.dumps(out, allow_nan=False)


def test_a_remaster_with_an_invalid_sample_is_incomplete_and_its_records_are_standard_json(cfg, tmp_path, monkeypatch):
    """Through a real Remaster: one rebuilt vector with a NaN sample beside matching ones. The dynamic check is
    unavailable, the verdict incomplete, and remaster.json and report.json hold no NaN or Infinity."""
    _flow()
    pytest.importorskip("opm.simulators")
    real = roundtrip._summary

    class WithNaN:
        def __init__(self, smry):
            self.smry = smry

        def keys(self):
            return self.smry.keys()

        def __getitem__(self, name):
            v = np.array(self.smry[name], dtype=float)
            if name == "FOPR":
                v[len(v) // 2] = NAN            # a sample inside the times both runs have
            return v
    monkeypatch.setattr(roundtrip, "_summary",
                        lambda path: WithNaN(real(path)) if "run_rebuilt" in str(path) else real(path))
    src = tmp_path / "source" / DECK.name
    src.parent.mkdir()
    shutil.copy2(DECK, src)
    r = remaster.run(cfg, src, "SPE1", rebuild=True)
    dyn = next(c for c in r["comparison"]["checks"] if c["check"] == "dynamic")
    assert (dyn["status"], dyn["passed"]) == ("unavailable", None) and "FOPR (1)" in dyn["reason"]
    assert r["comparison"]["verdict"] == "incomplete"

    def no_constant(name):
        raise AssertionError(f"{name} is not standard JSON")
    root = Path(r["root"])
    for f in (root / "remaster.json", root / "reports" / "report.json"):
        json.loads(f.read_text(), parse_constant=no_constant)
    assert "**Verdict: incomplete**" in (root / "reports" / "report.md").read_text()
