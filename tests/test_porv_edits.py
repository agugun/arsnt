"""Edit operators in EDIT (#175), as Volve has them: MULTIREG and MULTIPLY on PORV, MAXVALUE on TRANZ. PORV is
written once, with every edit applied, in EDIT (Flow refuses PORV in GRID), and the deck's PORV edits are not written
again. TRANZ isn't an array OPM's field properties hold, so its edits are carried through as the deck has them.
The rebuilt deck runs in Flow with the source's PORV and TRANZ."""
from pathlib import Path

import pytest

pytest.importorskip("opm.simulators")

EDIT = """EDIT
MULTIREG
 'PORV' 0.5 2 'M' /
/
MAXVALUE
 'TRANZ' 0.5 1 10 1 10 1 3 /
/
MULTIPLY
 'PORV' 3.0 1 5 1 5 1 1 /
/

"""


def _deck(cfg, tmp_path) -> Path:
    from tests.test_importer import hello_deck
    t = Path(hello_deck(cfg)).read_text()
    assert "PORO\n 300*0.2 /\n" in t and "\nPROPS\n" in t and "\nEDIT\n" not in t
    t = t.replace("PORO\n 300*0.2 /\n", "PORO\n 300*0.2 /\nMULTNUM\n 150*1 150*2 /\n", 1)
    t = t.replace("\nPROPS\n", "\n" + EDIT + "PROPS\n", 1)
    p = tmp_path / "EDITS.DATA"
    p.write_text(t)
    return p


def test_porv_is_written_once_in_edit_and_tranz_edits_are_kept(cfg, tmp_path):
    from arsnt.deck.importer import import_deck
    imp = import_deck(_deck(cfg, tmp_path), tmp_path / "imp")
    pt = imp["spec"]["passthrough"]
    assert [x["keyword"] for x in pt.get("GRID", []) if x["keyword"] == "PORV"] == []
    assert [x["keyword"] for x in pt["EDIT"]] == ["PORV", "MAXVALUE"], pt["EDIT"]
    assert pt["EDIT"][1]["raw_text"].split("\n")[1].split()[:2] == ["'TRANZ'", "0.5"]
    assert not any("PORV" in x["raw_text"] for x in pt["EDIT"] if x["keyword"] != "PORV")   # no edit applied twice


def test_the_rebuilt_deck_has_the_source_s_porv_and_tranz(cfg, tmp_path):
    from tests.test_importer import roundtrip
    r, v = roundtrip(cfg, str(_deck(cfg, tmp_path)), "EDITS")
    st = v["comparison"]["levels"][0]
    assert {"PORV", "TRANZ"} <= set(st["arrays"]) and not st["failed"], st
