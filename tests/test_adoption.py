"""The study's adopted case (#680, M0A): approval adopts a study's first version of a kind (D1); a replacement is
adopted only by the engineer (`arsnt study adopt`, D3); a reopened task keeps its adopted result as the baseline."""
import json
from contextlib import closing

import pytest

from arsnt import contract
from arsnt.core import db, files, models, readiness, studies
from arsnt.servers.data_server import DataService
from tests.test_contract import _run, _toml
from tests.test_study_readiness import STUDY, _submitted


@pytest.fixture
def con(cfg):
    with closing(db.connect(cfg.database)) as c:
        studies.init_study(c, cfg.file_store / "studies", STUDY, "When does the water break through?")
        _status(c, "data", "done")
        _status(c, "fluid", "in_progress")
        c.commit()
        yield c


def _status(con, task, status, result=None):
    sid = studies._study(con, STUDY)["id"]
    con.execute("UPDATE study_tasks SET status = ?, result_json = COALESCE(?, result_json) WHERE study_id = ? AND "
                "task = ?", (status, json.dumps(result) if result else None, sid, task))


def _task(con, task):
    return studies._task(con, studies._study(con, STUDY)["id"], task)


def _approve(cfg, con, qc_file):
    """A fluid version submitted with its QC captured, approved by a person (the reviewer profile)."""
    vid, fid, at = _submitted(con, qc_file)
    con.commit()
    svc = DataService("reviewer", cfg)
    with closing(svc.con):
        return vid, svc.approve(kind="fluid", version_id=vid, qc_report_file_id=fid, qc_ready_at=at)


def _fluid(cfg, con):
    return next(c for c in readiness.study_readiness(cfg, con, STUDY)["components"] if c["component"] == "fluid")


def test_approval_adopts_a_first_version_and_completes_its_task(cfg, con, qc_file):
    vid, r = _approve(cfg, con, qc_file)
    assert r["adoptions"] == [{"study": STUDY, "task": "fluid", "adopted": True}]
    assert f"Adopted in study {STUDY}" in r["spoken_summary"]
    t = _task(con, "fluid")
    assert t["status"] == "done" and t["result"]["version_id"] == vid
    case = studies.adopted(con, STUDY)
    assert case["fluid"]["version_id"] == vid and case["fluid"]["current"] is True
    assert case["deck"] is None and case["run"] is None
    # an agent completing it afterwards, as before #680, is a no-op, not an error
    out = studies.complete_task(con, STUDY, "fluid", {"version_id": vid})
    assert out["already_done"] is True and out["unlocked"] == []        # the deck waits for geo, res and well too
    _status(con, "geo", "done", {"version_id": 1})
    for kind in ("res", "well"):                                         # an agent told what geo's adoption unlocked
        _status(con, kind, "ready" if kind == "res" else "waiting")
    assert studies.complete_task(con, STUDY, "geo", {"version_id": 1})["unlocked"] == ["res"]
    f = _fluid(cfg, con)
    assert f["status"] == "accepted" and f["adopted"]["version_id"] == vid and f["next_action"] is None


def test_a_newer_approved_version_is_not_adopted_until_the_engineer_adopts_it(cfg, con, qc_file, tmp_path, capsys):
    v1, _ = _approve(cfg, con, qc_file)
    _status(con, "deck", "done", {"deck_id": 7, "deck": STUDY})
    _status(con, "run", "done", {"run_id": 3, "out_dir": "runs/3"})
    con.commit()
    v2, r = _approve(cfg, con, qc_file)
    assert r["adoptions"] == [] and "Adopted" not in r["spoken_summary"]
    assert _task(con, "fluid")["result"]["version_id"] == v1           # the baseline is kept (D3)
    f = _fluid(cfg, con)
    assert f["status"] == "accepted" and f["adopted"]["version_id"] == v1
    assert "not yet adopted: the study still uses" in f["reason"]
    assert f["next_action"] == f"adopt it when you want the study to use it: arsnt study adopt {STUDY} fluid {v2}"

    code, out, err = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "study", "adopt", STUDY, "fluid", str(v2),
                          "--json")
    data = json.loads(out)
    assert (code, err) == (0, "")
    assert set(contract.COMMANDS["study adopt"]["json"]) == set(data)
    assert data["schema"] == contract.COMMANDS["study adopt"]["dataset_schema"]
    assert data["adopted"]["version_id"] == v2 and data["waiting_again"] == ["deck", "run"]
    assert _task(con, "fluid")["result"]["version_id"] == v2
    assert [_task(con, t)["status"] for t in ("deck", "run")] == ["waiting", "waiting"]
    case = studies.adopted(con, STUDY)        # the old deck and run stay the baseline until they are rebuilt
    assert case["deck"] == {"deck_id": 7, "deck": STUDY, "current": False, "task_status": "waiting"}
    assert case["run"]["run_id"] == 3 and case["run"]["current"] is False
    res = readiness.study_readiness(cfg, con, STUDY)["reservoir"]
    assert res["adopted"] == {"deck_id": 7, "run_id": 3, "current": False}
    assert any(e["event"] == "adopted" for e in studies.events(con, STUDY))


def test_adopt_refuses_what_it_cant_adopt_and_changes_nothing(cfg, con, qc_file, tmp_path, capsys):
    v1, _ = _approve(cfg, con, qc_file)
    draft, _, _ = _submitted(con, qc_file)                 # submitted, not approved
    con.commit()
    toml = str(_toml(cfg, tmp_path))
    before = cfg.database.read_bytes()
    for vid, why in ((draft, "qc_ready"), (v1, "already")):
        code, out, err = _run(capsys, "--config", toml, "study", "adopt", STUDY, "fluid", str(vid), "--json")
        assert code == 1 and out == "" and why in err
    assert cfg.database.read_bytes() == before
    _status(con, "res", "waiting")
    con.commit()
    code, out, err = _run(capsys, "--config", toml, "study", "adopt", STUDY, "res", str(v1), "--json")
    assert code == 1 and "waits for" in err


def test_guarded_adopt_cli_refuses_a_stale_baseline(cfg, con, qc_file, tmp_path, capsys):
    v1, _ = _approve(cfg, con, qc_file)
    v2, _ = _approve(cfg, con, qc_file)
    v3, _ = _approve(cfg, con, qc_file)
    sid = studies._study(con, STUDY)["id"]
    toml = str(_toml(cfg, tmp_path))
    args = ("--config", toml, "study", "adopt", STUDY, "fluid")
    expected = ("--expected-study-id", str(sid), "--expected-adopted-version", str(v1),
                "--expected-task-status", "done")
    code, out, err = _run(capsys, *args, str(v3), "--json", *expected)
    data = json.loads(out)
    assert (code, err) == (0, "") and data["adopted"]["version_id"] == v3
    assert data["schema"] == contract.COMMANDS["study adopt"]["dataset_schema"]
    assert set(data) == set(contract.COMMANDS["study adopt"]["json"])
    before = tuple(con.iterdump())
    code, out, err = _run(capsys, *args, str(v2), "--json", *expected)
    assert code == 1 and not out and "baseline changed" in err and "refresh" in err
    assert tuple(con.iterdump()) == before
    code, out, err = _run(capsys, *args, str(v2), "--json", "--expected-study-id", str(sid))
    assert code == 1 and not out and "all three expected" in err
    assert tuple(con.iterdump()) == before


def test_a_reopened_task_keeps_its_version_as_the_baseline(cfg, con, qc_file):
    v1, _ = _approve(cfg, con, qc_file)
    studies.reopen_task(con, STUDY, "fluid", actor="eng")
    con.commit()
    case = studies.adopted(con, STUDY)
    assert case["fluid"]["version_id"] == v1 and case["fluid"]["current"] is False
    v2, r = _approve(cfg, con, qc_file)
    assert r["adoptions"] == []                            # a baseline to keep: approval doesn't replace it
    assert _task(con, "fluid")["status"] == "ready"
    out = studies.adopt(con, STUDY, "fluid", v2, actor="eng")
    assert out["adopted"]["version_id"] == v2 and _task(con, "fluid")["status"] == "done"


def test_a_task_that_cant_take_it_is_reported_and_the_approval_stands(cfg, con, qc_file):
    _status(con, "fluid", "waiting")
    con.commit()
    vid, r = _approve(cfg, con, qc_file)
    assert r["adoptions"] == [{"study": STUDY, "task": "fluid", "adopted": False,
                               "reason": "its fluid task is waiting (it waits for data)"}]
    assert "Not adopted in" in r["spoken_summary"]
    assert models.header(con, "fluid", vid)["status"] == "approved"
    assert _task(con, "fluid")["result"] is None


def test_another_studys_model_is_not_adopted(cfg, con, qc_file):
    studies.init_study(con, cfg.file_store / "studies", "Other", "Another question")
    con.commit()
    _, r = _approve(cfg, con, qc_file)
    assert [a["study"] for a in r["adoptions"]] == [STUDY]
    assert studies.adopted(con, "Other")["fluid"] is None


def test_spe1_adopts_its_models_on_approval_and_its_deck_on_acceptance(cfg, spe1):
    """The sample path (#285's count): each approval completed its model's task; accepting the deck's initial
    state completes the deck task, with no `study task ... complete` typed."""
    from arsnt.deck import init_review
    with closing(db.connect(cfg.database)) as c:
        case = studies.adopted(c, "SPE1")
        assert {k: case[k]["version_id"] for k in ("fluid", "geo", "res", "well")} == spe1["models"]
        assert case["deck"] is None
        r = init_review.accept(cfg, c, spe1["deck_id"], "eng")
        assert r["adoptions"] == [{"study": "SPE1", "task": "deck", "adopted": True}]
        t = studies._task(c, studies._study(c, "SPE1")["id"], "deck")
        assert t["status"] == "done" and t["result"]["deck_id"] == spe1["deck_id"]
        assert studies._task(c, studies._study(c, "SPE1")["id"], "run")["status"] == "ready"
        res = readiness.study_readiness(cfg, c, "SPE1")["reservoir"]
        assert res["status"] == "accepted"
        assert res["adopted"] == {"deck_id": spe1["deck_id"], "run_id": None, "current": True}   # no run yet


def _second_version(cfg, con, kind):
    """Version 2 of SPE1's `kind`, built as `arsnt study build` does and approved by a person."""
    from arsnt.cli import _study_build
    r = _study_build(cfg, con, kind, "SPE1")
    assert r["ok"], r
    svc = DataService("reviewer", cfg)
    with closing(svc.con):
        rid = svc.get_qc_report(kind=kind, version_id=r["version_id"])["qc_report"]["id"]
        assert svc.approve(kind=kind, version_id=r["version_id"], qc_report_file_id=rid)["ok"]
    return r["version_id"]


def _states(con, *tasks):
    sid = studies._study(con, "SPE1")["id"]
    return [studies._task(con, sid, t)["status"] for t in tasks]


def _adopt_in_terminal(cfg, tmp_path, capsys, kind, vid):
    code, out, err = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "study", "adopt", "SPE1", kind, str(vid))
    assert (code, err) == (0, "")
    return out


def test_the_deck_is_built_again_on_a_newly_adopted_version(cfg, spe1_deck, tmp_path, capsys):
    """#821: the deck became waiting on adoption and nothing made it ready, so its rebuild was refused."""
    from arsnt.cli import _study_build
    from arsnt.deck import init_review
    with closing(db.connect(cfg.database)) as c:
        vid = _second_version(cfg, c, "fluid")
        assert readiness.study_readiness(cfg, c, "SPE1")["reservoir"]["next_action"] is None      # not adopted yet
        out = _adopt_in_terminal(cfg, tmp_path, capsys, "fluid", vid)
        assert "build the deck again (arsnt study build deck SPE1 --complete)" in out and "build res" not in out
        assert _states(c, "deck", "run") == ["ready", "waiting"]
        t = studies._task(c, studies._study(c, "SPE1")["id"], "deck")
        assert not t["note"] and t["result"]["deck_id"] == spe1_deck                    # the old deck: the baseline
        res = readiness.study_readiness(cfg, c, "SPE1")["reservoir"]
        assert res["status"] == "accepted" and res["adopted"]["current"] is False
        assert "the study now uses SPE1_Oil v2, which this deck isn't built on" in res["reason"]
        assert "current" not in res["reason"] and "arsnt study build deck SPE1" in res["next_action"]

        studies.start_task(c, "SPE1", "deck", actor="eng", cfg=cfg)
        d = _study_build(cfg, c, "deck", "SPE1")
        assert d["ok"], d
        assert c.execute("SELECT fluid_version_id FROM decks WHERE id = ?", (d["deck_id"],)).fetchone()[0] == vid
        init_review.accept(cfg, c, d["deck_id"], "eng")
        studies.complete_task(c, "SPE1", "deck", {"deck_id": d["deck_id"]}, actor="eng", cfg=cfg)
        assert _states(c, "deck", "run") == ["done", "ready"]
        res = readiness.study_readiness(cfg, c, "SPE1")["reservoir"]
        assert res["next_action"] is None and "accepted and current" in res["reason"]


def test_a_newly_adopted_geological_version_has_rock_and_well_built_again_first(cfg, spe1_deck, tmp_path, capsys):
    with closing(db.connect(cfg.database)) as c:
        out = _adopt_in_terminal(cfg, tmp_path, capsys, "geo", _second_version(cfg, c, "geo"))
        assert out.index("arsnt study build res SPE1") < out.index("arsnt study build well SPE1") \
            < out.index("arsnt study build deck SPE1")
        assert _states(c, "res", "well", "deck", "run") == ["ready", "ready", "waiting", "waiting"]
        for kind, deck in (("res", "waiting"), ("well", "ready")):
            studies.start_task(c, "SPE1", kind, actor="eng")
            studies.adopt(c, "SPE1", kind, _second_version(cfg, c, kind), actor="eng")
            assert _states(c, kind, "deck") == ["done", deck]
