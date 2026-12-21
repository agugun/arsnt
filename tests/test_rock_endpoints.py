"""Rock dataset simulator endpoints (#477): OPM Flow's unscaled saturation-table endpoints, each value traced to the
opm-common function it reproduces (SatfuncPropertyInitializers.cpp @ c5d350e7)."""
import json

import pytest

from arsnt.core import db, models
from arsnt.validators import rock_endpoints as ep
from arsnt.validators.rock_qc_dataset import read_rock_qc_dataset

# Family I, SATNUM 1. Krw: 1e-6 is exactly TOLCRIT and counts as immobile; Krg: 1.1e-6 is just above it.
SWOF = [  # sw, krw, krow, pcow
    (0.15, 0.0, 1.0, 4.0), (0.20, 0.0, 0.8, 3.0), (0.25, 5e-7, 0.5, 2.0), (0.30, 1e-6, 0.3, 1.0),
    (0.70, 0.3, 2e-6, 0.5), (0.80, 0.5, 0.0, 0.0)]
SGOF = [  # sg, krg, krog, pcog
    (0.0, 0.0, 1.0, 0.0), (0.05, 0.0, 0.6, 0.1), (0.10, 1.1e-6, 0.3, 0.2), (0.50, 0.4, 1e-6, 0.5),
    (0.85, 0.9, 0.0, 0.8)]
SWFN = [(0.2, 0.0, 2.0), (0.3, 1e-6, 1.0), (0.6, 0.3, 0.5), (1.0, 1.0, 0.0)]   # sw, krw, pcow
SGFN = [(0.0, 0.0, 0.0), (0.1, 0.0, 0.1), (0.4, 0.3, 0.2), (0.8, 0.9, 0.6)]    # sg, krg, pcog
SOF3 = [(0.0, 0.0, 0.0), (0.2, 0.0, 0.0), (0.3, 0.2, 1e-6), (0.8, 1.0, 1.0)]   # so, krow, krog


@pytest.fixture
def con(cfg):
    c = db.connect(cfg.database)
    try:
        yield c
    finally:
        c.close()


def version(con, name="E"):
    geo = models.create_version(con, "geo", f"G{name}", dict(
        unit_system="METRIC", grid_type="cartesian", nx=2, ny=2, nz=2, dx=100, dy=100, dz=10, tops=2600))["version_id"]
    return models.create_version(con, "res", name, dict(unit_system="METRIC", geo_version_id=geo))["version_id"]


def insert(con, vid, table, **values):
    row = {"version_id": vid, **values}
    con.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' for _ in row)})", tuple(row.values()))


def swof(con, vid, rows=SWOF, satnum=1):
    for sw, krw, krow, pc in rows:
        insert(con, vid, "swof", satnum=satnum, sw=sw, krw=krw, krow=krow, pcow=pc)


def sgof(con, vid, rows=SGOF, satnum=1):
    for sg, krg, krog, pc in rows:
        insert(con, vid, "sgof", satnum=satnum, sg=sg, krg=krg, krog=krog, pcog=pc)


def family2(con, vid, sof3=True):
    for sw, krw, pc in SWFN:
        insert(con, vid, "swfn", satnum=1, sw=sw, krw=krw, pcow=pc)
    for sg, krg, pc in SGFN:
        insert(con, vid, "sgfn", satnum=1, sg=sg, krg=krg, pcog=pc)
    for so, krow, krog in SOF3 if sof3 else ():
        insert(con, vid, "sof3", satnum=1, so=so, krow=krow, krog=krog)


def endpoints(con, vid):
    ds = read_rock_qc_dataset(con, vid)
    json.dumps(ds, allow_nan=False)
    return {r["satnum"]["value"]: r for r in ds["simulator_endpoints"]}


def value(record, name):
    e = record["values"][name]
    assert e["state"] == "evaluated", e
    return e["value"]["number"]


def state(record, name):
    e = record["values"][name]
    return e["state"], e["reason"]


def test_family_one_endpoints_follow_opm(con):
    vid = version(con)
    swof(con, vid)
    sgof(con, vid)
    (rec,) = endpoints(con, vid).values()
    assert rec["family"] == "SWOF" and rec["basis"] == "unscaled_table_endpoints"
    assert rec["simulator_constants"] == [{"name": "TOLCRIT", "value": 1e-6, "source": "OPM Flow keyword default"}]
    assert rec["definitions_source"].startswith("opm-common@c5d350e7")
    assert value(rec, "SWL") == 0.15 and value(rec, "SWU") == 0.80          # findMin/MaxWaterSaturation
    assert value(rec, "SWCR") == 0.30            # last Sw with Krw <= TOLCRIT: 1e-6 itself is immobile
    assert value(rec, "SGL") == 0.0 and value(rec, "SGU") == 0.85
    assert value(rec, "SGCR") == 0.05            # 1.1e-6 is above TOLCRIT
    assert value(rec, "SOWCR") == 1.0 - 0.80     # first Sw with Krow <= TOLCRIT (2e-6 is not)
    assert value(rec, "SOGCR") == 1.0 - (0.50 + 0.15)   # first Sg with Krog <= TOLCRIT, plus SWL
    sowcr = rec["values"]["SOWCR"]
    assert sowcr["unit"] == "fraction" and sowcr["value"]["kind"] == "real"
    assert sowcr["opm_function"] == "findCriticalOilWater" and sowcr["reason"] == "derived_from_table"
    assert [k["value"] for k in sowcr["source_rows"][0]["key"]] == [str(vid), "1", "0.8"]
    sogcr = rec["values"]["SOGCR"]
    assert [r["table"] for r in sogcr["source_rows"]] == ["sgof", "swof"]   # the Krog row and SWL's row
    assert rec["values"]["SWL"]["reason"] == "read_from_table"


def test_sogcr_sums_saturations_before_subtracting_from_one(con):
    vid = version(con)
    swof(con, vid, [(0.078, 0.0, 1.0, 0.0), (1.0, 1.0, 0.0, 0.0)])
    sgof(con, vid, [(0.0, 0.0, 1.0, 0.0), (0.922, 1.0, 0.0, 0.0)])
    (rec,) = endpoints(con, vid).values()
    assert (1.0 - 0.922) - 0.078 != 0.0
    assert value(rec, "SOGCR") == 0.0            # OPM's note: Sg + Swco == 1 yields exactly zero


def test_family_two_endpoints_follow_opm(con):
    vid = version(con)
    family2(con, vid)
    (rec,) = endpoints(con, vid).values()
    assert rec["family"] == "SWFN"
    assert (value(rec, "SWL"), value(rec, "SWCR"), value(rec, "SWU")) == (0.2, 0.3, 1.0)
    assert (value(rec, "SGL"), value(rec, "SGCR"), value(rec, "SGU")) == (0.0, 0.1, 0.8)
    assert value(rec, "SOWCR") == 0.2            # SOF3: last So with Krow <= TOLCRIT
    assert value(rec, "SOGCR") == 0.3            # SOF3: last So with Krog <= TOLCRIT (1e-6 included)
    assert rec["values"]["SOGCR"]["source_rows"][0]["table"] == "sof3"


def test_family_two_without_sof3_has_no_oil_endpoints(con):
    vid = version(con)
    family2(con, vid, sof3=False)
    (rec,) = endpoints(con, vid).values()
    for name in ("SOWCR", "SOGCR"):
        assert state(rec, name) == ("not_applicable", "no_oil_table_for_satnum")
    assert value(rec, "SWCR") == 0.3


def test_an_uneven_curve_gets_opm_s_binary_search_result(con):
    vid = version(con)
    swof(con, vid, [(0.1, 0.0, 1.0, 0.0), (0.2, 0.2, 0.5, 0.0), (0.3, 0.0, 0.2, 0.0), (0.4, 0.5, 0.0, 0.0)])
    (rec,) = endpoints(con, vid).values()
    assert value(rec, "SWCR") == 0.3             # lower_bound lands past the 0.2 bump; a linear scan would say 0.1
    assert ep.critical_increasing([0, 0.2, 0, 0.5]) == 2


@pytest.mark.parametrize("krw,krow,name", [
    ((0.1, 0.5), (1.0, 0.0), "SWCR"),            # mobile at the first row: OPM would read before it
    ((0.0, 0.0), (1.0, 0.0), "SWCR"),            # never mobile: OPM asserts
    ((0.0, 0.5), (1.0, 0.01), "SOWCR"),          # Krow never immobile: OPM asserts
])
def test_no_immobile_state_is_not_evaluated(con, krw, krow, name):
    vid = version(con)
    swof(con, vid, [(0.2, krw[0], krow[0], 0.0), (0.8, krw[1], krow[1], 0.0)])
    (rec,) = endpoints(con, vid).values()
    assert state(rec, name) == ("not_evaluated", "no_immobile_state")
    assert rec["values"][name]["value"] is None and rec["values"][name]["source_rows"] == []
    assert value(rec, "SWL") == 0.2


def test_a_satnum_without_gas_or_water_table_is_not_applicable(con):
    vid = version(con)
    swof(con, vid)
    sgof(con, vid)
    swof(con, vid, satnum=2)                     # no SGOF
    sgof(con, vid, satnum=3)                     # no SWOF
    recs = endpoints(con, vid)
    assert sorted(recs) == ["1", "2", "3"]
    for name in ("SGL", "SGCR", "SGU", "SOGCR"):
        assert state(recs["2"], name) == ("not_applicable", "no_gas_table_for_satnum")
    for name in ("SWL", "SWCR", "SWU", "SOWCR", "SOGCR"):
        assert state(recs["3"], name) == ("not_applicable", "no_water_table_for_satnum")
    assert value(recs["3"], "SGCR") == 0.05 and value(recs["2"], "SWCR") == 0.30


def test_invalid_cells_are_not_evaluated_and_nothing_else_is_lost(con):
    vid = version(con)
    swof(con, vid)
    sgof(con, vid)
    # the schema's CHECKs keep these columns valid; bypass them to exercise the defensive path
    con.execute("PRAGMA ignore_check_constraints = ON")
    con.execute("UPDATE swof SET krw = 'x' WHERE version_id = ? AND sw = 0.7", (vid,))
    (rec,) = endpoints(con, vid).values()
    assert state(rec, "SWCR") == ("not_evaluated", "invalid_input")
    assert rec["values"]["SWCR"]["invalid_cells"][0]["observed"] == {"kind": "text", "value": "x"}
    assert value(rec, "SWL") == 0.15 and value(rec, "SOWCR") == 1.0 - 0.80
    con.execute("UPDATE swof SET sw = 'y' WHERE version_id = ? AND sw = 0.15", (vid,))
    (rec,) = endpoints(con, vid).values()
    assert state(rec, "SWL") == ("not_evaluated", "invalid_input")
    assert state(rec, "SOGCR") == ("not_evaluated", "swl_invalid_input")
    assert value(rec, "SGCR") == 0.05


@pytest.mark.parametrize("fill", ["none", "mixed"])
def test_no_or_mixed_family_gives_an_empty_list(con, fill):
    vid = version(con)
    if fill == "mixed":                          # OPM refuses mixed families; the presence rules report it
        swof(con, vid)
        family2(con, vid)
    ds = read_rock_qc_dataset(con, vid)
    assert ds["simulator_endpoints"] == []
    assert "deck_tolcrit_and_endpoint_scaling_not_read" in ds["scope_gaps"]


def test_endpoints_add_no_outcome_or_rule(con):
    vid = version(con)
    swof(con, vid)
    sgof(con, vid)
    ds = read_rock_qc_dataset(con, vid)
    assert not any("endpoint" in r["rule_id"] for r in ds["rule_catalog"])
    assert ds["counts"]["outcome_instances"] == len(ds["outcomes"])
    assert all(set(e) >= {"state", "reason", "value", "unit", "source_rows", "definition", "opm_function"}
               for r in ds["simulator_endpoints"] for e in r["values"].values())
    assert list(ds["simulator_endpoints"][0]["values"]) == list(ep.ENDPOINTS)
