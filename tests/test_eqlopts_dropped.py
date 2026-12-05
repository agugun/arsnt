"""EQLOPTS items OPM Flow refuses (#177): Volve's 'QUIESC' and 'MOBILE'. The importer drops them, keeps the rest of
EQLOPTS, and says where they were; the data manager warns; the rebuilt deck runs in Flow where the source can't;
the deck compare keeps naming them as a difference from the source."""
from pathlib import Path

import pytest

from arsnt.core import db, studies
from arsnt.data import deck_source
from arsnt.deck.importer import import_deck

pytest.importorskip("opm.io")


def _deck(cfg, tmp_path, items: str) -> Path:
    from tests.test_importer import hello_deck
    t = Path(hello_deck(cfg)).read_text()
    assert t.startswith("RUNSPEC\n") or "\nRUNSPEC\n" in t
    (tmp_path / "EQL.INC").write_text(f"-- equilibration options\nEQLOPTS\n {items} /\n")
    t = t.replace("RUNSPEC\n", "RUNSPEC\nINCLUDE\n 'EQL.INC' /\n", 1)
    if "THPRES" in items:                     # the option needs the keyword (no barriers here)
        t = t.replace("\nSOLUTION\n", "\nREGIONS\nEQLNUM\n 300*1 /\n\nSOLUTION\nTHPRES\n/\n", 1) \
            if "\nREGIONS\n" not in t else t.replace("\nSOLUTION\n", "\nSOLUTION\nTHPRES\n/\n", 1).replace(
                "\nREGIONS\n", "\nREGIONS\nEQLNUM\n 300*1 /\n", 1)
    p = tmp_path / "EQL.DATA"
    p.write_text(t)
    return p


def test_unsupported_items_are_dropped_and_located(cfg, tmp_path):
    imp = import_deck(_deck(cfg, tmp_path, "'THPRES' 'QUIESC' 'MOBILE'"), tmp_path / "imp")
    [d] = imp["coverage"]["dropped"]
    assert d["items"] == ["QUIESC", "MOBILE"] and Path(d["file"]).name == "EQL.INC" and d["line"] == 2
    assert "plain equilibration" in d["handling"]
    kept = [x["raw_text"] for xs in imp["spec"]["passthrough"].values() for x in xs if x["keyword"] == "EQLOPTS"]
    assert kept == ["EQLOPTS\n 'THPRES' /\n"]


def test_the_data_manager_warns(cfg, tmp_path):
    deck = _deck(cfg, tmp_path, "'QUIESC' 'MOBILE'")     # first: the hello template brings its own database
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "EQ", "a deck with EQLOPTS QUIESC", years=1)
    deck_source.load_deck(con, "EQ", deck)
    msgs = [r[0] for r in con.execute("SELECT message FROM data_issues WHERE item = 'EQLOPTS'")]
    assert len(msgs) == 1 and msgs[0].startswith("EQLOPTS QUIESC, MOBILE at EQL.INC line 2: dropped"), msgs


def test_the_rebuilt_deck_runs_and_the_compare_names_them(cfg, tmp_path):
    pytest.importorskip("opm.simulators")
    from arsnt.deck.deck_compare import compare_decks
    from arsnt.deck.import_pipeline import import_to_drafts, verify
    from tests.test_importer import approve
    deck = _deck(cfg, tmp_path, "'QUIESC' 'MOBILE'")
    imp = import_deck(deck, tmp_path / "imp")
    assert [c["handling"] for c in imp["coverage"]["keywords"] if c["keyword"] == "EQLOPTS"] == ["dropped"]
    assert import_to_drafts(cfg, str(deck), "EQ2")["ok"]
    approve(cfg, "EQ2")
    v = verify(cfg, "EQ2")
    assert v["stage"] == "run original" and v["rebuilt"]["ok"], v["spoken_summary"]   # Flow refuses the source only
    built = Path(v["rebuilt"]["deck_path"]) if v["rebuilt"].get("deck_path") else None
    con = db.connect(cfg.database)
    built = built or Path(con.execute("SELECT f.path FROM decks d JOIN files f ON f.id = d.deck_file_id "
                                      "ORDER BY d.id DESC LIMIT 1").fetchone()["path"])
    assert "EQLOPTS" not in built.read_text()
    c = compare_decks(deck, built)
    sched = next(s for s in c["sections"] if s["section"] == "schedule")
    assert not c["passed"] and any("EQLOPTS MOBILE, EQLOPTS QUIESC (in the original)" in d
                                   for d in sched["differences"]), sched["differences"]
