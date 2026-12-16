"""Edit operators in EDIT (#175), as Volve has them: MULTIREG and MULTIPLY on PORV, MAXVALUE on TRANZ. PORV is
written once, with every edit applied, in EDIT (Flow refuses PORV in GRID), and the deck's PORV edits are not written
again, where OPM reads the written values back exactly. TRANZ isn't an array OPM's field properties hold, so its
edits are carried through as the deck has them. The rebuilt deck runs in Flow with the source's PORV and TRANZ.

On SPE1, a FIELD deck (#360): OPM's field properties are SI, and an array written into the deck is in the deck's
units. No deck value reaches some SI pore volumes there (the doubles a value in rb times 0.159 makes are coarser
than SI's), so the deck's own PORV edits are kept instead, as TRANZ's are."""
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


def _deck(cfg, tmp_path, edit: str = EDIT) -> Path:
    from tests.spe1_template import DECK
    t = DECK.read_text()
    assert "PORO\n-- Constant porosity of 0.3 throughout all 300 grid cells\n   \t300*0.3 /\n" in t and "\nEDIT\n" not in t
    t = t.replace("   \t300*0.3 /\n", "   \t300*0.3 /\nMULTNUM\n 150*1 150*2 /\n", 1)
    t = t.replace("\nPROPS\n", "\n" + edit + "PROPS\n", 1)
    p = tmp_path / "EDITS.DATA"
    p.write_text(t)
    return p


def test_porv_edits_are_kept_where_porv_cant_be_written_exactly(cfg, tmp_path):
    """In FIELD units no deck value reaches some of SPE1's SI pore volumes (#360): the deck's own PORV edits are kept,
    as the deck has them, and PORV isn't written, so OPM computes it as the source does. TRANZ's edits are kept too."""
    from arsnt.deck.importer import import_deck
    imp = import_deck(_deck(cfg, tmp_path), tmp_path / "imp")
    pt = imp["spec"]["passthrough"]
    assert not any(x["keyword"] == "PORV" for sec in pt.values() for x in sec)        # not written
    assert [x["keyword"] for x in pt["EDIT"]] == ["MAXVALUE", "MULTIREG", "MULTIPLY"], pt["EDIT"]
    assert [x["raw_text"].split("\n")[1].split()[0] for x in pt["EDIT"]] == ["'TRANZ'", "'PORV'", "'PORV'"]
    assert not imp["coverage"]["inexact_cells"]


def test_the_rebuilt_deck_has_the_source_s_porv_and_tranz(cfg, tmp_path):
    from tests.test_importer import roundtrip
    r, v = roundtrip(cfg, str(_deck(cfg, tmp_path)), "EDITS")
    st = v["comparison"]["levels"][0]
    assert {"PORV", "TRANZ"} <= set(st["arrays"]) and not st["failed"], st


def test_a_written_array_is_in_the_deck_s_units(cfg, tmp_path):
    """DEPTH set to 8400 ft in every cell: OPM holds 8400 x 0.3048 m, which a deck value reaches exactly, so DEPTH is
    written, in feet (#360). OPM reads an edit on DEPTH and Flow refuses one: this deck is read, not run."""
    import re
    from arsnt.deck.importer import import_deck
    imp = import_deck(_deck(cfg, tmp_path, "EDIT\nEQUALS\n 'DEPTH' 8400 /\n/\n\n"), tmp_path / "imp")
    inc = [x for x in imp["spec"]["passthrough"]["EDIT"] if x["keyword"] == "DEPTH"]
    assert len(inc) == 1 and "INCLUDE" in inc[0]["raw_text"], imp["spec"]["passthrough"]["EDIT"]
    values = Path(re.search(r"'(.+)'", inc[0]["raw_text"]).group(1)).read_text().split()[1:-1]
    assert {float(v) for v in values} == {8400.0}, values[:3]                   # feet, not 2560.32 m


def test_the_factor_is_opm_s():
    from arsnt.deck.importer import si_factor
    assert si_factor("Field", "PORV") == pytest.approx(0.158987294928)       # rb in m3
    assert si_factor("Field", "DEPTH") == pytest.approx(0.3048)              # ft in m
    assert si_factor("Field", "PCW") == pytest.approx(6894.757293)           # psi in Pa
    assert si_factor("Metric", "PCW") == pytest.approx(1e5)                  # bar in Pa
    assert si_factor("Metric", "PORV") == si_factor("Field", "SWL") == 1.0
    assert si_factor("Field", "NOSUCH") is None
