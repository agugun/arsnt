"""Stored fluid numerical QC: source schema, explicit finite validity and evidence."""
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

import pytest

from arsnt.core import db
from arsnt.deck import units
from arsnt.validators.fluid_numeric import RULES, StoredValue, evaluate_numeric, read_numeric


# Independent fixtures: one plausible row per table, using actual schema keys.
ROWS = {
    "pvto": dict(pvtnum=1, rs=0.0, pressure=100.0, bo=1.2, mu_o=1.1, is_saturated=1),
    "pvdo": dict(pvtnum=1, pressure=100.0, bo=1.2, mu_o=1.1),
    "pvdg": dict(pvtnum=1, pressure=100.0, bg=0.01, mu_g=0.02),
    "pvtg": dict(pvtnum=1, pressure=100.0, rv=0.0, bg=0.01, mu_g=0.02, is_saturated=1),
    "pvtw": dict(pvtnum=1, p_ref=100.0, bw=1.02, cw=0.0, mu_w=0.5, viscosibility=-0.001),
    "density": dict(pvtnum=1, oil=850.0, water=1020.0, gas=0.9),
    "rsvd": dict(eqlnum=1, depth=-100.0, rs=0.0),
    "pbvd": dict(eqlnum=1, depth=100.0, pb=100.0),
}
EXPECTED_FINITE_ONLY = {("pvtw", "viscosibility"), ("rsvd", "depth"), ("pbvd", "depth")}
EXPECTED_NONNEGATIVE = {("pvto", "rs"), ("pvtg", "rv"), ("pvtw", "cw"), ("rsvd", "rs")}


def source(vid=7):
    return {table: [dict(version_id=vid, **row)] for table, row in ROWS.items()}


def index(results):
    return {(r.rule.table, r.rule.column): r for r in results}


def for_rule(table, field, value):
    tables = source()
    tables[table][0][field] = value
    return index(evaluate_numeric(7, "METRIC", tables))[table, field]


def test_catalog_maps_every_real_column_and_exact_schema_sign_bounds():
    # Derive coverage independently from each actual schema, not the new module.
    for schema in ("schema.sql", "schema_base.sql"):
        sql = (Path(db.__file__).parent / schema).read_text()
        with sqlite3.connect(":memory:") as conn:
            conn.executescript(sql)
            expected = {
                (table, row[1])
                for table in ROWS
                for row in conn.execute(f"PRAGMA table_info({table})")
                if row[2] == "REAL"
            }
            assert {(r.table, r.column) for r in RULES} == expected
            assert len(expected) == len(RULES) == 26
            assert len({r.rule_id for r in RULES}) == 26
            for rule in RULES:
                assert rule.version == 1
                assert rule.rule_id == f"fluid.numeric.{rule.table}.{rule.column}"
                key = (rule.table, rule.column)
                bound = ("finite_only" if key in EXPECTED_FINITE_ONLY else
                         "nonnegative" if key in EXPECTED_NONNEGATIVE else "positive")
                assert rule.bound == bound
                table_sql = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE name = ?", (rule.table,),
                ).fetchone()[0]
                if bound == "finite_only":
                    assert f"CHECK ({rule.column} >" not in table_sql
                else:
                    op = ">=" if bound == "nonnegative" else ">"
                    assert f"CHECK ({rule.column} {op} 0)" in table_sql


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.rule_id)
def test_every_column_reports_valid_and_all_invalid_value_categories(rule):
    r = for_rule(rule.table, rule.column, 1.5)
    assert r.result == "pass" and r.row_count == r.finite_count == r.valid_count == 1
    assert r.finite_min == r.finite_max == 1.5
    assert r.issues == ()
    for value, reason in (
        (None, "missing"), (float("nan"), "nonfinite"), (float("inf"), "nonfinite"),
        (float("-inf"), "nonfinite"), ("bad", "nonnumeric"), (b"bad", "nonnumeric"),
        (True, "nonnumeric"),
    ):
        r = for_rule(rule.table, rule.column, value)
        assert r.result == "fail" and r.valid_count == r.finite_count == 0
        assert r.row_count == 1 and r.finite_min is None and r.finite_max is None
        assert getattr(r, reason + "_count") == 1
        assert r.issues[0].reason == reason
        assert r.issues[0].row_key[0] == ("version_id", StoredValue("integer", "7"))
        # Both anchors and findings must remain valid standard JSON, even when
        # a nonfinite key or observed value is present.
        json.dumps(asdict(r), allow_nan=False)


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.rule_id)
def test_every_column_keeps_existing_zero_and_negative_boundaries(rule):
    zero = for_rule(rule.table, rule.column, 0.0)
    negative = for_rule(rule.table, rule.column, -1.0)
    assert zero.result == ("fail" if rule.bound == "positive" else "pass")
    assert negative.result == ("pass" if rule.bound == "finite_only" else "fail")
    for value, result in ((0.0, zero), (-1.0, negative)):
        assert result.finite_count == 1
        assert result.finite_min == result.finite_max == value
        assert result.bound_violation_count == int(result.result == "fail")
        if result.issues:
            assert result.issues[0].observed == StoredValue("real", repr(value))


def test_empty_table_is_explicitly_not_evaluated_not_pass_or_na():
    tables = source()
    tables["pvto"] = []
    results = index(evaluate_numeric(7, "METRIC", tables))
    for col in ("rs", "pressure", "bo", "mu_o"):
        r = results["pvto", col]
        assert (r.applicability, r.result, r.reason) == ("unknown", "not_evaluated", "table_empty")
        assert r.row_count == r.valid_count == r.finite_count == 0
        assert r.finite_min is None and r.finite_max is None and not r.issues
    assert results["pvtw", "bw"].result == "pass"


def test_invalid_counts_and_extrema_preserve_entire_finite_population():
    tables = source()
    rows = [
        dict(version_id=7, pvtnum=1, pressure=i, bo=value, mu_o=1.0)
        for i, value in enumerate((1.2, -0.2, float("inf"), None, "bad", 0.0), 1)
    ]
    tables["pvdo"] = rows
    r = index(evaluate_numeric(7, "METRIC", tables))["pvdo", "bo"]
    assert r.result == "fail"
    assert (r.row_count, r.valid_count, r.finite_count) == (6, 1, 3)
    assert (r.missing_count, r.nonnumeric_count, r.nonfinite_count, r.bound_violation_count) == (1, 1, 1, 2)
    assert (r.finite_min, r.finite_max) == (-0.2, 1.2)
    assert [issue.row_key[-1][1].value for issue in r.issues] == ["2", "3", "4", "5", "6"]
    tables["pvdo"] = list(reversed(rows))
    assert json.dumps(asdict(r), allow_nan=False) == json.dumps(
        asdict(index(evaluate_numeric(7, "METRIC", tables))["pvdo", "bo"]), allow_nan=False,
    )


def test_full_composite_keys_distinguish_branches_and_columns():
    tables = source()
    tables["pvto"] = [
        dict(version_id=7, pvtnum=2, rs=rs, pressure=100.0, bo=float("inf"), mu_o=1.0, is_saturated=1)
        for rs in (0.0, 10.0)
    ]
    r = index(evaluate_numeric(7, "METRIC", tables))["pvto", "bo"]
    assert len(r.issues) == 2
    assert r.rule.column == "bo"
    assert r.issues[0].row_key == (
        ("version_id", StoredValue("integer", "7")), ("pvtnum", StoredValue("integer", "2")),
        ("rs", StoredValue("real", "0.0")), ("pressure", StoredValue("real", "100.0")),
    )
    assert r.issues[1].row_key[2] == ("rs", StoredValue("real", "10.0"))
    assert r.issues[1].observed == StoredValue("real", "inf")


def test_missing_sources_invalid_units_duplicate_and_cross_revision_are_refused():
    tables = source()
    del tables["pvto"]
    with pytest.raises(ValueError, match="all eight"):
        evaluate_numeric(7, "METRIC", tables)
    with pytest.raises(ValueError, match="known stored units"):
        evaluate_numeric(7, "LAB", source())
    with pytest.raises(ValueError, match="another version"):
        evaluate_numeric(7, "METRIC", source(8))
    tables = source()
    tables["pvto"].append(tables["pvto"][0].copy())
    with pytest.raises(ValueError, match="duplicate composite"):
        evaluate_numeric(7, "METRIC", tables)
    tables = source()
    del tables["pvto"][0]["bo"]
    with pytest.raises(KeyError):
        evaluate_numeric(7, "METRIC", tables)
    tables = source()
    tables["pvto"] = None
    with pytest.raises(ValueError, match="explicit source rows"):
        evaluate_numeric(7, "METRIC", tables)


def test_field_metric_outcomes_and_units_follow_existing_converter():
    tables = source()
    before = index(evaluate_numeric(7, "METRIC", tables))
    field_tables = units.convert_fluid({"header": {"unit_system": "METRIC"}, "tables": tables}, "FIELD")["tables"]
    after = index(evaluate_numeric(7, "FIELD", field_tables))
    assert all(r.result == "pass" for r in before.values())
    assert all(r.result == "pass" for r in after.values())
    labels = {
        ("pvto", "rs"): ("sm3/sm3", "Mscf/stb"),
        ("pvtg", "rv"): ("sm3/sm3", "stb/Mscf"),
        ("pvdo", "bo"): ("rm3/sm3", "rb/stb"),
        ("pvdg", "bg"): ("rm3/sm3", "rb/Mscf"),
        ("pvto", "pressure"): ("bar", "psia"),
        ("pvtw", "bw"): ("rm3/sm3", "rb/stb"),
        ("pvtw", "cw"): ("1/bar", "1/psi"),
        ("pvtw", "viscosibility"): ("1/bar", "1/psi"),
        ("pvtw", "mu_w"): ("cP", "cP"),
        ("density", "oil"): ("kg/m3", "lb/ft3"),
        ("rsvd", "depth"): ("m", "ft"),
    }
    for key, (metric, field) in labels.items():
        assert (before[key].unit, after[key].unit) == (metric, field)
    assert after["pvto", "pressure"].finite_min == pytest.approx(1450.3773773)
    assert after["density", "oil"].finite_min == pytest.approx(53.06376649)
    assert after["rsvd", "depth"].finite_min == pytest.approx(-328.0839895)


@pytest.fixture
def con(cfg):
    connection = db.connect(cfg.database)
    connection.execute("INSERT INTO fluid_models(name) VALUES('Numerical fixture')")
    try:
        yield connection
    finally:
        connection.close()


def version(con, unit="METRIC"):
    return con.execute(
        "INSERT INTO fluid_model_versions(fluid_model_id,unit_system,phases) VALUES(1,?, 'OIL')", (unit,),
    ).lastrowid


def insert(con, vid, table, **changes):
    row = {**ROWS[table], **changes, "version_id": vid}
    keys = ",".join(row)
    placeholders = ",".join("?" for _ in row)
    con.execute(f"INSERT INTO {table}({keys}) VALUES({placeholders})", tuple(row.values()))


def test_real_sqlite_accepts_inf_and_text_but_numeric_qc_fails_them(con):
    first = version(con)
    second = version(con, "FIELD")
    insert(con, first, "pvto", pressure=float("inf"), bo="bad")
    insert(con, first, "density", gas=b"bad")
    insert(con, second, "pvto")
    before = con.total_changes
    a = index(read_numeric(con, first))
    b = index(read_numeric(con, second))
    assert con.total_changes == before and not con.in_transaction
    assert a["pvto", "pressure"].nonfinite_count == 1
    assert a["pvto", "bo"].nonnumeric_count == 1
    assert a["pvto", "bo"].issues[0].observed == StoredValue("text", "bad")
    assert a["pvto", "bo"].issues[0].row_key[-1] == ("pressure", StoredValue("real", "inf"))
    assert a["density", "gas"].issues[0].observed == StoredValue("blob", "626164")
    assert b["pvto", "pressure"].result == "pass" and b["pvto", "pressure"].unit == "psia"
    assert b["density", "gas"].result == "not_evaluated"


def test_own_transaction_and_caller_transaction_are_distinct(con):
    vid = version(con)
    con.execute("BEGIN")
    insert(con, vid, "pvto")
    assert index(read_numeric(con, vid))["pvto", "bo"].result == "pass"
    assert con.in_transaction
    with pytest.raises(LookupError):
        read_numeric(con, 999)
    assert con.in_transaction
    con.execute("ROLLBACK")
    assert index(read_numeric(con, vid))["pvto", "bo"].result == "not_evaluated"
    assert not con.in_transaction
    with pytest.raises(LookupError):
        read_numeric(con, 999)
    assert not con.in_transaction


def test_missing_table_read_refused_with_owned_transaction_rolled_back(con):
    vid = version(con)
    con.execute("DROP TABLE pbvd")
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        read_numeric(con, vid)
    assert not con.in_transaction


def test_one_consistent_snapshot_despite_concurrent_writer(con, cfg):
    con.execute("PRAGMA journal_mode=WAL")
    vid = version(con)
    writer = db.connect(cfg.database)
    wrote = []
    def update_after_header(sql):
        if sql.startswith("SELECT * FROM pvto") and not wrote:
            insert(writer, vid, "pvto")
            wrote.append(True)
    con.set_trace_callback(update_after_header)
    try:
        r = index(read_numeric(con, vid))
        assert wrote and r["pvto", "bo"].result == "not_evaluated"
    finally:
        con.set_trace_callback(None)
        writer.close()
    assert index(read_numeric(con, vid))["pvto", "bo"].result == "pass"
