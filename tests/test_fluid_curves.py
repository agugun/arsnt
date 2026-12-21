"""Existing fluid curve/branch/region predicates with explicit ordered evidence."""
import json
import sqlite3
from dataclasses import asdict

import pytest

from arsnt.core import db
from arsnt.validators import fluid
from arsnt.validators.fluid_curves import (
    PVTO_RULES, REGION_RULES, REGION_UNION, RULES, SAT_BO, SAT_COUNT, SAT_FIRST,
    SAT_P, SIMPLE_RULES, TOP_ROWS, UNDER_BO, UNDER_MU, evaluate_curves, read_curves,
)

TABLES = ("pvto", "pvdo", "pvdg", "pvtg", "pvtw", "density")


def src():
    return {table: [] for table in TABLES}


def pvto(rs, p, bo, mu, sat, reg=1, vid=7):
    return dict(version_id=vid, pvtnum=reg, rs=rs, pressure=p, bo=bo, mu_o=mu, is_saturated=sat)


def valid_live(reg=1, vid=7):
    return [
        pvto(10, 100, 1.2, 1.1, 1, reg, vid),
        pvto(10, 150, 1.2, 1.1, 0, reg, vid),  # equality allowed
        pvto(20, 200, 1.2, 0.9, 1, reg, vid),  # saturated Bo equality allowed
        pvto(20, 250, 1.15, 1.0, 0, reg, vid),
    ]


def dead(table, p, fvf, mu, reg=1, vid=7):
    return {"version_id": vid, "pvtnum": reg, "pressure": p,
            ("bo" if table == "pvdo" else "bg"): fvf,
            ("mu_o" if table == "pvdo" else "mu_g"): mu}


def outcomes(tables, units="METRIC"):
    return evaluate_curves(7, units, tables)


def one(results, rule, region=None, rs=None):
    matches = [r for r in results if r.rule == rule and r.region == region and r.branch_rs == rs]
    assert len(matches) == 1, matches
    return matches[0]


def test_live_curve_exact_legacy_equality_and_row_evidence():
    t = src()
    t["pvto"] = list(reversed(valid_live()))
    r = outcomes(t)
    for rs in (10, 20):
        for rule in (SAT_COUNT, SAT_FIRST, UNDER_BO, UNDER_MU):
            assert one(r, rule, 1, rs).result == "pass"
    for rule in (SAT_P, SAT_BO):
        assert one(r, rule, 1).result == "pass"
    assert one(r, TOP_ROWS, 1, 20).result == "pass"
    trend = one(r, UNDER_BO, 1, 10)
    assert [p.axis for p in trend.points] == [100, 150]
    assert [p.value for p in trend.points] == [1.2, 1.2]
    assert trend.points[0].row.key == (("version_id", "integer:7"), ("pvtnum", "integer:1"),
                                       ("rs", "integer:10"), ("pressure", "integer:100"))
    assert trend.axis_unit == "bar" and trend.value_unit == "rm3/sm3"
    t["pvto"].reverse()
    assert json.dumps([asdict(o) for o in r], allow_nan=False) == json.dumps(
        [asdict(o) for o in outcomes(t)], allow_nan=False,
    )


def test_exact_failed_pair_evidence_and_warning_severity():
    t = src()
    t["pvto"] = [
        pvto(10, 100, 1.2, 1.0, 1), pvto(10, 150, 1.3, 0.9, 0),
        pvto(20, 100, 1.1, 0.8, 1), pvto(20, 150, 1.0, 0.9, 0),
    ]
    r = outcomes(t)
    for rule, reg, rs in ((UNDER_BO, 1, 10), (UNDER_MU, 1, 10), (SAT_P, 1, None), (SAT_BO, 1, None)):
        o = one(r, rule, reg, rs)
        assert o.result == "fail" and len(o.violating_pairs) == 1
    bo = one(r, UNDER_BO, 1, 10)
    first, next_ = bo.violating_pairs[0]
    assert (first.axis, first.value, next_.axis, next_.value) == (100, 1.2, 150, 1.3)
    assert first.row.key[-1] == ("pressure", "integer:100")
    assert next_.row.key[-1] == ("pressure", "integer:150")
    assert one(r, UNDER_MU, 1, 10).rule.legacy_severity == "warning"
    assert one(r, SAT_P, 1).violating_pairs[0][0].axis == 10
    assert one(r, SAT_P, 1).violating_pairs[0][1].axis == 20


@pytest.mark.parametrize("flags", [(0, 0), (1, 1)])
def test_bad_saturation_count_does_not_create_false_branch_or_line_pass(flags):
    t = src()
    t["pvto"] = valid_live()
    t["pvto"][2]["is_saturated"], t["pvto"][3]["is_saturated"] = flags
    r = outcomes(t)
    count = one(r, SAT_COUNT, 1, 20)
    assert count.result == "fail" and count.observed == sum(flags) and count.expected == 1
    for rule in (SAT_FIRST, UNDER_BO, UNDER_MU):
        assert one(r, rule, 1, 20).reason == "saturated_count_failed"
    assert one(r, SAT_P, 1).reason == one(r, SAT_BO, 1).reason == "incomplete_saturated_line"
    assert one(r, TOP_ROWS, 1, 20).reason == "invalid_highest_rs_branch"
    assert one(r, UNDER_BO, 1, 10).result == "pass"


def test_misplaced_saturated_row_preserves_reference_pressures():
    t = src()
    t["pvto"] = valid_live()
    t["pvto"][0]["is_saturated"], t["pvto"][1]["is_saturated"] = 0, 1
    r = outcomes(t)
    first = one(r, SAT_FIRST, 1, 10)
    assert first.result == "fail" and (first.observed, first.expected) == (150, 100)
    assert first.value_unit == "bar"
    assert one(r, UNDER_BO, 1, 10).reason == "saturated_position_failed"
    assert one(r, UNDER_MU, 1, 10).result == "not_evaluated"
    assert one(r, SAT_BO, 1).reason == "incomplete_saturated_line"


def test_single_saturated_row_top_count_fails_and_no_vacuous_trends():
    t = src()
    t["pvto"] = [pvto(10, 100, 1.2, 1.1, 1)]
    r = outcomes(t)
    assert one(r, SAT_COUNT, 1, 10).result == "pass"
    assert one(r, SAT_FIRST, 1, 10).result == "pass"
    for rule, rs in ((UNDER_BO, 10), (UNDER_MU, 10), (SAT_P, None), (SAT_BO, None)):
        assert one(r, rule, 1, rs).reason == "insufficient_pairs"
    top = one(r, TOP_ROWS, 1, 10)
    assert top.result == "fail" and (top.observed, top.expected) == (1, 2)


def test_no_sat_rows_in_all_branches_does_not_crash_or_pass():
    t = src()
    t["pvto"] = [pvto(10, 100, 1.2, 1.1, 0), pvto(20, 200, 1.3, 1.0, 0)]
    r = outcomes(t)
    assert one(r, SAT_COUNT, 1, 10).result == "fail"
    assert one(r, SAT_COUNT, 1, 20).result == "fail"
    assert one(r, SAT_P, 1).reason == "incomplete_saturated_line"


@pytest.mark.parametrize("table", ["pvdo", "pvdg"])
def test_simple_curves_independent_regions_strict_fvf_and_equal_viscosity(table):
    t = src()
    t[table] = [
        dead(table, 200, 0.9, 1.1, 1), dead(table, 100, 1.0, 1.1, 1),
        dead(table, 100, 10.0, 0.1, 2), dead(table, 200, 9.0, 0.1, 2),
    ]
    rules = SIMPLE_RULES[table]
    r = outcomes(t)
    for reg in (1, 2):
        for rule in rules:
            assert one(r, rule, reg).result == "pass"
    t[table][0] = dead(table, 200, 1.0, 1.0, 1)
    r = outcomes(t)
    assert one(r, rules[1], 1).result == "fail"  # FVF equality is forbidden here
    v = one(r, rules[2], 1)
    assert v.result == "fail" and v.rule.legacy_severity == "warning"
    assert one(r, rules[1], 2).result == "pass"
    assert one(r, rules[2], 2).result == "pass"


@pytest.mark.parametrize("table", ["pvdo", "pvdg"])
def test_simple_minimum_rows_and_no_vacuous_pass(table):
    t = src()
    t[table] = [dead(table, 100, 1.0, 1.0)]
    r = outcomes(t)
    rules = SIMPLE_RULES[table]
    assert one(r, rules[0], 1).result == "fail"
    assert one(r, rules[0], 1).observed == 1
    assert one(r, rules[1], 1).reason == one(r, rules[2], 1).reason == "insufficient_pairs"


def test_region_union_gaps_and_present_only_coverage():
    t = src()
    t["pvto"] = valid_live(1) + valid_live(3)
    t["pvdo"] = [dead("pvdo", 100, 1.0, 1.0, 1)]
    t["density"] = [dict(version_id=7, pvtnum=3)]
    r = outcomes(t)
    union = one(r, REGION_UNION)
    assert union.result == "fail" and union.observed == (1, 3) and union.expected == (1, 2)
    assert one(r, REGION_RULES["pvto"]).result == "pass"  # covers observed union even if gaps
    d = one(r, REGION_RULES["density"])
    assert d.result == "fail" and d.observed == (3,) and d.expected == (1, 3)
    assert any(ref.table == "pvto" for ref in d.reference_rows)
    assert one(r, REGION_RULES["pvdo"]).result == "fail"
    assert one(r, REGION_RULES["pvtw"]).reason == "table_empty"


def test_empty_scope_enumerates_all_rule_families_never_pass():
    r = outcomes(src())
    assert {o.rule.rule_id for o in r} == {rule.rule_id for rule in RULES}
    assert len(r) == len(RULES) == 20
    assert all(o.result == "not_evaluated" and o.applicability == "unknown" for o in r)
    assert all(o.rule.version == 1 for o in r)


@pytest.mark.parametrize("column,value", [("rs", float("inf")), ("pressure", "bad"),
                                           ("is_saturated", 2), ("pvtnum", 1.5)])
def test_invalid_grouping_or_flag_is_explicit_and_json_safe(column, value):
    t = src()
    t["pvto"] = valid_live()
    t["pvto"][0][column] = value
    r = outcomes(t)
    for rule in PVTO_RULES:
        o = one(r, rule)
        assert o.result == "not_evaluated" and o.reason == "invalid_grouping_or_saturation_evidence"
        assert o.invalid_inputs[0].column == column
        json.dumps(asdict(o), allow_nan=False)
    if column == "pvtnum":
        assert one(r, REGION_UNION).reason == "invalid_region_evidence"


@pytest.mark.parametrize("value", [float("inf"), float("nan"), None, "bad", b"bad"])
def test_invalid_ordinate_is_not_evaluated_and_unrelated_comparison_can_run(value):
    t = src()
    t["pvto"] = valid_live()
    t["pvto"][1]["bo"] = value
    r = outcomes(t)
    o = one(r, UNDER_BO, 1, 10)
    assert o.result == "not_evaluated" and o.reason == "invalid_numeric_evidence"
    assert o.invalid_inputs[0].column == "bo"
    assert o.invalid_inputs[0].row.key[-1] == ("pressure", "integer:150")
    assert one(r, UNDER_MU, 1, 10).result == "pass"
    json.dumps(asdict(o), allow_nan=False)


def test_invalid_simple_pressure_no_ordering_and_valid_field_labels():
    t = src()
    t["pvdg"] = [dead("pvdg", 100, 1.0, 1.0), dead("pvdg", float("inf"), 0.9, 1.0)]
    r = outcomes(t, "FIELD")
    for rule in SIMPLE_RULES["pvdg"]:
        o = one(r, rule)
        assert o.result == "not_evaluated"
        assert o.invalid_inputs[0].observed == "real:inf"
    t["pvdg"][1]["pressure"] = 200
    r = outcomes(t, "FIELD")
    o = one(r, SIMPLE_RULES["pvdg"][1], 1)
    assert (o.axis_unit, o.value_unit) == ("psia", "rb/Mscf")
    assert one(r, SIMPLE_RULES["pvdg"][2], 1).value_unit == "cP"


def test_missing_conflicting_or_cross_version_source_is_refused():
    t = src()
    del t["pvtg"]
    with pytest.raises(ValueError, match="six explicit"):
        outcomes(t)
    t = src()
    t["pvto"] = [pvto(10, 100, 1.1, 1.0, 1, vid=8)]
    with pytest.raises(ValueError, match="another version"):
        outcomes(t)
    t["pvto"] = valid_live()
    t["pvto"].append({**t["pvto"][0], "pressure": 100.0})
    with pytest.raises(ValueError, match="duplicate"):
        outcomes(t)
    t["pvto"] = valid_live()
    del t["pvto"][0]["bo"]
    with pytest.raises(KeyError):
        outcomes(t)
    with pytest.raises(ValueError, match="known stored units"):
        outcomes(src(), "LAB")


@pytest.fixture
def con(cfg):
    c = db.connect(cfg.database)
    c.execute("INSERT INTO fluid_models(name) VALUES('Curve fixture')")
    try:
        yield c
    finally:
        c.close()


def version(con):
    return con.execute("INSERT INTO fluid_model_versions(fluid_model_id,unit_system,phases) "
                       "VALUES(1,'METRIC','OIL,GAS,WATER')").lastrowid


def insert(con, table, row):
    keys = ",".join(row)
    placeholders = ",".join("?" for _ in row)
    con.execute(f"INSERT INTO {table}({keys}) VALUES({placeholders})", tuple(row.values()))


def test_exact_legacy_error_warning_messages_order_and_structured_counterparts(con):
    vid = version(con)
    for row in (
        pvto(10, 100, 1.2, 1.0, 1, vid=vid), pvto(10, 150, 1.3, 0.9, 0, vid=vid),
        pvto(20, 100, 1.1, 1.0, 1, vid=vid),
    ):
        insert(con, "pvto", row)
    for row in (dead("pvdo", 100, 1.0, 1.0, vid=vid), dead("pvdo", 200, 1.0, 1.0, vid=vid)):
        insert(con, "pvdo", row)
    for row in (dead("pvdg", 100, 0.02, 0.02, vid=vid), dead("pvdg", 200, 0.01, 0.01, vid=vid)):
        insert(con, "pvdg", row)
    insert(con, "pvtw", dict(version_id=vid, pvtnum=1, p_ref=100, bw=1, cw=0, mu_w=1))
    insert(con, "density", dict(version_id=vid, pvtnum=1, oil=800, water=1000, gas=1))
    failures = [
        ("pvto_under_bo", "error", "Bo must fall with pressure above Pb", "PVTO region 1, Rs=10"),
        ("pvto_under_mu", "warning", "oil viscosity usually rises with pressure above Pb", "PVTO region 1, Rs=10"),
        ("pvto_sat_p", "error", "saturation pressure must increase with Rs", "PVTO region 1"),
        ("pvto_sat_bo", "error", "Bo must increase with Rs along the saturated line", "PVTO region 1"),
        ("pvto_undersat_top", "error", "highest Rs block needs undersaturated rows (OPM requirement)", "PVTO region 1"),
        ("fvf_decreasing", "error", "Bo must fall as pressure rises", "PVDO region 1"),
        ("visc_increasing", "warning", "viscosity usually rises with pressure", "PVDG region 1"),
    ]
    assert fluid.validate(con, vid) == [
        dict(rule=rule, severity=severity, message=message, where=where)
        for rule, severity, message, where in failures
    ]
    r = read_curves(con, vid)
    assert [(o.rule.legacy_key, o.rule.legacy_severity) for o in r if o.result == "fail"] == [
        (rule, severity) for rule, severity, *_ in failures
    ]


def test_exact_region_legacy_errors_and_presence_separate(con):
    vid = version(con)
    for row in valid_live(1, vid) + valid_live(3, vid):
        insert(con, "pvto", row)
    for row in (dead("pvdg", 100, 0.02, 0.01, 1, vid), dead("pvdg", 200, 0.01, 0.02, 1, vid)):
        insert(con, "pvdg", row)
    insert(con, "pvtw", dict(version_id=vid, pvtnum=1, p_ref=100, bw=1, cw=0, mu_w=1))
    insert(con, "density", dict(version_id=vid, pvtnum=1, oil=800, water=1000, gas=1))
    assert [x["message"] for x in fluid.validate(con, vid)] == [
        "PVT regions must be 1..N without gaps, got [1, 3]",
        "PVDG covers regions [1], expected [1, 3]",
        "PVTW covers regions [1], expected [1, 3]",
        "DENSITY covers regions [1], expected [1, 3]",
    ]
    r = read_curves(con, vid)
    assert one(r, REGION_RULES["pvdo"]).result == "not_evaluated"  # alternate table absence
    assert one(r, REGION_RULES["pvdg"]).result == "fail"


def test_read_revision_isolation_and_transaction_ownership(con):
    first, second = version(con), version(con)
    con.execute("BEGIN")
    for row in valid_live(vid=first):
        insert(con, "pvto", row)
    before = con.total_changes
    assert one(read_curves(con, first), UNDER_BO, 1, 10).result == "pass"
    assert one(read_curves(con, second), UNDER_BO).result == "not_evaluated"
    assert con.total_changes == before and con.in_transaction
    with pytest.raises(LookupError):
        read_curves(con, 123)
    assert con.in_transaction
    con.execute("ROLLBACK")
    assert one(read_curves(con, first), UNDER_BO).reason == "table_empty"
    assert not con.in_transaction
    with pytest.raises(LookupError):
        read_curves(con, 123)
    assert not con.in_transaction
    con.execute("DROP TABLE pvtg")
    with pytest.raises(sqlite3.OperationalError):
        read_curves(con, first)
    assert not con.in_transaction


def test_read_snapshot_consistent_across_concurrent_writer(con, cfg):
    con.execute("PRAGMA journal_mode=WAL")
    vid = version(con)
    writer = db.connect(cfg.database)
    completed = []
    def write_after_header(sql):
        if sql.startswith("SELECT * FROM pvto") and not completed:
            for row in valid_live(vid=vid):
                insert(writer, "pvto", row)
            completed.append(True)
    con.set_trace_callback(write_after_header)
    try:
        assert one(read_curves(con, vid), UNDER_BO).reason == "table_empty"
        assert completed
    finally:
        con.set_trace_callback(None)
        writer.close()
    assert one(read_curves(con, vid), UNDER_BO, 1, 10).result == "pass"
