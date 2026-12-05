"""Decks Eclipse accepts and OPM's parser refuses by default (#92): an extra record (Volve's ROCK, read as text where
a keyword was expected) and more tables than a keyword's dimension declares (Volve's RSVD) are tolerated, each listed
with its file and line; any other refusal is a message naming the file and line, not a traceback."""
from pathlib import Path

import pytest

from arsnt.core import db, studies
from arsnt.data import deck_source
from arsnt.deck.importer import ImportError_, parse

pytest.importorskip("opm.io")


def _deck(cfg, tmp_path, *edits) -> Path:
    from tests.hello_template import clone
    t = Path(clone(cfg)["path"]).read_text()
    for a, b in edits:
        assert a in t, a
        t = t.replace(a, b, 1)
    p = tmp_path / "ECL.DATA"
    p.write_text(t)
    return p


EXTRA_ROCK = ("ROCK\n 200 4.5e-05 /\n", "ROCK\n 200 4.5e-05 /\n 250 4.0e-05 / #2 a second region's\n")
EXTRA_RSVD = ("RSVD\n 0 83.02710086\n 10000 83.02710086\n/\n",
              "RSVD\n 0 83.02710086\n 10000 83.02710086\n/\n 0 80\n 10000 80\n/\n")


def test_what_eclipse_accepts_is_tolerated_and_listed(cfg, tmp_path):
    deck = _deck(cfg, tmp_path, EXTRA_ROCK, EXTRA_RSVD)
    lines = deck.read_text().splitlines()
    tolerated = []
    d, st = parse(deck, tolerated)
    assert st.grid().nactive == 300
    by_kw = {t["keyword"]: t for t in tolerated}
    assert set(by_kw) == {"ROCK", "RSVD"}
    assert "#2 a second region" in lines[by_kw["ROCK"]["line"] - 1]
    assert "Too many records" in by_kw["RSVD"]["problem"] and "dropped" in by_kw["RSVD"]["handling"]
    assert all(Path(t["file"]) == deck for t in tolerated)
    assert len(d["ROCK"]) == 1                       # OPM keeps what TABDIMS declares


def test_data_from_deck_lists_what_was_tolerated(cfg, tmp_path):
    deck = _deck(cfg, tmp_path, EXTRA_ROCK)
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "T1", "a deck with an extra ROCK record", years=1)
    deck_source.load_deck(con, "T1", deck)
    msgs = [r[0] for r in con.execute("SELECT message FROM data_issues WHERE item = 'ROCK'")]
    assert len(msgs) == 1 and "ECL.DATA line" in msgs[0] and "tolerated" in msgs[0], msgs


def test_any_other_refusal_is_a_message(cfg, tmp_path):
    deck = _deck(cfg, tmp_path, ("EQUIL\n 2000 200", "EQUIL\n 2000 abc"))
    with pytest.raises(ImportError_, match=r"ECL\.DATA.*line \d+"):
        parse(deck)
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "T2", "a deck OPM refuses", years=1)
    from arsnt.core.errors import ToolError
    with pytest.raises(ToolError, match="OPM's parser refuses ECL.DATA"):
        deck_source.load_deck(con, "T2", deck, write=False)
