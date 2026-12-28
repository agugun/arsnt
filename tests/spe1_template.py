"""The SPE1 study the suite starts from (#356): SPE1CASE1's deck read into a study, its four models built from it and
approved by a person, its deck built and its initial state waiting for acceptance, as `arsnt study init --sample spe1`
leads a user through. Built once per test run and copied for each test (tests/template.py).

The deck is OPM's (tests/data/spe1/NOTICE.md): 10 x 10 x 3 cells, a gas injector and a producer, 10 years.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from tests import template as T

DECK = Path(__file__).with_name("data") / "spe1" / "SPE1CASE1.DATA"
DECK_SHA256 = "c2fbc2d9e29af0c9abcc5d27ec1fcdf9543fc23fb945d481639a0eddd950266f"
STUDY = "SPE1"
KINDS = ("fluid", "geo", "res", "well")      # geo before res and well: both are on its grid


def _ok(r: dict) -> dict:
    if not r.get("ok", True):
        raise RuntimeError(r.get("message") or r.get("spoken_summary") or str(r))
    return r


def build(cfg, name: str = STUDY, deck: Path = DECK, requirement: str = "Learn ARSNT on sample data: SPE1 from its "
          "deck", includes: tuple[Path, ...] = ()) -> dict:
    """The study in cfg's workspace, every step through the profile that does it; a person (the reviewer) approves
    each model. Returns the deck build's result, with "study" and the four "models" ({kind: version_id}). Another
    deck, with the files it includes, makes another study the same way (SPE9, tests/spe9_template.py, #622)."""
    from arsnt.cli import _study_build
    from arsnt.core import db, studies
    from arsnt.servers.data_server import DataService, wrap
    from tests.study_start import start_study
    call = lambda prof, tool, **k: _ok(wrap(DataService(prof, cfg), tool)(**k))  # noqa: E731
    con = db.connect(cfg.database)
    start_study(cfg, name=name, requirement=requirement)
    inbox = Path(studies.status(con, name)["study"]["folder"]) / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    for f in (deck, *includes):
        shutil.copy(f, inbox / f.name)                    # as the sample study's inbox holds it
    call("data", "start_task", name=name)
    m = call("data", "load_deck_data", name=name, deck_path=deck.name)
    assert m["all_ready"], m.get("issues") or m
    call("data", "complete_task", name=name, result={})
    rv = DataService("reviewer", cfg)
    models = {}
    for kind in KINDS:
        call(kind, "start_task", name=name)
        r = _ok(_study_build(cfg, con, kind, name))
        vid = r["version_id"]
        if r.get("status") != "approved":                 # a person approves it, on its QC report
            rid = rv.get_qc_report(kind=kind, version_id=vid)["qc_report"]["id"]
            _ok(rv.approve(kind=kind, version_id=vid, qc_report_file_id=rid))
        call(kind, "complete_task", name=name, result={"version_id": vid})
        models[kind] = vid
    rv.con.close()
    call("deck", "start_task", name=name)
    d = _ok(_study_build(cfg, con, "deck", name))
    con.close()
    return {**d, "study": name, "models": models}


def _build(folder: Path) -> dict:
    from arsnt.core import db
    from arsnt.core.config import Config
    cfg = Config(database=folder / "opm.db", file_store=folder / "files")
    db.init_db(cfg.database)
    for sub in ("inbox", "qc"):
        (cfg.file_store / sub).mkdir(parents=True, exist_ok=True)
    return build(cfg)


def template() -> tuple[Path, dict]:
    return T.template("spe1", _build)


def clone(cfg) -> dict:
    """SPE1's four models approved, its deck built and its initial state waiting for acceptance, in cfg's workspace
    (a copy of the run's template)."""
    return T.clone(cfg, "spe1", _build)


def deck_path(cfg) -> str:
    """The SPE1 deck's path in cfg's workspace, its four models approved (a copy of the run's template)."""
    return clone(cfg)["path"]
