"""RSVD/PBVD mapping: exact legacy predicates, explicit revision evidence."""
import json
import math
import sqlite3
import sys
from dataclasses import asdict

import pytest

from arsnt.core import db, models
from arsnt.deck.units import convert_fluid
from arsnt.validators import fluid
from arsnt.validators.fluid_depth import (
    EXCLUSIVE, PBVD_RANGE, RSVD_RANGE, evaluate_depth_profiles, profile_limit,
    read_depth_profiles,
)
from arsnt.validators.fluid_numeric import StoredValue


def pvt(rs=100, pressure=200, sat=1, region=1, vid=7):
    return dict(version_id=vid, pvtnum=region, rs=rs, pressure=pressure,
                is_saturated=sat, bo=1.2, mu_o=1.0)


def point(table, depth, value, region=9, vid=7):
    return dict(version_id=vid, eqlnum=region, depth=depth,
                **{("rs" if table == "rsvd" else "pb"): value})


def source():
    return {
        "pvto": [pvt(), pvt(100, 220, 1, 2), pvt(999, 400, 0)],
        "rsvd": [point("rsvd", -25, 0), point("rsvd", 25, 110)],
        "pbvd": [point("pbvd", 30, 410, 10)],
    }


def evaluate(t, system="METRIC"):
    return evaluate_depth_profiles(7, system, t)


def one(results, rule, region=None):
    return next(o for o in results if o.rule == rule and o.eqlnum == region)


def test_global_limits_ties_boundary_and_source_anchors():
    t = source()
    rs_limit, pb_limit = profile_limit(100), profile_limit(400)
    t["rsvd"] = [point("rsvd", 1, math.nextafter(rs_limit, math.inf)),
                 point("rsvd", -1, math.nextafter(rs_limit, -math.inf)),
                 point("rsvd", 0, rs_limit)]
    t["pbvd"] = [point("pbvd", 2, math.nextafter(pb_limit, math.inf), 10),
                 point("pbvd", 1, pb_limit, 10)]
    r = evaluate(t)
    a, b = one(r, RSVD_RANGE, 9), one(r, PBVD_RANGE, 10)
    assert a.result == b.result == "fail"
    assert a.rule.legacy_severity == "warning" and b.rule.legacy_severity == "error"
    assert (a.reference_max, a.reference_population_count, a.comparison_limit) == (100, 2, rs_limit)
    assert (b.reference_max, b.reference_population_count, b.comparison_limit) == (400, 3, pb_limit)
    assert len(a.reference_rows) == 2
    assert a.reference_rows[1].key == (
        ("version_id", StoredValue("integer", "7")), ("pvtnum", StoredValue("integer", "2")),
        ("rs", StoredValue("integer", "100")), ("pressure", StoredValue("integer", "220")),
    )
    assert b.reference_rows[0].key[-1] == ("pressure", StoredValue("integer", "400"))
    assert [p.depth for p in a.points] == [-1, 0, 1]
    assert [p.exceeds_limit for p in a.points] == [False, False, True]
    assert a.violating_points[0].row.key[-1] == ("depth", StoredValue("integer", "1"))
    assert b.violating_points[0].depth == 2
    assert a.relevant_refs == (a.violating_points[0].row,)
    assert (a.depth_unit, a.value_unit, b.value_unit) == ("m", "sm3/sm3", "bar")
    assert one(r, EXCLUSIVE).result == "pass"
    for rows in t.values():
        rows.reverse()
    assert json.dumps([asdict(o) for o in r], allow_nan=False) == json.dumps(
        [asdict(o) for o in evaluate(t)], allow_nan=False)


def test_exclusivity_is_per_eqlnum_not_depth():
    t = source()
    t["pbvd"].append(point("pbvd", 1000, 350))
    a = one(evaluate(t), EXCLUSIVE)
    assert a.result == "fail" and a.overlap_eqlnums == (9,)
    assert a.rsvd_eqlnums == (9,) and a.pbvd_eqlnums == (9, 10)
    assert len(a.relevant_refs) == 3 and len(a.row_refs) == 4
    assert a.rule.legacy_severity == "error"
    t["pbvd"] = []
    assert one(evaluate(t), EXCLUSIVE).result == "pass"
    assert one(evaluate(t), PBVD_RANGE).reason == "profile_empty"
    t["rsvd"] = []
    assert one(evaluate(t), EXCLUSIVE).result == "not_evaluated"


def test_zero_saturated_rs_and_multiple_eqlnums():
    t = source()
    t["pvto"] = [pvt(rs=0)]
    t["rsvd"] = [point("rsvd", 1, 0, 1), point("rsvd", 1, 0.01, 2)]
    a = evaluate(t)
    assert one(a, RSVD_RANGE, 1).result == "pass"
    assert one(a, RSVD_RANGE, 2).result == "fail"
    assert one(a, RSVD_RANGE, 2).comparison_limit == 0


def test_absent_pvto_or_saturated_rows_has_no_false_pass():
    t = source()
    t["pvto"] = []
    a = evaluate(t)
    for rule, region in ((RSVD_RANGE, 9), (PBVD_RANGE, 10)):
        o = one(a, rule, region)
        assert o.result == "not_evaluated" and o.reason == "pvto_empty"
        assert o.reference_max is None and o.row_refs
    t["pvto"] = [pvt(sat=0, pressure=500)]
    a = evaluate(t)
    assert one(a, RSVD_RANGE, 9).reason == "no_saturated_pvto_rows"
    assert one(a, PBVD_RANGE, 10).result == "pass"


@pytest.mark.parametrize("flag", [2, -1, 0.5, "1", None])
def test_invalid_saturation_flag_only_disables_saturated_rs_reference(flag):
    t = source()
    t["pvto"][0]["is_saturated"] = flag
    r = evaluate(t)
    a = one(r, RSVD_RANGE, 9)
    assert a.reason == "invalid_reference_grouping_or_flag"
    assert a.invalid_inputs[0].column == "is_saturated"
    assert a.invalid_inputs[0].reason == "invalid_flag"
    assert one(r, PBVD_RANGE, 10).result == "fail"


@pytest.mark.parametrize("value,reason", [(None, "missing"), ("bad", "nonnumeric"),
                                        (float("inf"), "nonfinite"), (float("nan"), "nonfinite"),
                                        (-1, "bound_violation")])
def test_invalid_rs_profile_is_not_evaluated(value, reason):
    t = source()
    t["rsvd"][0]["rs"] = value
    a = one(evaluate(t), RSVD_RANGE, 9)
    assert a.result == "not_evaluated" and a.reason == "invalid_profile_numeric_evidence"
    assert a.invalid_inputs[0].reason == reason
    assert a.invalid_inputs[0].row.key[-1] == ("depth", StoredValue("integer", "-25"))
    json.dumps(asdict(a), allow_nan=False)


def test_invalid_pb_and_depth_are_exactly_reported():
    t = source()
    t["pbvd"][0].update(depth=float("inf"), pb=0)
    a = one(evaluate(t), PBVD_RANGE, 10)
    assert a.result == "not_evaluated"
    assert {(i.column, i.reason) for i in a.invalid_inputs} == {
        ("depth", "nonfinite"), ("pb", "bound_violation")}
    assert a.invalid_inputs[0].row.key[-1] == ("depth", StoredValue("real", "inf"))
    json.dumps(asdict(a), allow_nan=False)


def test_reference_numeric_dependencies_are_independent():
    t = source()
    t["pvto"][0]["rs"] = -1
    t["pvto"][2]["pressure"] = float("inf")
    r = evaluate(t)
    a, b = one(r, RSVD_RANGE, 9), one(r, PBVD_RANGE, 10)
    for o in (a, b):
        assert o.result == "not_evaluated" and o.reason == "invalid_reference_numeric_evidence"
        assert o.reference_max is None
    assert a.invalid_inputs[0].column == "rs" and b.invalid_inputs[0].column == "pressure"
    t = source()
    t["pvto"][2]["rs"] = "invalid unsaturated Rs"
    assert one(evaluate(t), RSVD_RANGE, 9).result == "fail"
    t["pvto"][0]["pressure"] = "invalid pressure"
    assert one(evaluate(t), RSVD_RANGE, 9).result == "fail"
    assert one(evaluate(t), PBVD_RANGE, 10).result == "not_evaluated"


def test_invalid_region_and_duplicate_or_incomplete_sources():
    t = source()
    t["rsvd"][0]["eqlnum"] = 1.5
    a = evaluate(t)
    assert one(a, EXCLUSIVE).reason == "invalid_eqlnum_evidence"
    assert one(a, RSVD_RANGE).invalid_inputs[0].reason == "invalid_region"
    t = source()
    t["pvto"][0]["pvtnum"] = 0
    assert one(evaluate(t), RSVD_RANGE, 9).reason == "invalid_reference_grouping_or_flag"
    assert one(evaluate(t), PBVD_RANGE, 10).result == "not_evaluated"
    t = source()
    t["rsvd"].append(dict(t["rsvd"][0], depth=-25.0))
    with pytest.raises(ValueError, match="duplicate"):
        evaluate(t)
    t = source()
    t["pvto"][0]["version_id"] = 8
    with pytest.raises(ValueError, match="another version"):
        evaluate(t)
    t = source()
    del t["pvto"][0]["is_saturated"]
    with pytest.raises(KeyError):
        evaluate(t)
    with pytest.raises(ValueError, match="explicit table populations"):
        evaluate({"pvto": []})
    with pytest.raises(ValueError, match="known stored units"):
        evaluate(source(), "SI")


def test_overflowed_comparison_limit_is_not_evaluated():
    t = source()
    t["pvto"] = [pvt(rs=sys.float_info.max, pressure=sys.float_info.max)]
    a = evaluate(t)
    for rule, region in ((RSVD_RANGE, 9), (PBVD_RANGE, 10)):
        o = one(a, rule, region)
        assert o.reason == "nonfinite_comparison_limit" and o.comparison_limit is None
        json.dumps(asdict(o), allow_nan=False)


def test_field_units_use_existing_converter():
    t = source()
    # Full converter accepts fluid dictionaries with named table lists.
    field = convert_fluid({"header": {"unit_system": "METRIC"}, "tables": t}, "FIELD")
    a, b = one(evaluate(t), RSVD_RANGE, 9), one(evaluate(t), PBVD_RANGE, 10)
    r = evaluate(field["tables"], "FIELD")
    c, d = one(r, RSVD_RANGE, 9), one(r, PBVD_RANGE, 10)
    assert (c.depth_unit, c.value_unit, d.value_unit) == ("ft", "Mscf/stb", "psia")
    assert (a.result, b.result) == (c.result, d.result)
    assert c.reference_max == pytest.approx(a.reference_max / 178.10760668)
    assert d.reference_max == pytest.approx(b.reference_max * 14.503773773)


@pytest.fixture
def connection(cfg):
    con = db.connect(cfg.database)
    try:
        yield con
    finally:
        con.close()


def make_version(con, name="depth"):
    return models.create_version(con, "fluid", name,
                                 dict(unit_system="METRIC", phases="OIL,WATER,GAS"))["version_id"]


def write(con, vid, table, rows):
    models.write_tables(con, "fluid", vid, table, rows)


def test_legacy_and_structured_findings_agree_on_real_sqlite(connection):
    con = connection
    vid = make_version(con)
    write(con, vid, "pvto", [
        dict(rs=50, pressure=100, bo=1.2, mu_o=1, is_saturated=1),
        dict(rs=100, pressure=200, bo=1.3, mu_o=0.8, is_saturated=1),
        dict(rs=100, pressure=300, bo=1.28, mu_o=0.85, is_saturated=0),
    ])
    write(con, vid, "pvdg", [dict(pressure=p, bg=b, mu_g=0.02) for p, b in ((50, 0.02), (300, 0.004))])
    write(con, vid, "pvtw", [dict(p_ref=200, bw=1.02, cw=4e-5, mu_w=0.4)])
    write(con, vid, "density", [dict(oil=850, water=1020, gas=0.9)])
    write(con, vid, "rsvd", [dict(eqlnum=1, depth=2100, rs=120), dict(eqlnum=1, depth=2200, rs=130),
                            dict(eqlnum=2, depth=2100, rs=profile_limit(100))])
    write(con, vid, "pbvd", [dict(eqlnum=1, depth=2250, pb=350), dict(eqlnum=3, depth=2000, pb=profile_limit(300))])
    before = con.total_changes
    r = read_depth_profiles(con, vid)
    assert before == con.total_changes and not con.in_transaction
    f = [f for f in fluid.validate(con, vid) if f["rule"] in {"rsvd_pbvd", "rsvd_range", "pbvd_range"}]
    assert [(x["rule"], x["severity"]) for x in f] == [
        ("rsvd_pbvd", "error"), ("rsvd_range", "warning"), ("pbvd_range", "error")]
    assert f[0]["message"] == "EQLNUM [1] has both RSVD and PBVD; use one"
    assert f[1]["where"] == "RSVD eqlnum 1"
    assert "(100) at 2 depth(s), 2100 to 2200, up to 130: Flow caps Rs at saturation" in f[1]["message"]
    assert f[2]["message"] == "Pb 350 at depth 2250 exceeds PVTO pressure range 300"
    assert f[2]["where"] == "PBVD eqlnum 1"
    assert one(r, EXCLUSIVE).overlap_eqlnums == (1,)
    assert [p.depth for p in one(r, RSVD_RANGE, 1).violating_points] == [2100, 2200]
    assert one(r, RSVD_RANGE, 2).result == "pass"
    assert one(r, PBVD_RANGE, 1).violating_points[0].depth == 2250
    assert one(r, PBVD_RANGE, 3).result == "pass"


def test_read_transaction_ownership_isolation_and_missing_table(connection):
    con = connection
    a, b = make_version(con, "a"), make_version(con, "b")
    con.execute("BEGIN")
    con.execute("INSERT INTO rsvd(version_id,eqlnum,depth,rs) VALUES(?,1,2000,100)", (a,))
    assert one(read_depth_profiles(con, a), RSVD_RANGE, 1).reason == "pvto_empty"
    assert one(read_depth_profiles(con, b), RSVD_RANGE).reason == "profile_empty"
    with pytest.raises(LookupError):
        read_depth_profiles(con, 999)
    assert con.in_transaction
    con.execute("ROLLBACK")
    assert one(read_depth_profiles(con, a), RSVD_RANGE).reason == "profile_empty"
    with pytest.raises(LookupError):
        read_depth_profiles(con, 999)
    assert not con.in_transaction
    con.execute("DROP TABLE pbvd")
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        read_depth_profiles(con, a)
    assert not con.in_transaction


def test_snapshot_does_not_mix_concurrent_pvto_and_profile_updates(connection, cfg):
    con = connection
    con.execute("PRAGMA journal_mode=WAL")
    vid = make_version(con)
    write(con, vid, "rsvd", [dict(eqlnum=1, depth=1000, rs=120)])
    writer = db.connect(cfg.database)
    wrote = []
    def update_after_header(sql):
        if sql.startswith("SELECT * FROM pvto") and not wrote:
            write(writer, vid, "pvto", [dict(rs=100, pressure=200, bo=1.2, mu_o=1, is_saturated=1)])
            wrote.append(True)
    con.set_trace_callback(update_after_header)
    try:
        a = one(read_depth_profiles(con, vid), RSVD_RANGE, 1)
        assert wrote and a.reason == "pvto_empty"
    finally:
        con.set_trace_callback(None)
        writer.close()
    assert one(read_depth_profiles(con, vid), RSVD_RANGE, 1).result == "fail"
