"""A study's readiness in engineering terms, read only (#660, M0A): each component and the Reservoir case as Not
started, In progress, Ready for review, Accepted or Needs attention, from the states Core already keeps."""
import json
from contextlib import closing

import pytest

from arsnt import contract
from arsnt.core import db, files, models, readiness, review, studies
from arsnt.core.errors import ToolError
from arsnt.deck import init_review
from arsnt.fluid import capture_lifecycle
from tests.conftest import fluid_rows
from tests.test_contract import _run, _toml
from tests.test_init_qc_dataset import _seed_validated_deck

STUDY = "FieldA"


@pytest.fixture
def con(cfg):
    with closing(db.connect(cfg.database)) as c:
        studies.init_study(c, cfg.file_store / "studies", STUDY, "When does the water break through?")
        c.commit()
        yield c


def _fluid_draft(con):
    vid = models.create_version(con, "fluid", f"{STUDY}_Oil",
                                {"unit_system": "METRIC", "phases": "OIL,WATER,GAS"})["version_id"]
    for table, rows in fluid_rows().items():
        models.write_tables(con, "fluid", vid, table, rows)
    return vid


def _capture(con, vid, fid, at, state):
    with con:
        con.execute("BEGIN")
        capture_lifecycle.record(con, vid, fid, at, state)


def _submitted(con, qc_file, captured=True):
    """Submitted for review; submitting records fluid's automatic QC as pending until its capture runs (#624)."""
    vid = _fluid_draft(con)
    fid = files.register_file(con, qc_file, "qc_report")
    header = models.submit_for_review(con, "fluid", vid, fid)
    if captured:
        _capture(con, vid, fid, header["qc_ready_at"], "captured")
    return vid, fid, header["qc_ready_at"]


def _fluid(cfg, con):
    return next(c for c in readiness.study_readiness(cfg, con, STUDY)["components"] if c["component"] == "fluid")


# --- components ---

def test_a_new_study_has_nothing_started_and_the_read_writes_nothing(con, cfg, tmp_path, capsys):
    before = cfg.database.read_bytes()
    code, out, err = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "study", "readiness", STUDY, "--json")
    data = json.loads(out)
    assert (code, err) == (0, "")
    assert set(contract.COMMANDS["study readiness"]["json"]) == set(data)
    assert data["schema"] == {"name": "arsnt.study_readiness", "version": 1}
    assert [c["component"] for c in data["components"]] == ["geo", "fluid", "res", "well"]
    assert [c["name"] for c in data["components"]] == ["Geological", "Fluid", "Rock", "Well"]
    assert all(c["status"] == "not_started" for c in [*data["components"], data["reservoir"]])
    assert data["components"][1]["next_action"] == f"build it: arsnt study build fluid {STUDY} --complete"
    assert data["reservoir"]["reason"] == "no deck is built yet"
    assert data["statuses"][0] == {"status": "not_started", "label": "Not started", "count": 5}
    assert data["engineering_acceptance"]["state"] == "not_evaluated"
    assert cfg.database.read_bytes() == before


def test_an_unknown_study_is_refused_on_stderr(cfg, tmp_path, capsys):
    code, out, err = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "study", "readiness", "Nope", "--json")
    assert code == 1 and out == "" and "Nope" in err


def test_the_text_form_names_each_component(con, cfg, tmp_path, capsys):
    code, out, _ = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "study", "readiness", STUDY)
    assert code == 0 and "Geological not started" in out and "next: build it" in out


def test_a_draft_is_in_progress(con, cfg):
    _fluid_draft(con)
    f = _fluid(cfg, con)
    assert f["status"] == "in_progress" and f["label"] == "In progress"
    assert f["latest"]["status"] == "draft" and f["latest_approved"] is None
    assert "not yet submitted" in f["reason"]


def test_a_submitted_version_is_ready_for_review(con, cfg, qc_file):
    vid, _, _ = _submitted(con, qc_file)
    f = _fluid(cfg, con)
    assert f["status"] == "ready_for_review"
    assert f["detail"]["review_guard"] is None and f["detail"]["automatic_qc"] == "captured"
    assert f"arsnt review approve fluid {vid}" in f["next_action"]


def test_open_change_comments_need_attention(con, cfg, qc_file):
    vid, _, _ = _submitted(con, qc_file)
    fb = review.add_comment(con, "fluid", vid, "the bubble point looks low", "engineer", severity="change")
    f = _fluid(cfg, con)
    assert f["status"] == "needs_attention"            # maintainer's decision: the engineer has something to answer
    assert f["detail"]["open_change_comments"] == [fb["id"]]
    assert f"#{fb['id']}" in f["reason"] and "arsnt review thread" in f["next_action"]


def test_a_changed_report_needs_attention(con, cfg, qc_file):
    _submitted(con, qc_file)
    qc_file.write_text("changed bytes")
    f = _fluid(cfg, con)
    assert f["status"] == "needs_attention" and f["detail"]["review_guard"] == "report_changed"


def test_approved_is_accepted_and_kept_beside_a_new_draft(con, cfg, qc_file):
    vid, fid, at = _submitted(con, qc_file)
    models.decide(con, "fluid", vid, "approved", "engineer", fid, qc_ready_at=at)
    f = _fluid(cfg, con)
    assert f["status"] == "accepted" and f["next_action"] is None
    assert f["latest_approved"]["version_id"] == vid
    new = _fluid_draft(con)
    f = _fluid(cfg, con)
    assert f["status"] == "in_progress"                # the latest version is what's worked on (D2)
    assert f["latest"]["version_id"] == new and f["latest_approved"]["version_id"] == vid


def test_rejected_needs_attention(con, cfg, qc_file):
    vid, fid, at = _submitted(con, qc_file)
    models.decide(con, "fluid", vid, "rejected", "engineer", fid, comment="wrong separator", qc_ready_at=at)
    f = _fluid(cfg, con)
    assert f["status"] == "needs_attention" and "rejected" in f["reason"]


@pytest.mark.parametrize("state,status", [("pending", "in_progress"), ("failed", "needs_attention"),
                                          ("captured", "ready_for_review")])
def test_fluid_automatic_qc(con, cfg, qc_file, state, status):
    vid, fid, at = _submitted(con, qc_file, captured=False)
    assert _fluid(cfg, con)["detail"]["automatic_qc"] == "pending"        # as submitting leaves it
    _capture(con, vid, fid, at, state)
    f = _fluid(cfg, con)
    assert f["status"] == status and f["detail"]["automatic_qc"] == state
    if state != "captured":
        assert f"arsnt fluid retry-auto-qc {vid} --report-id {fid} --submitted-at '{at}'" in f["next_action"]


def test_a_lifecycle_that_cannot_be_read_is_never_passed(con, cfg, qc_file, monkeypatch):
    _submitted(con, qc_file)

    def bad(*a):
        raise ValueError("invalid automatic fluid QC lifecycle observation")
    monkeypatch.setattr(capture_lifecycle, "latest", bad)
    f = _fluid(cfg, con)
    assert f["status"] == "needs_attention" and f["detail"]["automatic_qc"] == "failed"


def test_a_study_without_a_model_name(con, cfg):
    spec = json.loads(con.execute("SELECT spec_json FROM studies WHERE name = ?", (STUDY,)).fetchone()[0])
    del spec["models"]["well"]
    con.execute("UPDATE studies SET spec_json = ? WHERE name = ?", (json.dumps(spec), STUDY))
    well = readiness.study_readiness(cfg, con, STUDY)["components"][3]
    assert well["status"] == "not_started" and well["reason"] == "no well model is named in the study"


# --- the Reservoir case: the study's latest deck ---


def _deck(con, status="validated"):
    """A deck named as the study's. The first seeds four approved component versions; later ones reuse them."""
    first = con.execute("SELECT fluid_version_id, geo_version_id, res_version_id, well_version_id FROM decks "
                        "ORDER BY id LIMIT 1").fetchone()
    if first is None:
        deck_id = _seed_validated_deck(con, name=STUDY)
        first = con.execute("SELECT fluid_version_id, geo_version_id, res_version_id, well_version_id FROM decks "
                            "WHERE id = ?", (deck_id,)).fetchone()
        con.execute("DELETE FROM decks WHERE id = ?", (deck_id,))
    fluid = first[0]
    deck_id = con.execute(
        "INSERT INTO decks (name, requirement_text, spec_json, fluid_version_id, geo_version_id, res_version_id, "
        "well_version_id, status, origin) VALUES (?, 'Base case', '{}', ?, ?, ?, ?, ?, 'built')",
        (STUDY, fluid, first[1], first[2], first[3], status)).lastrowid
    con.commit()
    return deck_id


def _decide(con, deck_id, decision):
    con.execute("INSERT INTO init_reviews (deck_id, decision, reviewer, comment, init_view_sha256, view_json) "
                "VALUES (?, ?, 'engineer', 'checked', 'sha', '{}')", (deck_id, decision))


@pytest.fixture
def init_checks(monkeypatch):
    """Stand-ins for the view and its checks (the real ones run on Flow in tests/test_m3_gate.py)."""
    state = {"view": True, "not_current": None, "stale": None}

    def view(cfg, con, deck_id):
        if not state["view"]:
            raise ToolError("invalid_input", "no view")
        return {"deck_id": deck_id}, "sha"
    monkeypatch.setattr(init_review, "_view", view)
    monkeypatch.setattr(init_review, "not_the_decks", lambda *a, **k: state["not_current"])
    monkeypatch.setattr(init_review, "_stale", lambda *a, **k: state["stale"])
    return state


def _res(cfg, con):
    return readiness.study_readiness(cfg, con, STUDY)["reservoir"]


@pytest.mark.parametrize("deck_status,status", [("draft", "in_progress"), ("failed", "needs_attention")])
def test_a_deck_not_validated(con, cfg, init_checks, deck_status, status):
    _deck(con, deck_status)
    assert _res(cfg, con)["status"] == status


def test_the_initialization_states(con, cfg, init_checks):
    deck_id = _deck(con)
    init_checks["view"] = False
    r = _res(cfg, con)
    assert r["status"] == "in_progress" and f"arsnt deck init {deck_id}" in r["next_action"]
    assert r["deck"] == {"id": deck_id, "name": STUDY, "status": "validated"}
    init_checks["view"] = True
    r = _res(cfg, con)
    assert r["status"] == "ready_for_review" and f"arsnt review accept-init {deck_id}" in r["next_action"]
    assert r["detail"]["view_current"] is True and r["detail"]["initialization"] == "waiting"
    init_checks["not_current"] = "its deck file changed"
    r = _res(cfg, con)
    assert r["status"] == "needs_attention" and "its deck file changed" in r["reason"]
    assert r["detail"]["view_current"] is False
    init_checks["not_current"] = None
    _decide(con, deck_id, "accepted")
    assert _res(cfg, con)["status"] == "accepted"
    init_checks["stale"] = "the Flow options changed"
    r = _res(cfg, con)
    assert r["status"] == "needs_attention" and "the Flow options changed" in r["reason"]


def test_a_rejected_initialization_needs_attention(con, cfg, init_checks):
    _decide(con, _deck(con), "rejected")
    r = _res(cfg, con)
    assert r["status"] == "needs_attention" and r["detail"]["initialization"] == "rejected"


def test_the_latest_deck_is_the_case(con, cfg, init_checks):
    _deck(con, "failed")
    newer = _deck(con)
    assert _res(cfg, con)["deck"]["id"] == newer


def test_a_deck_that_cannot_be_checked_is_never_accepted(con, cfg, monkeypatch):
    _deck(con)

    def broken(*a, **k):
        raise RuntimeError("disk gone")
    monkeypatch.setattr(init_review, "_view", broken)
    r = _res(cfg, con)
    assert r["status"] == "needs_attention" and "disk gone" in r["reason"]
