"""A deck's file is its own (#245): each build writes decks/<name>/<deck id>/<NAME>.DATA, so a rebuild never writes
over an earlier deck's file, and `arsnt data verify <study>` checks the study's decks against their recorded sha256
(an earlier deck written over before 1.0.0 is noted, not failed)."""
from pathlib import Path

import pytest

from arsnt.core import db, studies
from arsnt.core.files import sha256_of
from arsnt.data import store
from arsnt.deck import build as b

pytest.importorskip("opm.simulators")          # the hello deck


def _file(con, deck_id):
    return con.execute("SELECT f.id, f.path, f.sha256 FROM decks d JOIN files f ON f.id = d.deck_file_id "
                       "WHERE d.id = ?", (deck_id,)).fetchone()


def _rebuild(cfg, con, deck_id, monkeypatch):
    monkeypatch.setattr(b, "opm_parse_check", lambda p: (False, "not parsed in this test"))   # no Flow run
    d = con.execute("SELECT * FROM decks WHERE id = ?", (deck_id,)).fetchone()
    spec = {"name": d["name"], **{k: d[f"{k}_version_id"] for k in ("fluid", "geo", "res", "well")}}
    return b.build_deck(spec, cfg, origin="demo")["deck_id"]


def test_a_rebuild_keeps_the_earlier_decks_file(cfg, hello_deck, monkeypatch):
    con = db.connect(cfg.database)
    decks = [hello_deck, _rebuild(cfg, con, hello_deck, monkeypatch), _rebuild(cfg, con, hello_deck, monkeypatch)]
    files = [_file(con, d) for d in decks]
    assert len({f["path"] for f in files}) == 3
    for d, f in zip(decks, files):
        p = Path(f["path"])
        assert p.parent.name == str(d) and p.name == "HELLO.DATA" and sha256_of(p) == f["sha256"]

    studies.init_study(con, cfg.studies_dir, "HELLO", "base case")       # its deck is HELLO
    v = store.verify(con, "HELLO")
    assert v["decks"] == 3 and not v["not_ok"] and "3 deck file(s) are as built" in v["spoken_summary"]
    Path(files[2]["path"]).write_text("-- edited by hand\n")
    Path(files[1]["path"]).unlink()
    v = store.verify(con, "HELLO")
    assert sorted((b["deck_id"], b["status"]) for b in v["not_ok"]) == [(decks[1], "missing"), (decks[2], "changed")]
    assert "2 deck file(s) changed or gone" in v["spoken_summary"]


def test_a_deck_written_over_before_1_0_is_noted_not_failed(cfg, hello_deck, monkeypatch):
    con = db.connect(cfg.database)
    later = _rebuild(cfg, con, hello_deck, monkeypatch)
    old, new = _file(con, hello_deck), _file(con, later)
    # before 1.0.0 both builds wrote the same path: the later deck's file at the earlier one's place
    Path(old["path"]).write_bytes(Path(new["path"]).read_bytes())
    con.execute("UPDATE files SET path = ? WHERE id = ?", (old["path"], new["id"]))
    con.commit()
    studies.init_study(con, cfg.studies_dir, "HELLO", "base case")
    v = store.verify(con, "HELLO")
    assert not v["not_ok"]
    assert [(o["deck_id"], o["overwritten_by"]) for o in v["decks_overwritten"]] == [(hello_deck, later)]
    assert "rebuild one to get its file back" in v["spoken_summary"]
