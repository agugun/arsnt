"""Source-level renderer tests, deliberately not Flow or import round trips."""
from copy import deepcopy

import pytest

from arsnt.core import models
from arsnt.deck import render
from arsnt.validators.fluid_qc_dataset import TABLES
from tests.test_fluid_qc_dataset import connection, insert  # noqa: F401


def stored_fluid(con, unit, origin, phases):
    vid = models.create_version(con, "fluid", f"fluid-{origin}",
                                {"unit_system": unit, "phases": phases,
                                 "has_disgas": 1, "has_vapoil": 0, "model_type": "black_oil"},
                                origin=origin)["version_id"]
    for reg in (1, 2):
        for rs, pressure in ((10, 100), (20, 200)):
            insert(con, vid, "pvto", pvtnum=reg, rs=rs, pressure=pressure,
                   bo=1.2, mu_o=1.3, is_saturated=1)
            insert(con, vid, "pvto", pvtnum=reg, rs=rs, pressure=pressure + 50,
                   bo=1.1, mu_o=1.4, is_saturated=0)
        for pressure, bg in ((100, .02), (200, .01)):
            insert(con, vid, "pvdg", pvtnum=reg, pressure=pressure, bg=bg, mu_g=.02)
        if "WATER" in phases:
            insert(con, vid, "pvtw", pvtnum=reg, p_ref=100, bw=1, mu_w=.4, cw=.00004, viscosibility=0)
        insert(con, vid, "density", pvtnum=reg, oil=850, water=1020, gas=.9)
    return models.get_model(con, "fluid", vid)


def render_case(fluid, unit):
    geo = {"header": {"model_name": "synthetic", "version": 1, "unit_system": unit,
                      "nx": 1, "ny": 1, "nz": 1, "grid_type": "cartesian",
                      "dx": 10, "dy": 10, "dz": 10, "tops": 2000},
           "tables": {"geo_properties": [], "rock": [{"region": 1, "p_ref": 100, "cr": .00004},
                                                      {"region": 2, "p_ref": 100, "cr": .00004}],
                      "contacts": [], "faults": [], "fault_multipliers": []}}
    well = {"header": {"model_name": "none", "version": 1},
            "tables": {"wells": [], "well_groups": [], "well_trajectory": [], "well_completions": []}}
    spec = {"name": "render-only", "end_date": "2026-02-01", "schedule_mode": "verbatim"}
    return render.render(spec, fluid, geo, well, {})


def keyword_lines(deck, keyword, following):
    return deck.split("\n" + keyword + "\n", 1)[1].split("\n" + following + "\n", 1)[0].splitlines()


@pytest.mark.parametrize("origin", ["built", "imported"])
@pytest.mark.parametrize("unit", ["METRIC", "FIELD"])
@pytest.mark.parametrize("phases", ["OIL,GAS", "OIL,WATER,GAS"])
def test_black_oil_rendered_declaration_and_pvt_tables(connection, origin, unit, phases):
    fluid = stored_fluid(connection, unit, origin, phases)
    before = deepcopy(fluid)
    deck = render_case(fluid, unit)
    assert deck == render_case(fluid, unit)
    assert fluid == before
    runspec = deck.split("\nGRID\n")[0].splitlines()
    assert {"OIL", "GAS", "DISGAS", unit} <= set(runspec)
    assert ("WATER" in runspec) == ("WATER" in phases)
    assert "VAPOIL" not in runspec
    assert "PVDO" not in deck.splitlines() and "PVTG" not in deck.splitlines()
    assert ("PVTW" in deck.splitlines()) == ("WATER" in phases)
    dims = deck.split("\nTABDIMS\n")[1].splitlines()[0].split()
    assert dims[1] == "2"
    pvto = keyword_lines(deck, "PVTO", "PVDG")
    assert sum(line.strip() == "10 100 1.2 1.3" for line in pvto) == 2
    assert sum(line.strip() == "150 1.1 1.4" for line in pvto) == 2
    assert sum(line.strip() == "20 200 1.2 1.3" for line in pvto) == 2
    assert sum(line.strip() == "/" for line in pvto) == 6
    pvdg = keyword_lines(deck, "PVDG", "PVTW" if "WATER" in phases else "DENSITY")
    assert sum(line.strip() == "100 0.02 0.02" for line in pvdg) == 2
    assert sum(line.strip() == "/" for line in pvdg) == 2
    assert set(fluid["tables"]) == set(TABLES)


@pytest.mark.parametrize("source,target", [("METRIC", "FIELD"), ("FIELD", "METRIC")])
def test_cross_unit_rendered_pvt(connection, source, target):
    fluid = stored_fluid(connection, source, "built", "OIL,WATER,GAS")
    before = deepcopy(fluid)
    deck = render_case(fluid, target)
    pvto = keyword_lines(deck, "PVTO", "PVDG")
    rs, p, bo, mu = map(float, pvto[0].split())
    # Independently calculated unit conversions: standard cubic metres,
    # stock-tank barrels, thousand standard cubic feet, bar and psia.
    rs_factor = .158987294928 / (1000 * .3048**3)
    pressure_factor = 100000 / 6894.757293168361
    sign = 1 if source == "METRIC" else -1
    assert rs == pytest.approx(10 * rs_factor**sign, rel=1e-9)
    assert p == pytest.approx(100 * pressure_factor**sign, rel=1e-9)
    assert (bo, mu) == (1.2, 1.3)
    p_g, bg, mu_g = map(float, keyword_lines(deck, "PVDG", "PVTW")[0].split())
    assert p_g == pytest.approx(100 * pressure_factor**sign, rel=1e-9)
    assert bg == pytest.approx(.02 / rs_factor**sign, rel=1e-9)
    assert mu_g == .02
    p_w, bw, cw, mu_w, viscosity = map(float, keyword_lines(deck, "PVTW", "DENSITY")[0].strip(" /").split())
    assert p_w == pytest.approx(100 * pressure_factor**sign, rel=1e-9)
    assert cw == pytest.approx(.00004 / pressure_factor**sign, rel=1e-9)
    assert (bw, mu_w, viscosity) == (1, .4, 0)
    density = list(map(float, keyword_lines(deck, "DENSITY", "ROCK")[0].strip(" /").split()))
    factor = (.3048**3 / .45359237)**sign
    assert density == pytest.approx([850 * factor, 1020 * factor, .9 * factor], rel=1e-9)
    assert f"\n{target}\n" in deck
    assert fluid == before


def test_renderer_does_not_suppress_alternate_family(connection):
    fluid = stored_fluid(connection, "METRIC", "imported", "OIL,GAS")
    vid = fluid["header"]["id"]
    insert(connection, vid, "pvdo", pvtnum=1, pressure=100, bo=1.1, mu_o=1)
    insert(connection, vid, "pvtg", pvtnum=1, pressure=100, rv=.01, bg=.02, mu_g=.02, is_saturated=1)
    fluid = models.get_model(connection, "fluid", vid)
    deck = render_case(fluid, "METRIC")
    assert {"PVTO", "PVDO", "PVDG", "PVTG"} <= set(deck.splitlines())
    assert "VAPOIL" not in deck.splitlines()
    # Observation of current output only. Co-presence is NOT solver support.
