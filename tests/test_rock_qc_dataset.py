"""Versioned rock (SCAL) source dataset (#469): exact snapshot, legacy rule parity, row anchors, strict JSON."""
import hashlib
import json
import sqlite3
from collections import Counter

import pytest

from arsnt.core import db, models
from arsnt.validators import res as legacy
from arsnt.validators.rock_qc_dataset import (
    ALL_RULES, FINGERPRINT_HEADER, SCHEMA_NAME, SCHEMA_VERSION, SOURCE_FORMAT, TABLE_RULES, TABLES, read_rock_qc_dataset,
)

SWOF = [(0.2, 0.0, 1.0, 3.0), (0.5, 0.1, 0.4, 1.0), (0.8, 0.5, 0.0, 0.0)]
SGOF = [(0.0, 0.0, 1.0, 0.0), (0.3, 0.2, 0.3, 0.1), (0.8, 0.7, 0.0, 0.5)]
SWFN = [(0.2, 0.0, 2.0), (0.6, 0.3, 0.5), (1.0, 1.0, 0.0)]
SGFN = [(0.0, 0.0, 0.0), (0.4, 0.3, 0.2), (0.8, 0.9, 0.6)]
SOF3 = [(0.0, 0.0, 0.0), (0.4, 0.2, 0.1), (0.8, 1.0, 1.0)]
TABLE_PARITY_KEYS = {r.legacy_key for r in TABLE_RULES}
PRESENCE_KEYS = {"sat_family", "required"}


@pytest.fixture
def con(cfg):
    c = db.connect(cfg.database)
    try:
        yield c
    finally:
        c.close()


def version(con, name="R", unit="METRIC"):
    geo = models.create_version(con, "geo", f"G{name}", dict(
        unit_system=unit, grid_type="cartesian", nx=2, ny=2, nz=2, dx=100, dy=100, dz=10, tops=2600))["version_id"]
    return models.create_version(con, "res", name, dict(unit_system=unit, geo_version_id=geo))["version_id"]


def insert(con, vid, table, **values):
    row = {"version_id": vid, **values}
    con.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' for _ in row)})", tuple(row.values()))


def family1(con, vid, satnum=1, swof=SWOF, sgof=SGOF):
    for sw, krw, krow, pc in swof:
        insert(con, vid, "swof", satnum=satnum, sw=sw, krw=krw, krow=krow, pcow=pc)
    for sg, krg, krog, pc in sgof:
        insert(con, vid, "sgof", satnum=satnum, sg=sg, krg=krg, krog=krog, pcog=pc)


def family2(con, vid, satnum=1, swfn=SWFN, sgfn=SGFN, sof3=SOF3):
    for sw, krw, pc in swfn:
        insert(con, vid, "swfn", satnum=satnum, sw=sw, krw=krw, pcow=pc)
    for sg, krg, pc in sgfn:
        insert(con, vid, "sgfn", satnum=satnum, sg=sg, krg=krg, pcog=pc)
    for so, krow, krog in sof3:
        insert(con, vid, "sof3", satnum=satnum, so=so, krow=krow, krog=krog)


def rock(con, vid, region=1, p_ref=260.0, cr=4.5e-5):
    insert(con, vid, "rock", region=region, p_ref=p_ref, cr=cr)


def legacy_set(con, vid):
    out = Counter()
    for i in legacy.validate(con, vid):
        if i["rule"] in TABLE_PARITY_KEYS and "where" in i and " satnum " in i["where"]:
            out[(i["rule"], i["severity"], i["where"])] += 1
        elif i["rule"] in PRESENCE_KEYS and "where" not in i:
            out[(i["rule"], i["severity"], i["message"])] += 1
    return out


def dataset_set(ds):
    out = Counter()
    for o in ds["outcomes"]:
        if o["result"] != "fail":
            continue
        if o["family"] == "table":
            out[(o["legacy_key"], o["legacy_severity"], f"{o['scope']['table'].upper()} satnum "
                                                        f"{o['scope']['satnum']['value']}")] += 1
        elif o["family"] == "presence":
            out[(o["legacy_key"], o["legacy_severity"], o["evidence"]["legacy_message"])] += 1
    return out


def get(ds, rule_id, satnum=None):
    found = [o for o in ds["outcomes"] if o["rule_id"] == rule_id
             and (satnum is None or o["scope"].get("satnum", {}).get("value") == str(satnum))]
    assert len(found) == 1, (rule_id, found)
    return found[0]


def refs(value):
    if isinstance(value, dict):
        if set(value) == {"table", "key"}:
            yield value["table"], tuple((k["column"], k["kind"], k["value"]) for k in value["key"])
        for v in value.values():
            yield from refs(v)
    elif isinstance(value, list):
        for v in value:
            yield from refs(v)


# ------------------------------------------------------------------ envelope
def test_envelope_identity_units_and_strict_json(con):
    vid = version(con)
    family1(con, vid)
    rock(con, vid)
    ds = read_rock_qc_dataset(con, vid)
    json.dumps(ds, allow_nan=False)
    assert ds["schema"] == {"name": SCHEMA_NAME, "version": SCHEMA_VERSION}
    assert ds["revision"]["id"] == vid and ds["revision"]["unit_system"] == "METRIC"
    assert ds["revision"]["model_name"] == "R" and ds["revision"]["status"] == "draft"
    assert [t["table"] for t in ds["tables"]] == list(TABLES)
    assert ds["saturation_family"] == "SWOF"
    assert ds["engineering_eligibility"] == "not_evaluated"
    assert [r["rule_id"] for r in ds["rule_catalog"]] == [r.rule_id for r in ALL_RULES]
    assert len({r.rule_id for r in ALL_RULES}) == len(ALL_RULES)
    swof = next(t for t in ds["tables"] if t["table"] == "swof")
    units = {c["name"]: c["unit"] for c in swof["columns"]}
    assert units == {"version_id": None, "satnum": None, "sw": "fraction", "krw": "dimensionless",
                     "krow": "dimensionless", "pcow": "bar"}
    assert swof["row_count"] == 3 and [r["values"]["sw"]["number"] for r in swof["rows"]] == [0.2, 0.5, 0.8]
    assert ds["counts"]["outcome_instances"] == len(ds["outcomes"])
    assert sum(ds["counts"]["by_result"].values()) == len(ds["outcomes"])
    assert get(ds, "rock.presence.saturation_functions")["result"] == "pass"
    assert get(ds, "rock.presence.family2_swfn")["applicability"] == "not_applicable"
    assert get(ds, "rock.numeric.swfn.sw")["result"] == "not_evaluated"     # empty table: unknown, never a pass


def test_field_units_label_stored_values_without_conversion(con):
    vid = version(con, unit="FIELD")
    family1(con, vid)
    rock(con, vid, p_ref=3800.0, cr=3e-6)
    ds = read_rock_qc_dataset(con, vid)
    cat = {r["rule_id"]: r["definition"] for r in ds["rule_catalog"]}
    assert cat["rock.numeric.swof.pcow"]["unit"] == "psi"
    assert cat["rock.numeric.rock.p_ref"]["unit"] == "psia" and cat["rock.numeric.rock.cr"]["unit"] == "1/psi"
    rock_rows = next(t for t in ds["tables"] if t["table"] == "rock")["rows"]
    assert rock_rows[0]["values"]["p_ref"]["number"] == 3800.0


def test_a_missing_registered_array_is_unavailable_not_a_default(con, tmp_path):
    vid = version(con)
    family1(con, vid)
    rock(con, vid)
    con.execute("INSERT INTO files(id, path, sha256, kind, size_bytes) VALUES (77, ?, ?, 'property', 12)",
                (str(tmp_path / "missing_satnum.bin"), "ab" * 32))
    con.execute("INSERT INTO res_properties(version_id, keyword, file_id, min_value, max_value) "
                "VALUES (?, 'SATNUM', 77, 1, 2)", (vid,))
    ds = read_rock_qc_dataset(con, vid)       # the registered file does not exist
    sat, rocknum = ds["region_sources"]
    assert sat["array"] == {"state": "unavailable", "reason": "file_missing", "read_size_bytes": None}
    assert get(ds, "rock.region.satnum.array_read")["result"] == "fail"
    cover = get(ds, "rock.region.satnum.tables_cover.swof")
    assert (cover["result"], cover["reason"]) == ("not_evaluated", "array_unavailable")   # never "1 region"
    assert sat["keyword"] == "SATNUM" and sat["source"] == "file" and sat["file_id"] == 77
    assert sat["registered_sha256"] == "ab" * 32 and sat["values_read"] is False
    assert sat["recorded_max"] == {"kind": "real", "value": "2.0"}
    assert rocknum == {"keyword": "ROCKNUM", "source": "absent", "const_value": None, "file_id": None,
                       "file_kind": None, "registered_sha256": None, "registered_size_bytes": None,
                       "recorded_min": None, "recorded_max": None, "values_read": False,
                       "array": {"state": "not_applicable", "reason": "absent_source_default_1",
                                 "read_size_bytes": None}, "distinct_values": None}


# ------------------------------------------------------------------ legacy parity
def _mutated(rows, i, j, value):
    rows = [list(r) for r in rows]
    rows[i][j] = value
    return [tuple(r) for r in rows]


CASES = [
    ("valid", lambda c, v: (family1(c, v), family1(c, v, satnum=2))),
    ("swof_krw_first", lambda c, v: family1(c, v, swof=_mutated(SWOF, 0, 1, 0.05))),
    ("swof_krw_falls", lambda c, v: family1(c, v, swof=_mutated(SWOF, 2, 1, 0.05))),
    ("swof_krow_rises", lambda c, v: family1(c, v, swof=_mutated(SWOF, 0, 2, 0.3))),
    ("swof_krow_last", lambda c, v: family1(c, v, swof=_mutated(SWOF, 2, 2, 0.01))),
    ("swof_pc_rises", lambda c, v: family1(c, v, swof=_mutated(SWOF, 2, 3, 2.0))),
    ("swof_one_row", lambda c, v: family1(c, v, swof=SWOF[:1])),
    ("sgof_start", lambda c, v: family1(c, v, sgof=_mutated(SGOF, 0, 0, 0.05))),
    ("sgof_krg_first", lambda c, v: family1(c, v, sgof=_mutated(SGOF, 0, 1, 0.1))),
    ("sgof_krg_falls", lambda c, v: family1(c, v, sgof=_mutated(SGOF, 2, 1, 0.1))),
    ("sgof_krog_rises", lambda c, v: family1(c, v, sgof=_mutated(SGOF, 0, 2, 0.2))),
    ("sgof_krog_last", lambda c, v: family1(c, v, sgof=_mutated(SGOF, 2, 2, 0.2))),
    ("sgof_kro_connate", lambda c, v: family1(c, v, sgof=_mutated(SGOF, 0, 2, 0.9))),
    ("sgof_kro_connate_tolerance", lambda c, v: family1(c, v, sgof=_mutated(SGOF, 0, 2, 1.0 - 1e-7))),
    ("sgof_one_row", lambda c, v: family1(c, v, sgof=SGOF[:1])),
    ("sgof_without_swof_region", lambda c, v: (family1(c, v), family1(c, v, satnum=2, swof=[]))),
    ("sgof_only", lambda c, v: family1(c, v, swof=[])),
    ("none", lambda c, v: None),
    ("f2_valid", lambda c, v: family2(c, v)),
    ("f2_swfn_krw_first", lambda c, v: family2(c, v, swfn=_mutated(SWFN, 0, 1, 0.1))),
    ("f2_swfn_krw_falls", lambda c, v: family2(c, v, swfn=_mutated(SWFN, 2, 1, 0.2))),
    ("f2_swfn_pc_rises", lambda c, v: family2(c, v, swfn=_mutated(SWFN, 1, 2, 3.0))),
    ("f2_sgfn_krg_first", lambda c, v: family2(c, v, sgfn=_mutated(SGFN, 0, 1, 0.1))),
    ("f2_sgfn_krg_falls", lambda c, v: family2(c, v, sgfn=_mutated(SGFN, 2, 1, 0.2))),
    ("f2_sgfn_pc_falls", lambda c, v: family2(c, v, sgfn=_mutated(SGFN, 2, 2, 0.1))),
    ("f2_sof3_krow_first", lambda c, v: family2(c, v, sof3=_mutated(SOF3, 0, 1, 0.1))),
    ("f2_sof3_krog_falls", lambda c, v: family2(c, v, sof3=_mutated(SOF3, 2, 2, 0.05))),
    ("f2_sof3_last_differs", lambda c, v: family2(c, v, sof3=_mutated(SOF3, 2, 2, 0.9))),
    ("f2_no_sof3", lambda c, v: family2(c, v, sof3=[])),
    ("f2_no_swfn", lambda c, v: family2(c, v, swfn=[])),
    ("f2_sgfn_only", lambda c, v: family2(c, v, swfn=[], sof3=[])),
    ("f2_one_row", lambda c, v: family2(c, v, sof3=SOF3[:1])),
    ("mixed", lambda c, v: (family1(c, v), family2(c, v, sof3=_mutated(SOF3, 2, 2, 0.05)))),
    ("negative_pc_allowed", lambda c, v: family1(c, v, swof=[(r[0], r[1], r[2], r[3] - 5) for r in SWOF])),
]


NO_FINDING = {"valid", "sgof_kro_connate_tolerance", "sgof_without_swof_region", "f2_valid", "negative_pc_allowed"}


@pytest.mark.parametrize("name,fill", CASES, ids=[c[0] for c in CASES])
@pytest.mark.parametrize("with_rock", [True, False])
def test_fail_outcomes_match_the_legacy_validator(con, name, fill, with_rock):
    vid = version(con, name)
    fill(con, vid)
    if with_rock:
        rock(con, vid)
    before = legacy.validate(con, vid)
    ds = read_rock_qc_dataset(con, vid)
    expected = legacy_set(con, vid)
    assert dataset_set(ds) == expected
    assert bool(expected) == (name not in NO_FINDING or not with_rock)
    assert legacy.validate(con, vid) == before                # unchanged production check
    # every fail is a real comparison, never an absent-data default
    for o in ds["outcomes"]:
        assert o["result"] in ("pass", "fail", "not_applicable", "not_evaluated")
        if o["result"] == "not_evaluated":
            assert o["applicability"] in ("unknown", "applicable") and o["reason"]
        if o["result"] == "not_applicable":
            assert o["applicability"] == "not_applicable" and o["reason"]


def test_mixed_family_does_not_evaluate_family2_table_rules(con):
    vid = version(con)
    family1(con, vid)
    family2(con, vid, sof3=_mutated(SOF3, 2, 2, 0.05))
    ds = read_rock_qc_dataset(con, vid)
    assert ds["saturation_family"] == "mixed"
    assert get(ds, "rock.presence.single_saturation_family")["result"] == "fail"
    o = get(ds, "rock.table.sof3.krog_nondecreasing", 1)
    assert (o["applicability"], o["result"], o["reason"]) == ("unknown", "not_evaluated", "mixed_saturation_family")
    assert get(ds, "rock.presence.saturation_functions")["reason"] == "mixed_saturation_family"


def test_violation_evidence_points_at_exact_rows(con):
    vid = version(con)
    family1(con, vid, swof=_mutated(SWOF, 2, 1, 0.05), sgof=_mutated(SGOF, 0, 2, 0.9))
    ds = read_rock_qc_dataset(con, vid)
    o = get(ds, "rock.table.swof.krw_nondecreasing", 1)
    assert o["result"] == "fail" and o["legacy_severity"] == "error"
    (pair,) = o["evidence"]["violations"]
    assert pair["values"] == [0.1, 0.05]
    assert [k["value"] for k in pair["upper"]["key"]] == [str(vid), "1", "0.8"]
    kro = get(ds, "rock.table.sgof.kro_connate_swof", 1)
    assert kro["result"] == "fail" and kro["legacy_severity"] == "warning"
    assert kro["evidence"]["swof_krow"] == 1.0 and kro["evidence"]["sgof_krog"] == 0.9
    assert kro["evidence"]["tolerance"] == 1e-6
    assert kro["evidence"]["absolute_difference"] == pytest.approx(0.1)


def test_every_reference_resolves_to_one_source_row(con):
    vid = version(con)
    family1(con, vid, swof=_mutated(SWOF, 2, 1, 0.05))
    family1(con, vid, satnum=3)
    rock(con, vid)
    rock(con, vid, region=2, cr=6e-5)
    ds = read_rock_qc_dataset(con, vid)
    source = Counter((t["table"], tuple((k["column"], k["kind"], k["value"]) for k in r["ref"]["key"]))
                     for t in ds["tables"] for r in t["rows"])
    assert all(n == 1 for n in source.values())
    used = set(refs(ds["outcomes"]))
    assert used and used <= set(source)


# ------------------------------------------------------------------ invalid values
def test_invalid_stored_values_are_reported_not_crashed_or_passed(con):
    vid = version(con)
    family1(con, vid)
    family1(con, vid, satnum=2)
    rock(con, vid)
    # SQLite admits these despite the CHECKs: no sign CHECK on Pc, Infinity > 0, text > number.
    con.execute("UPDATE swof SET pcow = 'abc' WHERE version_id = ? AND satnum = 1 AND sw = 0.5", (vid,))
    con.execute("UPDATE sgof SET pcog = ? WHERE version_id = ? AND satnum = 2 AND sg = 0.3", (b"\x01", vid))
    con.execute("UPDATE rock SET p_ref = ?, cr = 'x' WHERE version_id = ?", (float("inf"), vid))
    insert(con, vid, "swof", satnum="a", sw=0.3, krw=0.0, krow=1.0, pcow=0.0)
    with pytest.raises(TypeError):     # the legacy validator cannot compare a text Pc
        legacy.validate(con, vid)
    ds = read_rock_qc_dataset(con, vid)
    json.dumps(ds, allow_nan=False)
    pc = get(ds, "rock.numeric.swof.pcow")
    assert pc["result"] == "fail" and pc["evidence"]["nonnumeric_count"] == 1
    assert pc["evidence"]["issues"][0]["observed"] == {"kind": "text", "value": "abc"}
    assert get(ds, "rock.numeric.sgof.pcog")["evidence"]["issues"][0]["observed"] == {"kind": "blob", "value": "01"}
    p_ref = get(ds, "rock.numeric.rock.p_ref")
    assert p_ref["evidence"]["issues"][0]["observed"] == {"kind": "real", "value": "inf"}
    assert p_ref["evidence"]["nonfinite_count"] == 1
    assert get(ds, "rock.numeric.rock.cr")["evidence"]["nonnumeric_count"] == 1
    trend = get(ds, "rock.table.swof.pcow_nonincreasing", 1)
    assert (trend["result"], trend["reason"]) == ("not_evaluated", "invalid_input")
    assert trend["evidence"]["invalid_cells"][0]["column"] == "pcow"
    assert get(ds, "rock.table.swof.krw_nondecreasing", 1)["result"] == "pass"   # unaffected columns still checked
    assert get(ds, "rock.table.sgof.kro_connate_swof", 2)["result"] == "pass"
    key = get(ds, "rock.region_key.swof.satnum")
    assert key["result"] == "fail" and key["evidence"]["issues"][0]["observed"] == {"kind": "text", "value": "a"}
    bad = [o for o in ds["outcomes"] if o["scope"].get("satnum") == {"kind": "text", "value": "a"}]
    assert bad and all(o["reason"] == "invalid_region_key" and o["result"] == "not_evaluated" for o in bad)
    rock_table = next(t for t in ds["tables"] if t["table"] == "rock")
    assert rock_table["rows"][0]["values"]["p_ref"] == {"kind": "real", "value": "inf", "number": None}


def test_noninteger_region_key_is_invalid(con):
    vid = version(con)
    family1(con, vid)
    insert(con, vid, "rock", region=1.5, p_ref=260.0, cr=4e-5)
    o = get(read_rock_qc_dataset(con, vid), "rock.region_key.rock.region")
    assert o["result"] == "fail" and o["evidence"]["issues"][0]["reason"] == "not_integer"


# ------------------------------------------------------------------ fingerprint and snapshot
def _recompute(ds, con, vid):
    h = dict(con.execute("SELECT * FROM res_model_versions WHERE id = ?", (vid,)).fetchone())
    from arsnt.validators.rock_qc_dataset import _typed
    canonical = {
        "format": SOURCE_FORMAT,
        "header": {f: _typed(h[f]) for f in FINGERPRINT_HEADER},
        "regions": [{k: r[k] for k in ("keyword", "source", "const_value", "file_id", "registered_sha256")}
                    for r in ds["region_sources"]],
        "tables": [{"table": t["table"], "rows": [{k: {"kind": v["kind"], "value": v["value"]}
                                                    for k, v in r["values"].items()} for r in t["rows"]]}
                   for t in ds["tables"]],
    }
    text = json.dumps(canonical, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


def test_fingerprint_recomputes_and_tracks_source_not_metadata(con):
    vid = version(con)
    family1(con, vid)
    rock(con, vid)
    first = read_rock_qc_dataset(con, vid)
    fp = first["stored_source_fingerprint"]
    assert fp["format"] == SOURCE_FORMAT and fp["algorithm"] == "sha256"
    assert fp["sha256"] == _recompute(first, con, vid)
    assert read_rock_qc_dataset(con, vid)["stored_source_fingerprint"] == fp
    con.execute("UPDATE res_models SET name = 'renamed'")
    con.execute("UPDATE res_model_versions SET user_description = 'note' WHERE id = ?", (vid,))
    assert read_rock_qc_dataset(con, vid)["stored_source_fingerprint"] == fp
    con.execute("UPDATE swof SET pcow = 2.5 WHERE version_id = ? AND sw = 0.5", (vid,))
    changed = read_rock_qc_dataset(con, vid)["stored_source_fingerprint"]
    assert changed != fp
    con.execute("INSERT INTO res_properties(version_id, keyword, const_value) VALUES (?, 'ROCKNUM', 1)", (vid,))
    assert read_rock_qc_dataset(con, vid)["stored_source_fingerprint"] != changed


def test_unknown_version_and_caller_transaction(con):
    with pytest.raises(LookupError):
        read_rock_qc_dataset(con, 9999)
    with pytest.raises(ValueError):
        read_rock_qc_dataset(con, 0)
    vid = version(con)
    con.execute("BEGIN")
    family1(con, vid)                                    # uncommitted draft rows are visible to the caller
    ds = read_rock_qc_dataset(con, vid)
    assert con.in_transaction
    assert next(t for t in ds["tables"] if t["table"] == "swof")["row_count"] == 3
    con.execute("ROLLBACK")
    assert not con.in_transaction


def test_concurrent_writer_cannot_mix_the_snapshot(cfg, con):
    vid = version(con)
    family1(con, vid)
    rock(con, vid)
    reader = db.connect(cfg.database)
    writer = sqlite3.connect(cfg.database, timeout=0.1)
    try:
        reader.execute("BEGIN")
        assert reader.execute("SELECT count(*) FROM swof WHERE version_id = ?", (vid,)).fetchone()[0] == 3
        writer.execute("INSERT INTO swof(version_id, satnum, sw, krw, krow, pcow) VALUES (?, 2, 0.2, 0, 1, 0)", (vid,))
        writer.execute("INSERT INTO rock(version_id, region, p_ref, cr) VALUES (?, 2, 300, 1e-5)", (vid,))
        writer.commit()
        ds = read_rock_qc_dataset(reader, vid)           # inside the reader's snapshot: neither new row
        counts = {t["table"]: t["row_count"] for t in ds["tables"]}
        assert counts["swof"] == 3 and counts["rock"] == 1
        reader.execute("COMMIT")
        counts = {t["table"]: t["row_count"] for t in read_rock_qc_dataset(reader, vid)["tables"]}
        assert counts["swof"] == 4 and counts["rock"] == 2
    finally:
        reader.close()
        writer.close()
