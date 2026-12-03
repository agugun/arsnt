"""After data from-deck (or from-study), the study's period is the deck's, and it reads back (#90): the studies table
and study.json both hold the deck's start and end dates (an end date replaces the init's `years`), study_data's deck
dataset reports them, and an event says what the period was."""
import json
from pathlib import Path

import pytest

from arsnt.core import db, studies
from arsnt.data import deck_source, store


def period(con, name):
    st = studies.status(con, name)
    on_disk = json.loads((Path(st["study"]["folder"]) / "study.json").read_text())
    return st["study"]["spec"], on_disk


def test_the_study_takes_the_deck_s_period_and_reads_it_back(cfg):
    pytest.importorskip("opm.io")
    from tests.hello_template import clone
    deck = clone(cfg)["path"]
    con = db.connect(cfg.database)
    for name in ("D1", "D2"):
        studies.init_study(con, cfg.studies_dir, name, "the deck's period", start_date="2000-01-01", years=5)
    want = deck_source.load_deck(con, "D1", deck, write=False)["deck"]
    start, end = want["start_date"], want["end_date"]
    assert (start, end) != ("2000-01-01", None) and end
    spec, on_disk = period(con, "D1")
    assert spec["start_date"] == "2000-01-01" and spec["years"] == 5       # a check writes nothing

    deck_source.load_deck(con, "D1", deck)
    deck_source.copy_input(con, "D2", "D1")
    for name in ("D1", "D2"):
        spec, on_disk = period(con, name)
        for s in (spec, on_disk):
            assert (s["start_date"], s["end_date"]) == (start, end) and "years" not in s, (name, s)
        ds = store.inventory(con, studies.status(con, name)["study"]["id"])["datasets"]["deck"]
        assert (ds["start_date"], ds["end_date"]) == (start, end)
        ev = [e for e in studies.events(con, name) if e["event"] == "period"]
        detail = json.loads(ev[0]["detail"]) if isinstance(ev[0]["detail"], str) else ev[0]["detail"]
        assert len(ev) == 1 and detail["from"] == {"start_date": "2000-01-01", "years": 5}
        assert detail["to"] == {"start_date": start, "end_date": end}
