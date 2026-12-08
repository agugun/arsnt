"""Corey SWOF/SGOF rows never repeat a saturation (#101): with Sgc 0, Sorg 0 or Sorw 0 the curve already has the
point a fixed row would add (Sg 0; Sg 1 - Swc; Sw 1), so the fixed row is left out and the Corey values stay. Before,
the res build crashed on the tables' primary key (version, SATNUM, saturation)."""
import pytest

from arsnt.core import models
from arsnt.core.db import connect
from arsnt.hello.models import corey_sgof, corey_swof
from arsnt.res.pipeline import scal_tables
from arsnt.validators.res import validate

EDGES = [{}, {"sgc": 0.0}, {"sorg": 0.0}, {"sorw": 0.0}, {"sgc": 0.0, "sorg": 0.0, "sorw": 0.0}]


@pytest.mark.parametrize("edge", EDGES)
def test_one_row_per_saturation(edge):
    sw = [r["sw"] for r in corey_swof(**{k: v for k, v in edge.items() if k == "sorw"})]
    sg = [r["sg"] for r in corey_sgof(**{k: v for k, v in edge.items() if k in ("sgc", "sorg")})]
    assert sw == sorted(set(sw)) and sg == sorted(set(sg))
    assert sg[0] == 0.0 and sw[-1] == 1.0


def test_shared_end_points_keep_the_corey_values():
    assert corey_sgof(sorg=0.0, krg_max=0.7)[-1] == {"sg": 0.8, "krg": 0.7, "krog": 0.0, "pcog": 0.0}
    assert corey_swof(sorw=0.0, krw_max=0.3)[-1] == {"sw": 1.0, "krw": 0.3, "krow": 0.0, "pcow": 0.0}
    assert corey_sgof(sgc=0.0)[0] == {"sg": 0.0, "krg": 0.0, "krog": 1.0, "pcog": 0.0}
    assert len(corey_sgof()) == 10 and len(corey_swof()) == 9            # the usual case: as before


def test_a_rock_type_with_sgc_0_is_written_and_validates(cfg):
    """A plug's Corey fit with Sgc 0 (#58): its gas-oil table starts at Sg 0 twice unless written once."""
    con = connect(cfg.database)
    geo = models.create_version(con, "geo", "BOX", dict(unit_system="METRIC", grid_type="cartesian", nx=2, ny=2,
                                                        nz=2, dx=100, dy=100, dz=10, tops=2600))["version_id"]
    models.write_tables(con, "geo", geo, "geo_properties", [
        dict(keyword=k, const_value=v) for k, v in (("PORO", 0.3), ("PERMX", 1000), ("PERMY", 1000), ("PERMZ", 100))])
    plug_5b = {"satnum": 1, "swc": 0.264, "sorw": 0.297, "sorg": 0.1376, "sgc": 0.0, "nw": 2.728, "now": 2.227,
               "ng": 1.811, "nog": 5.68, "krw_max": 0.297, "krg_max": 1.0}
    swof, sgof, _ = scal_tables([plug_5b])
    vid = models.create_version(con, "res", "BOX_RES", dict(unit_system="METRIC", geo_version_id=geo))["version_id"]
    models.write_tables(con, "res", vid, "swof", swof)
    models.write_tables(con, "res", vid, "sgof", sgof)         # crashed here: two rows at Sg 0
    models.write_tables(con, "res", vid, "rock", [dict(p_ref=268.56, cr=4.5e-5)])
    models.write_tables(con, "res", vid, "contacts", [dict(datum_depth=2582, datum_pressure=268.56, owc_depth=2692)])
    errors = [f for f in validate(con, vid) if f["severity"] == "error"]
    assert not errors, errors
