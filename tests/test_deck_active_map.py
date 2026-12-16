"""Decks where OPM deactivates more cells than ACTNUM (#93): zero pore volume, MINPV, PINCH (Volve: 386,892 cells in
ACTNUM, 203,522 active). The importer places OPM's arrays on the grid through OPM's own map of its active cells,
fills the cells it dropped (PORO 0), keeps ACTNUM and MINPV, and the rebuilt deck drops the same cells."""
from pathlib import Path

import numpy as np
import pytest

from arsnt.deck.importer import active_cells, import_deck, parse
from tests.spe1_template import deck_path
from tests.test_importer import roundtrip

pytest.importorskip("opm.simulators")


def _dropped(cfg, tmp_path, minpv=False) -> Path:
    t = Path(deck_path(cfg)).read_text()
    assert "PORO\n 300*0.3 /" in t
    t = t.replace("PORO\n 300*0.3 /", "PORO\n 10*0 290*0.2 /")          # OPM drops the first 10 cells: PORV 0
    if minpv:
        t = t.replace("\nINIT\n", "\nINIT\n\nMINPV\n 1 /\n", 1)
    p = tmp_path / "HOLES.DATA"
    p.write_text(t)
    return p


def test_opm_s_active_cells_are_placed_on_the_grid(cfg, tmp_path):
    deck = _dropped(cfg, tmp_path)
    _, st = parse(deck)
    assert st.grid().nactive == 290
    idx = active_cells(deck, 300)
    assert list(idx) == list(range(10, 300))
    imp = import_deck(deck, tmp_path / "imp")
    assert imp["grid"]["nactive"] == 290 and imp["grid"]["nactive_actnum"] == 300
    poro = next(p for p in imp["geo"]["props"] if p["keyword"] == "PORO")
    vals = Path(poro["file"]).read_text().split()[1:-1]
    assert [float(v) for v in vals[:10]] == [0.0] * 10 and float(vals[10]) == pytest.approx(0.2)


def test_a_deck_with_dropped_cells_round_trips(cfg, tmp_path):
    r, v = roundtrip(cfg, str(_dropped(cfg, tmp_path, minpv=True)), "HOLES")
    assert v["ok"]
