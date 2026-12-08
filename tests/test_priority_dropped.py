"""PRIORITY (#180): OPM Flow refuses it as critical, but only GCONPRI and WELPRI use its priority formula. Volve has
neither, so the importer drops it with a warning, as the EQLOPTS items (#177); a deck that uses it is refused."""
from pathlib import Path

import pytest

from arsnt.core import db, studies
from arsnt.data import deck_source
from arsnt.deck.importer import ImportError_, import_deck

pytest.importorskip("opm.io")

PRIORITY = "PRIORITY\n 7 0.0 1.0 1.0 0.0 0.0 0.0 1.0 0.0 /\n\n"


def _deck(cfg, tmp_path, extra: str = "") -> Path:
    from tests.test_importer import hello_deck
    t = Path(hello_deck(cfg)).read_text()
    assert "\nSCHEDULE\n" in t
    t = t.replace("\nSCHEDULE\n", "\nSCHEDULE\n" + PRIORITY + extra, 1)
    p = tmp_path / "PRI.DATA"
    p.write_text(t)
    return p


def test_priority_nothing_uses_is_dropped(cfg, tmp_path):
    deck = _deck(cfg, tmp_path)
    line = deck.read_text().splitlines().index("PRIORITY") + 1
    imp = import_deck(deck, tmp_path / "imp")
    [d] = imp["coverage"]["dropped"]
    assert d["keyword"] == "PRIORITY" and d["items"] == [] and d["line"] == line and "changes nothing" in d["handling"]
    assert [c["handling"] for c in imp["coverage"]["keywords"] if c["keyword"] == "PRIORITY"] == ["dropped"]
    texts = [x["raw_text"] for xs in imp["spec"]["passthrough"].values() for x in xs] + \
            [x["raw_text"] for x in imp["spec"]["schedule_extra"]]
    assert not any("PRIORITY" in t for t in texts)


def test_a_deck_that_uses_priority_is_refused(cfg, tmp_path):
    deck = _deck(cfg, tmp_path, "WELPRI\n 'PROD1' 1 /\n/\n\n")
    with pytest.raises(ImportError_, match="PRIORITY with WELPRI: OPM Flow can't do prioritised group control"):
        import_deck(deck, tmp_path / "imp")


def test_the_data_manager_warns(cfg, tmp_path):
    deck = _deck(cfg, tmp_path)                 # first: the hello template brings its own database
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "PRI", "a deck with PRIORITY", years=1)
    deck_source.load_deck(con, "PRI", deck)
    msgs = [r[0] for r in con.execute("SELECT message FROM data_issues WHERE item = 'PRIORITY'")]
    assert len(msgs) == 1 and msgs[0].startswith("PRIORITY at PRI.DATA line "), msgs


def test_the_rebuilt_deck_runs_and_the_compare_names_it(cfg, tmp_path):
    pytest.importorskip("opm.simulators")
    from arsnt.deck.deck_compare import compare_decks
    from arsnt.deck.import_pipeline import import_to_drafts, verify
    from tests.test_importer import approve
    deck = _deck(cfg, tmp_path)
    assert import_to_drafts(cfg, str(deck), "PRI2")["ok"]
    approve(cfg, "PRI2")
    v = verify(cfg, "PRI2")
    assert v["stage"] == "run original" and v["rebuilt"]["ok"], v["spoken_summary"]   # Flow refuses the source only
    con = db.connect(cfg.database)
    built = Path(con.execute("SELECT f.path FROM decks d JOIN files f ON f.id = d.deck_file_id "
                             "ORDER BY d.id DESC LIMIT 1").fetchone()["path"])
    assert "PRIORITY" not in built.read_text()
    sched = next(s for s in compare_decks(deck, built)["sections"] if s["section"] == "schedule")
    assert any("doesn't support them: PRIORITY (in the original)" in d for d in sched["differences"]), sched


def test_oldtran_is_dropped(cfg, tmp_path):
    """#267: SPE10 Model 2 has OLDTRAN in its GRID section; Flow refuses it, and on its cartesian grid it changes
    nothing: dropped with a warning, so the rebuilt deck initialises."""
    from tests.test_importer import hello_deck
    t = Path(hello_deck(cfg)).read_text()
    t = t.replace("\nGRID\n", "\nGRID\n\nOLDTRAN\n\n", 1)
    deck = tmp_path / "OLD.DATA"
    deck.write_text(t)
    imp = import_deck(deck, tmp_path / "imp")
    [d] = imp["coverage"]["dropped"]
    assert d["keyword"] == "OLDTRAN" and "doesn't support it" in d["handling"]
    texts = [x["raw_text"] for xs in imp["spec"]["passthrough"].values() for x in xs]
    assert not any("OLDTRAN" in x for x in texts)
