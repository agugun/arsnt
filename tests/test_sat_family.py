"""The second family of saturation functions (#169): SWFN, SGFN and SOF3 in place of SWOF and SGOF (Volve). The res
model holds the family the deck used, the validator checks its own rules, the built deck writes it back, and the QC
plots read it in SWOF/SGOF shape."""
import re
from pathlib import Path

import pytest

from arsnt.core import models
from arsnt.core.db import connect
from arsnt.core.satfun import family, swof_sgof
from arsnt.validators.res import validate

SWFN = """SWFN
 0.2 0 0
 0.4 0.05 0
 0.6 0.2 0
 0.8 0.4 0
 1.0 1.0 0
/
"""
SGFN = """SGFN
 0 0 0
 0.1 0.02 0
 0.4 0.3 0
 0.7 0.8 0
/
"""
SOF3 = """SOF3
 0 0 0
 0.2 0 0
 0.4 0.15 0.1
 0.6 0.45 0.4
 0.8 1.0 1.0
/
"""


def _family_2_deck(cfg, tmp_path) -> Path:
    from tests.test_importer import hello_deck
    t = Path(hello_deck(cfg)).read_text()
    t, n = re.subn(r"\nSWOF\n.*?/\n\s*\nSGOF\n.*?/\n", "\n" + SWFN + "\n" + SGFN + "\n" + SOF3, t, count=1, flags=re.S)
    assert n == 1
    p = tmp_path / "FAM2.DATA"
    p.write_text(t)
    return p


def _rows(text: str, cols: tuple[str, ...]) -> list[dict]:
    return [dict(satnum=1, **dict(zip(cols, map(float, line.split())))) for line in text.splitlines()[1:-1]]


def test_the_family_in_swof_shape_for_plots():
    t = {"swfn": _rows(SWFN, ("sw", "krw", "pcow")), "sgfn": _rows(SGFN, ("sg", "krg", "pcog")),
         "sof3": _rows(SOF3, ("so", "krow", "krog"))}
    assert family(t) == "SWFN" and family({"swof": [{}]}) == "SWOF"
    swof, sgof = swof_sgof(t)
    assert [r["sw"] for r in swof] == [0.2, 0.4, 0.6, 0.8, 1.0]
    assert [r["krow"] for r in swof] == pytest.approx([1.0, 0.45, 0.15, 0.0, 0.0])     # SOF3 at So = 1 - Sw
    assert [r["krog"] for r in sgof] == pytest.approx([1.0, 0.7, 0.1, 0.0])            # at So = 1 - Sg - 0.2


def _res(cfg, name: str, tables: dict) -> list[dict]:
    con = connect(cfg.database)
    geo = models.create_version(con, "geo", f"G{name}", dict(
        unit_system="METRIC", grid_type="cartesian", nx=2, ny=2, nz=2, dx=100, dy=100, dz=10, tops=2600))["version_id"]
    vid = models.create_version(con, "res", name, dict(unit_system="METRIC", geo_version_id=geo))["version_id"]
    for k, rows in tables.items():
        models.write_tables(con, "res", vid, k, rows)
    models.write_tables(con, "res", vid, "rock", [dict(p_ref=260.0, cr=4.5e-5)])
    models.write_tables(con, "res", vid, "contacts", [dict(eqlnum=1, datum_depth=2605, datum_pressure=260.0)])
    return [f for f in validate(con, vid) if f["severity"] == "error"]


def test_the_validator_checks_each_family_and_refuses_both(cfg):
    fam2 = {"swfn": _rows(SWFN, ("sw", "krw", "pcow")), "sgfn": _rows(SGFN, ("sg", "krg", "pcog")),
            "sof3": _rows(SOF3, ("so", "krow", "krog"))}
    assert _res(cfg, "F2", fam2) == []
    bad = dict(fam2, sof3=[dict(r, krog=0.5) if r["so"] == 0.2 else r for r in fam2["sof3"]])
    assert [e["rule"] for e in _res(cfg, "F2BAD", bad)] == ["sof3_krog"]
    no_sof3 = {k: v for k, v in fam2.items() if k != "sof3"}
    assert any("SOF3 is empty" in e["message"] for e in _res(cfg, "F2NO", no_sof3))
    both = dict(fam2, swof=[dict(satnum=1, sw=0.2, krw=0, krow=1, pcow=0), dict(satnum=1, sw=1, krw=1, krow=0, pcow=0)])
    assert [e["rule"] for e in _res(cfg, "BOTH", both)] == ["sat_family"]
    assert any(e["message"].startswith("no saturation functions") for e in _res(cfg, "NONE", {}))


def test_a_deck_with_swfn_sgfn_sof3_round_trips(cfg, tmp_path):
    pytest.importorskip("opm.simulators")
    from tests.test_importer import roundtrip
    from arsnt.deck.importer import import_deck
    deck = _family_2_deck(cfg, tmp_path)
    imp = import_deck(deck, tmp_path / "imp")
    t = imp["res"]["tables"]
    assert not t["swof"] and not t["sgof"]
    assert t["swfn"] == _rows(SWFN, ("sw", "krw", "pcow")) and t["sof3"] == _rows(SOF3, ("so", "krow", "krog"))
    assert not [c for c in imp["coverage"]["keywords"] if c["keyword"] in ("SWFN", "SGFN", "SOF3")
                and c["handling"] == "passthrough"]
    r, v = roundtrip(cfg, str(deck), "FAM2")
    assert not r["validator"]["res"]["errors"], r["validator"]["res"]
    con = connect(cfg.database)
    built = Path(con.execute("SELECT f.path FROM decks d JOIN files f ON f.id = d.deck_file_id "
                             "ORDER BY d.id DESC LIMIT 1").fetchone()["path"]).read_text()
    for kw in ("SWFN", "SGFN", "SOF3"):
        assert f"\n{kw}\n" in built
    assert "\nSWOF\n" not in built and "\nSGOF\n" not in built
