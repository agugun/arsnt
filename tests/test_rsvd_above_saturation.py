"""RSVD above the PVTO's highest saturated Rs (#168): Flow caps Rs at saturation at the cell's pressure, so the deck
runs (Volve: Rs up to 203.8 against 156.9). The fluid validator warns per EQLNUM region, naming the depths and the
highest Rs, instead of refusing the model."""
from arsnt.core import models
from arsnt.core.db import connect
from arsnt.validators.fluid import validate


def _fluid(cfg, rsvd):
    con = connect(cfg.database)
    vid = models.create_version(con, "fluid", "RS", dict(unit_system="METRIC", phases="OIL,WATER,GAS"))["version_id"]
    models.write_tables(con, "fluid", vid, "pvto", [
        dict(rs=50.0, pressure=100.0, bo=1.2, mu_o=1.0, is_saturated=1),
        dict(rs=100.0, pressure=200.0, bo=1.3, mu_o=0.8, is_saturated=1),
        dict(rs=100.0, pressure=300.0, bo=1.28, mu_o=0.85, is_saturated=0)])
    models.write_tables(con, "fluid", vid, "pvdg", [dict(pressure=p, bg=b, mu_g=0.02) for p, b in
                                                    ((50.0, 0.02), (300.0, 0.004))])
    models.write_tables(con, "fluid", vid, "pvtw", [dict(p_ref=200.0, bw=1.02, cw=4e-5, mu_w=0.4)])
    models.write_tables(con, "fluid", vid, "density", [dict(oil=850.0, water=1020.0, gas=0.9)])
    models.write_tables(con, "fluid", vid, "rsvd", rsvd)
    return [f for f in validate(con, vid) if f["rule"] == "rsvd_range"]


def test_rs_above_saturation_is_a_warning_per_region(cfg):
    f = _fluid(cfg, [dict(eqlnum=1, depth=2000.0, rs=90.0), dict(eqlnum=1, depth=2100.0, rs=120.0),
                     dict(eqlnum=1, depth=2200.0, rs=130.0), dict(eqlnum=2, depth=2000.0, rs=80.0),
                     dict(eqlnum=2, depth=2100.0, rs=95.0)])
    assert [(x["severity"], x["where"]) for x in f] == [("warning", "RSVD eqlnum 1")], f
    assert "(100) at 2 depth(s), 2100 to 2200, up to 130: Flow caps Rs at saturation" in f[0]["message"]
