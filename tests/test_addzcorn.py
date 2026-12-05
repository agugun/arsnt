"""ADDZCORN applied to ZCORN (#174): OPM Flow refuses ADDZCORN (Volve's fault throws), so the importer adds the
shifts to ZCORN itself. A deck with the shifted ZCORN and no ADDZCORN has OPM's own cell depths and volumes of the
deck with ADDZCORN, for every form: a box with and without continuity, one corner (an I or J limit zero), TOP,
BOTTOM and BOTH."""
import re

import numpy as np
import pytest

from arsnt.deck.addzcorn import AddZcornError, corner_shifts, zcorn_text

pytest.importorskip("opm.io")
from opm.io.ecl_state import EclipseState  # noqa: E402
from opm.io.parser import ParseContext, Parser  # noqa: E402

NX, NY, NZ = 4, 3, 2
RECORDS = """ -10.0  0 2  2 0  1 2  0 2  2 0 /
 3 2 2 1 1 2 2 /
 7 1 1 2 2 1 1 1* 1* 1* 1* TOP /
 -2 3 0 0 2 1 2 /
 4 0 3 0 2 1 2 /
 5 2 3 1 2 1 2 1* 3 1 1* /
 1 2 3 2 2 2 2 1* 1* 1* 1* BOTTOM /
"""


def _deck(addz: str = "", zcorn: str | None = None) -> str:
    coord = [v for j in range(NY + 1) for i in range(NX + 1) for v in (i * 100.0, j * 100.0, 2000.0,
                                                                       i * 100.0, j * 100.0, 2100.0)]
    z = [2000.0 + (k + t) * 10.0 for k in range(NZ) for t in (0, 1) for _ in range(4 * NX * NY)]
    n = NX * NY * NZ
    return (f"RUNSPEC\nDIMENS\n {NX} {NY} {NZ} /\nOIL\nWATER\nMETRIC\nSTART\n 1 JAN 2020 /\nEQLDIMS\n/\nTABDIMS\n/\n"
            f"GRID\nSPECGRID\n {NX} {NY} {NZ} 1 F /\nCOORD\n {' '.join(map(repr, coord))} /\n"
            f"{zcorn or 'ZCORN' + chr(10) + ' '.join(map(repr, z)) + ' /' + chr(10)}{addz}\n"
            f"PORO\n {n}*0.2 /\nPERMX\n {n}*100 /\nPERMY\n {n}*100 /\nPERMZ\n {n}*10 /\n"
            "PROPS\nPVTW\n 200 1 4e-5 0.5 0 /\nPVDO\n 100 1.1 1\n 300 1.05 1.2 /\nDENSITY\n 800 1000 1 /\n"
            "ROCK\n 200 4e-5 /\nSWOF\n 0.2 0 1 0\n 1.0 1 0 0 /\nSOLUTION\nEQUIL\n 2005 200 2100 0 /\n"
            "SCHEDULE\nTSTEP\n 1 /\nEND\n")


def _geometry(text: str) -> np.ndarray:
    g = EclipseState(Parser().parse_string(text, ParseContext())).grid()
    return np.array([[g.getCellDepth(i), g.getCellVolume(i)] for i in range(g.cartesianSize)])


@pytest.mark.parametrize("rec", RECORDS.strip().splitlines() + [RECORDS])
def test_shifted_zcorn_is_opm_s_addzcorn(rec):
    from arsnt.deck.importer import records
    src = _deck(f"ADDZCORN\n{rec}\n/\n")
    deck = Parser().parse_string(src, ParseContext())
    z = np.array(deck["ZCORN"].get_raw_array())
    recs = [r for kw in deck if kw.name == "ADDZCORN" for r in records(kw)]
    shift = corner_shifts(recs, NX, NY, NZ)
    assert np.abs(shift).sum() > 0
    built = _deck(zcorn=zcorn_text(z + shift))
    assert "ADDZCORN" not in built
    a, b = _geometry(src), _geometry(built)
    assert np.allclose(a, b, rtol=0, atol=1e-9), np.abs(a - b).max(axis=0)
    assert not np.allclose(a, _geometry(_deck()))        # and the shifts did move the grid


def test_zcorn_text_is_exact_and_short():
    z = np.array([2000.0] * 10 + [2000.1, 2010.0000000001] + [2010.0] * 5)
    t = zcorn_text(z)
    assert t.startswith("ZCORN\n10*2000.0 2000.1 2010.0000000001 5*2010.0") and t.endswith(" /\n")
    vals = [float(v) for tok in t.split()[1:-1] for v in ([tok.split("*")[1]] * int(tok.split("*")[0])
                                                          if "*" in tok else [tok])]
    assert vals == z.tolist()


def test_a_bad_record_is_a_message():
    with pytest.raises(AddZcornError, match="ACTION"):
        corner_shifts([[1.0, 1, 1, 1, 1, 1, 1, None, None, None, None, "SIDE"]], NX, NY, NZ)
    with pytest.raises(AddZcornError, match="KZ2"):
        corner_shifts([[1.0, 1, 1, 1, 1, 2, 1]], NX, NY, NZ)


def test_the_importer_writes_zcorn_with_the_shifts(tmp_path):
    from arsnt.deck.importer import import_deck
    p = tmp_path / "AZ.DATA"
    p.write_text(_deck(f"ADDZCORN\n{RECORDS}/\n"))
    imp = import_deck(p, tmp_path / "imp")
    assert [c["handling"] for c in imp["coverage"]["keywords"] if c["keyword"] == "ADDZCORN"] == ["applied"]
    assert not any(x["keyword"] == "ADDZCORN" for xs in imp["spec"]["passthrough"].values() for x in xs)
    grdecl = open(imp["geo"]["header"]["grid_file"]).read()
    assert "ADDZCORN" not in grdecl
    zc = re.search(r"\nZCORN\n.*?/\n", grdecl, re.S).group(0)
    assert np.allclose(_geometry(_deck(zcorn=zc.lstrip("\n"))), _geometry(p.read_text()), rtol=0, atol=1e-9)
