"""Versioned fluid source contract: exact snapshots, rule parity and row anchors."""
import hashlib
import json
import sqlite3
from collections import Counter

import pytest

from arsnt.core import db, models
from arsnt.validators import fluid_curves, fluid_depth, fluid_numeric, fluid_plausibility, fluid_presence
from arsnt.validators.fluid_qc_dataset import (
    FINGERPRINT_HEADER, SCHEMA_NAME, SCHEMA_VERSION, SOURCE_FORMAT, TABLES, read_fluid_qc_dataset,
)


@pytest.fixture
def connection(cfg):
    con = db.connect(cfg.database)
    try:
        yield con
    finally:
        con.close()


def version(con, name="fluid", unit="METRIC", **header):
    return models.create_version(
        con, "fluid", name,
        dict(unit_system=unit, phases="OIL,WATER,GAS", **header),
    )["version_id"]


def insert(con, vid, table, **values):
    row = {"version_id": vid, **values}
    return con.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' for _ in row)})", tuple(row.values()))


def populate(con, vid):
    for rs, sat_p in ((20, 100), (40, 200)):
        insert(con, vid, "pvto", pvtnum=1, rs=rs, pressure=sat_p, bo=1.2, mu_o=1, is_saturated=1)
        # Bo rising and viscosity falling: independent legacy error/warning.
        insert(con, vid, "pvto", pvtnum=1, rs=rs, pressure=sat_p + 30, bo=1.3, mu_o=0.9, is_saturated=0)
    for p, bo, bg in ((100, 1.1, 0.02), (200, 1.0, 0.01)):
        insert(con, vid, "pvdo", pvtnum=1, pressure=p, bo=bo, mu_o=1.0)
        insert(con, vid, "pvdg", pvtnum=1, pressure=p, bg=bg, mu_g=0.02)
        insert(con, vid, "pvtg", pvtnum=1, pressure=p, rv=0.01, bg=bg, mu_g=0.02, is_saturated=1)
    insert(con, vid, "pvtw", pvtnum=1, p_ref=100, bw=1.3, mu_w=0.4, cw=4e-5, viscosibility=0)
    insert(con, vid, "density", pvtnum=1, oil=850, water=1020, gas=0.9)
    insert(con, vid, "rsvd", eqlnum=4, depth=2000, rs=50)
    insert(con, vid, "pbvd", eqlnum=4, depth=2100, pb=300)


def table(dataset, name):
    return next(t for t in dataset["tables"] if t["table"] == name)


def records(dataset, family):
    return [o for o in dataset["outcomes"] if o["family"] == family]


def get(dataset, rule_id):
    return next(o for o in dataset["outcomes"] if o["rule_id"] == rule_id)


def key(ref):
    return ref["table"], tuple((k["column"], k["kind"], k["value"]) for k in ref["key"])


def references(value):
    if isinstance(value, dict):
        if set(value) == {"table", "key"} and isinstance(value["key"], list):
            yield key(value)
        for v in value.values():
            yield from references(v)
    elif isinstance(value, list):
        for v in value:
            yield from references(v)


def payload(vid):
    return json.dumps({"schema": 1, "version_id": vid, "sample": "synthetic",
                       "lab": {"cce": [{"pressure": 100, "relative_volume": 1.0}]},
                       "model": {"cce": [{"pressure": 100, "relative_volume": 1.1},
                                         {"pressure": 200, "relative_volume": 0.9}]}}).encode()


def test_source_catalog_outcome_parity_and_all_anchors(connection):
    con = connection
    vid = version(con)
    populate(con, vid)
    changes = con.total_changes
    d = read_fluid_qc_dataset(con, vid)
    assert con.total_changes == changes and not con.in_transaction
    assert d["schema"] == {"name": SCHEMA_NAME, "version": SCHEMA_VERSION}
    assert d["revision"]["id"] == vid and d["revision"]["unit_system"] == "METRIC"
    assert d["engineering_eligibility"] == "not_evaluated"
    assert d["scope_gaps"] and "pvtg_branch_consistency_not_mapped" in d["scope_gaps"]
    assert "overall" not in d
    assert [t["table"] for t in d["tables"]] == list(TABLES)
    assert {t["table"]: t["row_count"] for t in d["tables"]} == {
        "pvto": 4, "pvdo": 2, "pvdg": 2, "pvtg": 2, "pvtw": 1, "density": 1, "rsvd": 1, "pbvd": 1}
    header = con.execute("SELECT * FROM fluid_model_versions WHERE id=?", (vid,)).fetchone()
    rows = {t: con.execute(f"SELECT * FROM {t} WHERE version_id=?", (vid,)).fetchall() for t in TABLES}
    expected = {
        "presence": fluid_presence.evaluate_presence(header, {t: len(rows[t]) for t in fluid_presence.TABLES}),
        "numeric": fluid_numeric.evaluate_numeric(vid, "METRIC", rows),
        "curve_region": fluid_curves.evaluate_curves(vid, "METRIC", {t: rows[t] for t in fluid_curves.KEYS}),
        "depth_profile": fluid_depth.evaluate_depth_profiles(vid, "METRIC", {t: rows[t] for t in fluid_depth.TABLES}),
        "plausibility": fluid_plausibility.evaluate_plausibility(vid, "METRIC", {t: rows[t] for t in fluid_plausibility.TABLES}),
    }
    for family, results in expected.items():
        a = Counter((o.rule.rule_id, o.rule.version, o.applicability, o.result, o.reason) for o in results)
        b = Counter((o["rule_id"], o["rule_version"], o["applicability"], o["result"], o["reason"])
                    for o in records(d, family))
        assert a == b
    catalog = {rule["rule_id"]: rule for rule in d["rule_catalog"]}
    assert len(catalog) == 60 and len(d["rule_catalog"]) == 60
    assert {o["rule_id"] for o in d["outcomes"]} == set(catalog)
    anchors = {key(row["ref"]) for t in d["tables"] for row in t["rows"]}
    refs = list(references(d["outcomes"]))
    assert refs and set(refs) <= anchors
    for o in d["outcomes"]:
        rule = catalog[o["rule_id"]]
        assert (o["legacy_key"], o["legacy_severity"], o["rule_version"]) == (
            rule["legacy_key"], rule["legacy_severity"], rule["rule_version"])
    assert get(d, "fluid.curve.pvto.undersaturated_bo")["legacy_severity"] == "error"
    assert get(d, "fluid.curve.pvto.undersaturated_mu")["legacy_severity"] == "warning"
    assert get(d, "fluid.numeric.pvto.bo")["legacy_severity"] is None
    assert get(d, "fluid.table_presence.pvdo")["applicability"] == "not_applicable"
    assert get(d, "fluid.table_presence.pvdo")["evidence"]["row_count"] == 2
    assert get(d, "fluid.depth.rsvd_pbvd_exclusive")["result"] == "fail"
    assert get(d, "fluid.plausibility.pvtw.bw")["result"] == "fail"
    assert sum(d["counts"]["by_result"].values()) == len(d["outcomes"])
    assert sum(d["counts"]["by_applicability"].values()) == len(d["outcomes"])
    assert d["counts"]["outcome_instances"] == len(d["outcomes"])
    assert table(d, "pvtg")["rows"][0]["values"]["is_saturated"]["number"] == 1
    assert table(d, "pvto")["rows"][0]["values"]["rs"]["number"] == 20
    assert table(d, "pvtw")["rows"][0]["values"]["p_ref"]["number"] == 100
    assert json.loads(json.dumps(d, allow_nan=False)) == d
    assert read_fluid_qc_dataset(con, vid) == d


def test_fingerprint_recomputed_from_declared_typed_source_scope(connection):
    con = connection
    vid = version(con)
    populate(con, vid)
    d = read_fluid_qc_dataset(con, vid)
    h = con.execute("SELECT * FROM fluid_model_versions WHERE id=?", (vid,)).fetchone()
    typed = lambda v: {"kind": fluid_numeric.stored_value(v).kind, "value": fluid_numeric.stored_value(v).value}
    canonical = {"format": SOURCE_FORMAT, "header": {field: typed(h[field]) for field in FINGERPRINT_HEADER},
                 "tables": [{"table": t["table"], "rows": [
                     {col: {"kind": val["kind"], "value": val["value"]} for col, val in r["values"].items()}
                     for r in t["rows"]]} for t in d["tables"]]}
    raw = json.dumps(canonical, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    assert d["stored_source_fingerprint"]["sha256"] == hashlib.sha256(raw).hexdigest()
    # Lab bytes and metadata-only model name are not stored source identity.
    with_lab = read_fluid_qc_dataset(con, vid, lab_payload_bytes=payload(vid))
    assert with_lab["stored_source_fingerprint"] == d["stored_source_fingerprint"]
    con.execute("UPDATE fluid_models SET name='renamed' WHERE id=?", (h["fluid_model_id"],))
    renamed = read_fluid_qc_dataset(con, vid)
    assert renamed["revision"]["model_name"] == "renamed"
    assert renamed["stored_source_fingerprint"] == d["stored_source_fingerprint"]
    con.execute("UPDATE pvto SET bo=1.4 WHERE version_id=? AND is_saturated=0", (vid,))
    changed = read_fluid_qc_dataset(con, vid)
    assert changed["stored_source_fingerprint"] != d["stored_source_fingerprint"]


def test_fingerprint_order_independent_and_unit_specific_columns(connection):
    con = connection
    vid = version(con, unit="FIELD")
    # Insert rows in reverse and reinsert in forward order, same source content.
    for reg in (10, 2, 1):
        insert(con, vid, "density", pvtnum=reg, oil=53, water=64, gas=0.056)
    original = read_fluid_qc_dataset(con, vid, lab_payload_bytes=payload(vid))
    assert [r["values"]["pvtnum"]["number"] for r in table(original, "density")["rows"]] == [1, 2, 10]
    cols = {c["name"]: c for c in table(original, "density")["columns"]}
    assert cols["oil"]["unit"] == "lb/ft3" and cols["pvtnum"]["is_key"] is True
    assert original["laboratory_matching"]["unit_system"] == "METRIC"
    assert original["laboratory_matching"]["pressure_unit"] == "bar absolute"
    cce = original["laboratory_matching"]["series"][0]
    assert cce["state"] == "complete" and cce["statistics"]["matched_count"] == 1
    assert cce["model_observations"][1]["pressure_bar"] == 200
    assert original["laboratory_matching"]["artifact_trust"] == "caller_supplied_unverified"
    con.execute("DELETE FROM density WHERE version_id=?", (vid,))
    for reg in (1, 2, 10):
        insert(con, vid, "density", pvtnum=reg, oil=53, water=64, gas=0.056)
    assert read_fluid_qc_dataset(con, vid, lab_payload_bytes=payload(vid)) == original


def test_malformed_sqlite_cells_retained_and_all_refs_resolve(connection):
    con = connection
    vid = version(con)
    insert(con, vid, "pvto", pvtnum=1, rs="bad:rs", pressure=float("inf"), bo="bad:bo", mu_o=1, is_saturated=1)
    insert(con, vid, "density", pvtnum=1, oil=850, water=1020, gas=b"bad")
    insert(con, vid, "rsvd", eqlnum=1, depth=float("inf"), rs=120)
    d = read_fluid_qc_dataset(con, vid)
    assert json.dumps(d, allow_nan=False)
    pvto = table(d, "pvto")["rows"][0]
    assert pvto["values"]["rs"] == {"kind": "text", "value": "bad:rs", "number": None}
    assert pvto["values"]["pressure"] == {"kind": "real", "value": "inf", "number": None}
    assert table(d, "density")["rows"][0]["values"]["gas"] == {"kind": "blob", "value": "626164", "number": None}
    bo = get(d, "fluid.numeric.pvto.bo")
    assert bo["result"] == "fail" and bo["evidence"]["issues"][0]["row"] == pvto["ref"]
    assert bo["evidence"]["issues"][0]["column"] == "bo"
    curve = get(d, "fluid.curve.pvto.saturated_count")
    assert curve["result"] == "not_evaluated"
    assert any(i["observed"] == {"kind": "text", "value": "bad:rs"} for i in curve["evidence"]["invalid_inputs"])
    assert set(references(d["outcomes"])) <= {key(r["ref"]) for t in d["tables"] for r in t["rows"]}


def test_empty_source_no_invented_lab_results_and_bad_payload_refused(connection):
    con = connection
    vid = version(con)
    other = version(con, "other")
    d = read_fluid_qc_dataset(con, vid)
    assert all(t["row_count"] == 0 and t["rows"] == [] for t in d["tables"])
    assert get(d, "fluid.table_presence.pvto")["result"] == "fail"
    assert get(d, "fluid.numeric.pvto.rs")["result"] == "not_evaluated"
    assert d["laboratory_matching"]["source_state"] == "payload_unavailable"
    assert d["laboratory_matching"]["artifact_trust"] == "unavailable"
    assert all(s["state"] == "payload_unavailable" for s in d["laboratory_matching"]["series"])
    with pytest.raises(ValueError, match="version ID"):
        read_fluid_qc_dataset(con, vid, lab_payload_bytes=payload(other))
    assert not con.in_transaction
    with pytest.raises(ValueError):
        read_fluid_qc_dataset(con, vid, lab_payload_bytes=b"{}")
    assert not con.in_transaction


def test_read_transaction_ownership_and_source_query_failure(connection):
    con = connection
    vid = version(con)
    other = version(con, "other")
    con.execute("BEGIN")
    insert(con, vid, "pvtw", pvtnum=1, p_ref=100, bw=1, mu_w=0.4, cw=4e-5)
    assert table(read_fluid_qc_dataset(con, vid), "pvtw")["row_count"] == 1
    assert table(read_fluid_qc_dataset(con, other), "pvtw")["row_count"] == 0
    with pytest.raises(LookupError):
        read_fluid_qc_dataset(con, 999)
    with pytest.raises(ValueError):
        read_fluid_qc_dataset(con, vid, lab_payload_bytes=b"{}")
    assert con.in_transaction
    con.execute("ROLLBACK")
    assert table(read_fluid_qc_dataset(con, vid), "pvtw")["row_count"] == 0
    con.execute("DROP TABLE pbvd")
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        read_fluid_qc_dataset(con, vid)
    assert not con.in_transaction


def test_single_read_snapshot_despite_wal_writer(connection, cfg):
    con = connection
    con.execute("PRAGMA journal_mode=WAL")
    vid = version(con)
    populate(con, vid)
    before = read_fluid_qc_dataset(con, vid)
    writer = db.connect(cfg.database)
    reads = []
    wrote = []
    def concurrent(sql):
        if sql.startswith("SELECT ") and "WHERE version_id =" in sql:
            reads.append(sql)
            if " FROM pvto " in sql and not wrote:
                writer.execute("UPDATE pvtw SET bw=1.1 WHERE version_id=?", (vid,))
                writer.execute("UPDATE density SET gas=8 WHERE version_id=?", (vid,))
                wrote.append(True)
    con.set_trace_callback(concurrent)
    try:
        observed = read_fluid_qc_dataset(con, vid)
        assert wrote and observed == before
        assert len(reads) == 8
        assert all(sum(f" FROM {t} " in q for q in reads) == 1 for t in TABLES)
    finally:
        con.set_trace_callback(None)
        writer.close()
    after = read_fluid_qc_dataset(con, vid)
    assert get(after, "fluid.plausibility.pvtw.bw")["result"] == "pass"
    assert get(after, "fluid.plausibility.density.gas")["result"] == "fail"
    assert after["stored_source_fingerprint"] != before["stored_source_fingerprint"]


def test_malformed_phase_switch_evidence_is_serializable_and_changes_source_identity(connection):
    con = connection
    vid = version(con)
    populate(con, vid)
    before = read_fluid_qc_dataset(con, vid)
    con.execute("UPDATE fluid_model_versions SET has_disgas=? WHERE id=?", (float("inf"), vid))
    after = read_fluid_qc_dataset(con, vid)
    assert after["stored_source_fingerprint"] != before["stored_source_fingerprint"]
    assert after["revision"]["has_disgas"] == {"kind": "real", "value": "inf"}
    pvto = get(after, "fluid.table_presence.pvto")
    assert pvto["result"] == "not_evaluated" and pvto["reason"] == "invalid_phase_switch"
    assert pvto["evidence"]["has_disgas"] == {"kind": "real", "value": "inf"}
    assert pvto["evidence"]["legacy_required"] is True
    assert json.dumps(after, allow_nan=False)
