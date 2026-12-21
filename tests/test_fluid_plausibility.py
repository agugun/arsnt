"""Legacy plausibility range parity, exact per-region evidence and snapshots."""
import json
import math
import sqlite3
from dataclasses import asdict

import pytest

from arsnt.core import db, models
from arsnt.deck import units
from arsnt.validators import fluid
from arsnt.validators.fluid_numeric import StoredValue
from arsnt.validators.fluid_plausibility import (
    RULES, evaluate_plausibility, outside_range, read_plausibility,
)

EXPECTED = {
    "METRIC": {
        ("pvtw", "bw"): (0.9, 1.2, "rm3/sm3"),
        ("pvtw", "mu_w"): (0.1, 2.0, "cP"),
        ("density", "oil"): (600, 1100, "kg/m3"),
        ("density", "water"): (950, 1250, "kg/m3"),
        ("density", "gas"): (0.5, 5.0, "kg/m3"),
    },
    "FIELD": {
        ("pvtw", "bw"): (0.9, 1.2, "rb/stb"),
        ("pvtw", "mu_w"): (0.1, 2.0, "cP"),
        ("density", "oil"): (37, 69, "lb/ft3"),
        ("density", "water"): (59, 78, "lb/ft3"),
        ("density", "gas"): (0.03, 0.31, "lb/ft3"),
    },
}


def source(system="METRIC", vid=7, region=1):
    dens = dict(oil=850, water=1020, gas=0.9) if system == "METRIC" else dict(oil=53, water=64, gas=0.056)
    return {
        "pvtw": [dict(version_id=vid, pvtnum=region, bw=1.02, mu_w=0.4,
                     p_ref=200, cw=4e-5, viscosibility=0)],
        "density": [dict(version_id=vid, pvtnum=region, **dens)],
    }


def evaluate(t, system="METRIC"):
    return evaluate_plausibility(7, system, t)


def one(outcomes, table, column, region=1):
    return next(o for o in outcomes if (o.rule.table, o.rule.column, o.pvtnum) == (table, column, region))


@pytest.mark.parametrize("system", EXPECTED)
@pytest.mark.parametrize("rule", RULES)
def test_exact_inclusive_bounds_and_adjacent_outside(system, rule):
    lo, hi, unit = EXPECTED[system][rule.table, rule.column]
    assert rule.bounds(system) == (lo, hi)
    assert rule.version == 1 and rule.legacy_severity == "warning"
    assert rule.rule_id == f"fluid.plausibility.{rule.table}.{rule.column}"
    for value, result, direction in (
        (math.nextafter(lo, -math.inf), "fail", "below"),
        (lo, "pass", None),
        ((lo + hi) / 2, "pass", None),
        (hi, "pass", None),
        (math.nextafter(hi, math.inf), "fail", "above"),
    ):
        t = source(system)
        t[rule.table][0][rule.column] = value
        o = one(evaluate(t, system), rule.table, rule.column)
        assert (o.lower, o.upper, o.unit) == (lo, hi, unit)
        assert o.applicability == "applicable"
        assert (o.result, o.violation_direction) == (result, direction)
        assert o.numeric_value == value
        assert o.numeric_failure is None
        assert o.row_key == (("version_id", StoredValue("integer", "7")),
                             ("pvtnum", StoredValue("integer", "1")))
        assert outside_range(value, (lo, hi)) == (result == "fail")


def test_field_bounds_are_legacy_rounded_not_converted():
    for rule in RULES:
        if rule.table == "density":
            metric = rule.bounds("METRIC")
            field = rule.bounds("FIELD")
            factor = units.factor("density", "METRIC", "FIELD")
            assert field != tuple(value * factor for value in metric)
    assert fluid.DENSITY_RANGE["FIELD"]["gas"] == (0.03, 0.31)


@pytest.mark.parametrize("bad,reason", [
    (None, "missing"), ("bad", "nonnumeric"), (b"bad", "nonnumeric"), (True, "nonnumeric"),
    (float("inf"), "nonfinite"), (float("-inf"), "nonfinite"), (float("nan"), "nonfinite"),
    (0, "bound_violation"), (-1, "bound_violation"),
])
def test_invalid_numeric_cell_does_not_mask_other_properties(bad, reason):
    t = source()
    t["pvtw"][0]["mu_w"] = bad
    t["density"][0]["gas"] = 6
    r = evaluate(t)
    o = one(r, "pvtw", "mu_w")
    assert o.result == "not_evaluated" and o.applicability == "unknown"
    assert o.numeric_failure == reason and o.reason == "invalid_numeric_evidence"
    assert o.observed is not None and o.numeric_value is None and o.violation_direction is None
    assert one(r, "pvtw", "bw").result == "pass"
    assert one(r, "density", "gas").result == "fail"
    assert one(r, "density", "oil").result == "pass"
    json.dumps([asdict(x) for x in r], allow_nan=False)


def test_empty_table_and_independent_inputs():
    t = source()
    t["pvtw"][0].update(p_ref="bad", cw=None, viscosibility=float("inf"))
    assert all(o.result == "pass" for o in evaluate(t))
    t["pvtw"] = []
    r = evaluate(t)
    assert len(r) == 5
    assert all(o.result == "not_evaluated" and o.reason == "table_empty" and o.row_key is None
               for o in r if o.rule.table == "pvtw")
    assert all(o.result == "pass" for o in r if o.rule.table == "density")
    t["density"] = []
    assert all(o.applicability == "unknown" for o in evaluate(t))


def test_region_anchor_order_and_invalid_region():
    t = source(region=10)
    for region in (2, 1, "bad", 0, 1.5):
        v = source(region=region)
        for key in t:
            t[key].extend(v[key])
    r = evaluate(t)
    oil = [o for o in r if (o.rule.table, o.rule.column) == ("density", "oil")]
    assert [o.pvtnum for o in oil] == [1, 2, 10, None, None, None]
    for o in oil[3:]:
        assert o.reason == "invalid_pvtnum_evidence" and o.result == "not_evaluated"
        assert o.row_key[-1][0] == "pvtnum" and o.observed == StoredValue("integer", "850")
    for rows in t.values():
        rows.reverse()
    assert json.dumps([asdict(x) for x in r], allow_nan=False) == json.dumps(
        [asdict(x) for x in evaluate(t)], allow_nan=False)


def test_duplicate_cross_revision_incomplete_sources_are_refused():
    t = source()
    t["pvtw"].append(dict(t["pvtw"][0], pvtnum=1.0))
    with pytest.raises(ValueError, match="duplicate composite"):
        evaluate(t)
    t = source()
    t["density"][0]["version_id"] = 8
    with pytest.raises(ValueError, match="another version"):
        evaluate(t)
    t = source()
    del t["density"][0]["oil"]
    with pytest.raises(KeyError):
        evaluate(t)
    with pytest.raises(ValueError, match="two explicit table"):
        evaluate({"pvtw": []})
    with pytest.raises(ValueError, match="known stored units"):
        evaluate(source(), "SI")
    with pytest.raises(ValueError, match="population"):
        evaluate({"pvtw": None, "density": []})


@pytest.fixture
def connection(cfg):
    con = db.connect(cfg.database)
    try:
        yield con
    finally:
        con.close()


def version(con, name, system="METRIC"):
    return models.create_version(con, "fluid", name,
                                 dict(unit_system=system, phases="OIL,WATER"))["version_id"]


def insert(con, vid, table, **changes):
    row = {**source(vid=vid)[table][0], **changes}
    con.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' for _ in row)})", tuple(row.values()))


@pytest.mark.parametrize("system,values,expected", [
    ("METRIC", (0.8, 2.1, 550, 1300, 0.4), [
        "oil density 550 outside 600-1100", "water density 1300 outside 950-1250",
        "gas density 0.4 outside 0.5-5.0"]),
    ("FIELD", (0.8, 2.1, 36, 79, 0.02), [
        "oil density 36 outside 37-69", "water density 79 outside 59-78",
        "gas density 0.02 outside 0.03-0.31"]),
])
def test_original_legacy_warning_text_order_and_severity(connection, system, values, expected):
    con = connection
    vid = version(con, "warning", system)
    bw, mu, oil, water, gas = values
    insert(con, vid, "pvtw", bw=bw, mu_w=mu)
    insert(con, vid, "density", oil=oil, water=water, gas=gas)
    # No GAS phase: legacy still examines all three stored density columns.
    before = con.total_changes
    r = read_plausibility(con, vid)
    assert before == con.total_changes and not con.in_transaction
    f = [f for f in fluid.validate(con, vid) if f["rule"] in {"pvtw_bw", "pvtw_mu", "density_range"}]
    assert [(x["rule"], x["severity"], x["where"], x["message"]) for x in f] == [
        ("pvtw_bw", "warning", "PVTW region 1", "Bw=0.8 is unusual (expected 0.9-1.2)"),
        ("pvtw_mu", "warning", "PVTW region 1", "water viscosity 2.1 cP is unusual"),
        *[("density_range", "warning", "DENSITY region 1", message) for message in expected],
    ]
    assert len(r) == 5 and all(o.result == "fail" and o.rule.legacy_severity == "warning" for o in r)
    assert [o.violation_direction for o in r] == ["below", "above", "below", "above", "below"]
    # Exact inclusive endpoints do not trigger either implementation.
    for table in ("pvtw", "density"):
        changes = {col: lo for (t, col), (lo, _, _) in EXPECTED[system].items() if t == table}
        insert(con, vid, table, pvtnum=2, **changes)
    r = read_plausibility(con, vid)
    assert all(o.result == "pass" for o in r if o.pvtnum == 2)
    assert [f for f in fluid.validate(con, vid) if f["rule"] in {"pvtw_bw", "pvtw_mu", "density_range"}] == f


def test_sqlite_invalid_values_and_legacy_malformed_input_behavior(connection):
    con = connection
    vid = version(con, "bad")
    insert(con, vid, "pvtw", bw=float("inf"), mu_w="bad")
    insert(con, vid, "density", gas=b"bad")
    r = read_plausibility(con, vid)
    assert one(r, "pvtw", "bw").numeric_failure == "nonfinite"
    assert one(r, "pvtw", "mu_w").observed == StoredValue("text", "bad")
    assert one(r, "density", "gas").observed == StoredValue("blob", "626164")
    assert one(r, "density", "oil").result == "pass"
    # The projection handles malformed inputs without changing legacy comparator semantics.
    with pytest.raises(TypeError):
        fluid.validate(con, vid)
    assert outside_range(float("nan"), (0.9, 1.2))


def test_revision_isolation_and_transaction_ownership(connection):
    con = connection
    a, b = version(con, "a"), version(con, "b", "FIELD")
    con.execute("BEGIN")
    insert(con, a, "pvtw")
    assert one(read_plausibility(con, a), "pvtw", "bw").result == "pass"
    assert all(o.reason == "table_empty" for o in read_plausibility(con, b))
    assert all(o.unit_system == "FIELD" for o in read_plausibility(con, b))
    with pytest.raises(LookupError):
        read_plausibility(con, 999)
    assert con.in_transaction
    con.execute("ROLLBACK")
    assert all(o.reason == "table_empty" for o in read_plausibility(con, a))
    with pytest.raises(LookupError):
        read_plausibility(con, 999)
    assert not con.in_transaction
    con.execute("DROP TABLE density")
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        read_plausibility(con, a)
    assert not con.in_transaction


def test_concurrent_writer_cannot_mix_population_snapshots(connection, cfg):
    con = connection
    con.execute("PRAGMA journal_mode=WAL")
    vid = version(con, "snapshot")
    insert(con, vid, "pvtw")
    writer = db.connect(cfg.database)
    wrote = []
    def update_after_header(sql):
        if sql.startswith("SELECT * FROM pvtw") and not wrote:
            insert(writer, vid, "density", gas=6)
            wrote.append(True)
    con.set_trace_callback(update_after_header)
    try:
        r = read_plausibility(con, vid)
        assert wrote and one(r, "density", "gas", None).reason == "table_empty"
        assert one(r, "pvtw", "bw").result == "pass"
    finally:
        con.set_trace_callback(None)
        writer.close()
    assert one(read_plausibility(con, vid), "density", "gas").result == "fail"
