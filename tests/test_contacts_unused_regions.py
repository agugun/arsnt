"""EQUIL records for regions EQLNUM doesn't use (#170): Volve has 12 records for EQLNUM 1..11, as Eclipse and Flow
allow. They are kept with a warning; a region EQLNUM uses without a contact, or contacts with a gap, are errors."""
import pytest

from arsnt.core import models
from arsnt.core.db import connect
from arsnt.hello.models import corey_sgof, corey_swof  # noqa: F401  (the hello tables, as test_corey_tables)
from arsnt.res.pipeline import scal_tables
from arsnt.validators.res import validate


def _res(cfg, eqlnum: int, contacts: list[int]) -> list[dict]:
    con = connect(cfg.database)
    geo = models.create_version(con, "geo", f"BOX{eqlnum}{''.join(map(str, contacts))}", dict(
        unit_system="METRIC", grid_type="cartesian", nx=2, ny=2, nz=2, dx=100, dy=100, dz=10, tops=2600))["version_id"]
    models.write_tables(con, "geo", geo, "geo_properties", [
        dict(keyword=k, const_value=v) for k, v in (("PORO", 0.3), ("PERMX", 1000), ("PERMY", 1000), ("PERMZ", 100))])
    swof, sgof, _ = scal_tables([{"satnum": 1, "swc": 0.2, "sorw": 0.2, "sorg": 0.1, "sgc": 0.05, "nw": 2, "now": 2,
                                  "ng": 2, "nog": 2, "krw_max": 0.4, "krg_max": 1.0}])
    vid = models.create_version(con, "res", f"RES{eqlnum}{''.join(map(str, contacts))}",
                                dict(unit_system="METRIC", geo_version_id=geo))["version_id"]
    models.write_tables(con, "res", vid, "swof", swof)
    models.write_tables(con, "res", vid, "sgof", sgof)
    models.write_tables(con, "res", vid, "rock", [dict(p_ref=260.0, cr=4.5e-5)])
    models.write_tables(con, "res", vid, "res_properties", [dict(keyword="EQLNUM", const_value=eqlnum)])
    models.write_tables(con, "res", vid, "contacts", [
        dict(eqlnum=e, datum_depth=2605, datum_pressure=260.0, owc_depth=2615) for e in contacts])
    return [f for f in validate(con, vid) if f["rule"] == "regions"]


def test_a_record_for_a_region_no_cell_uses_is_kept_with_a_warning(cfg):
    f = _res(cfg, 1, [1, 2])
    assert [x["severity"] for x in f] == ["warning"] and "region(s) 2 that no cell uses" in f[0]["message"], f


@pytest.mark.parametrize("eqlnum, contacts, want", [
    (2, [1], "no contacts for EQLNUM region(s) 2"),
    (1, [1, 3], "contacts must be numbered 1..3 without gaps"),
])
def test_a_missing_region_or_a_gap_is_an_error(cfg, eqlnum, contacts, want):
    errors = [x["message"] for x in _res(cfg, eqlnum, contacts) if x["severity"] == "error"]
    assert any(m.startswith(want) for m in errors), errors
