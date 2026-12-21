"""Rock QC dataset (#471): SATNUM/ROCKNUM arrays and coverage against validators.res, notebook diagnostics against
res_qc_lib, verified array reads."""
import json
import os
from collections import Counter

import pandas as pd
import pytest

from arsnt.core import db, files, models
from arsnt.core.satfun import family as sat_family, swof_sgof
from arsnt.notebooks import res_qc_lib as nb
from arsnt.validators import res as legacy
from arsnt.validators.rock_qc_dataset import read_rock_qc_dataset

NCELL = 8   # 2 x 2 x 2
SWOF = [(0.2, 0.0, 1.0, 3.0), (0.5, 0.1, 0.4, 1.0), (0.8, 0.5, 0.0, 0.0)]
SGOF = [(0.0, 0.0, 1.0, 0.0), (0.3, 0.2, 0.3, 0.1), (0.8, 0.7, 0.0, 0.5)]
SWFN = [(0.2, 0.0, 2.0), (0.6, 0.3, 0.5), (1.0, 1.0, 0.0)]
SGFN = [(0.0, 0.0, 0.0), (0.4, 0.3, 0.2), (0.8, 0.9, 0.6)]
SOF3 = [(0.0, 0.0, 0.0), (0.4, 0.2, 0.1), (0.8, 1.0, 1.0)]
REGION_KEYS = {"array_read", "array_length", "range", "regions"}


@pytest.fixture
def con(cfg):
    c = db.connect(cfg.database)
    try:
        yield c
    finally:
        c.close()


def version(con, name, unit="METRIC"):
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


def family2(con, vid, satnum=1):
    for sw, krw, pc in SWFN:
        insert(con, vid, "swfn", satnum=satnum, sw=sw, krw=krw, pcow=pc)
    for sg, krg, pc in SGFN:
        insert(con, vid, "sgfn", satnum=satnum, sg=sg, krg=krg, pcog=pc)
    for so, krow, krog in SOF3:
        insert(con, vid, "sof3", satnum=satnum, so=so, krow=krow, krog=krog)


def rock(con, vid, region=1, cr=4.5e-5, p_ref=260.0):
    insert(con, vid, "rock", region=region, p_ref=p_ref, cr=cr)


def array(con, vid, tmp_path, kw, text):
    path = tmp_path / f"{kw}_{vid}.INC"
    path.write_text(text)
    fid = files.register_file(con, path, "property")
    insert(con, vid, "res_properties", keyword=kw, file_id=fid)
    return path


def constant(con, vid, kw, value):
    insert(con, vid, "res_properties", keyword=kw, const_value=value)


def get(ds, rule_id, **scope):
    found = [o for o in ds["outcomes"] if o["rule_id"] == rule_id
             and all(o["scope"].get(k) == v for k, v in scope.items())]
    assert len(found) == 1, (rule_id, found)
    return found[0]


def region_legacy(con, vid, with_messages=True):
    out = Counter()
    for i in legacy.validate(con, vid):
        m = i["message"]
        if i["rule"] not in REGION_KEYS or "EQLNUM" in m or "contacts" in m:
            continue
        if i["rule"] == "array_read":      # the exception text differs; the finding is the same
            out[(i["rule"], i["severity"], m.split(":")[0])] += 1
        else:
            out[(i["rule"], i["severity"], m if with_messages else None)] += 1
    return out


def region_dataset(ds, with_messages=True):
    out = Counter()
    for o in ds["outcomes"]:
        if o["family"] == "region" and o["result"] == "fail":
            m = o["evidence"]["legacy_message"]
            out[(o["legacy_key"], o["legacy_severity"], m if with_messages else None)] += 1
    return out


# ------------------------------------------------------------------ region arrays: parity with validators.res
CASES = [
    # name, SATNUM text/constant, ROCKNUM text/constant, saturation regions in the tables
    ("absent", None, None, (1,)),
    ("file_two_regions", "SATNUM\n 4*1 4*2 /\n", None, (1, 2)),
    ("missing_tables", "SATNUM\n 4*1 4*2 /\n", None, (1,)),
    ("unused_tables", "SATNUM\n 8*1 /\n", None, (1, 2)),
    ("wrong_length", "SATNUM\n 7*1 /\n", None, (1,)),
    ("gaps", "SATNUM\n 4*1 4*3 /\n", None, (1, 2, 3)),
    ("constant_two", 2.0, None, (1,)),
    ("constant_one", 1.0, 1.0, (1,)),
    ("rocknum_file", None, "ROCKNUM\n 2*1 6*2 /\n", (1,)),
    ("rocknum_gaps", None, "ROCKNUM\n 2*1 6*3 /\n", (1,)),
    ("rocknum_wrong_length", None, "ROCKNUM\n 9*1 /\n", (1,)),
    ("family2_missing", "SATNUM\n 4*1 4*2 /\n", None, "f2:1"),
]


@pytest.mark.parametrize("name,satnum,rocknum,regions", CASES, ids=[c[0] for c in CASES])
def test_region_outcomes_match_the_validator(con, tmp_path, name, satnum, rocknum, regions):
    vid = version(con, name)
    if regions == "f2:1":
        family2(con, vid)
    else:
        for s in regions:
            family1(con, vid, satnum=s)
    rock(con, vid)
    for kw, v in (("SATNUM", satnum), ("ROCKNUM", rocknum)):
        if isinstance(v, str):
            array(con, vid, tmp_path, kw, v)
        elif v is not None:
            constant(con, vid, kw, v)
    before = legacy.validate(con, vid)
    ds = read_rock_qc_dataset(con, vid)
    json.dumps(ds, allow_nan=False)
    assert region_dataset(ds) == region_legacy(con, vid)
    assert legacy.validate(con, vid) == before
    expected_findings = name not in ("absent", "file_two_regions", "constant_one", "rocknum_file")
    assert bool(region_dataset(ds)) == expected_findings


def test_values_and_coverage_evidence(con, tmp_path):
    vid = version(con, "E")
    for s in (1, 2):
        family1(con, vid, satnum=s)
    rock(con, vid)
    rock(con, vid, region=2)
    array(con, vid, tmp_path, "SATNUM", "SATNUM\n-- comment\n 4*1 4*2 /\n")
    array(con, vid, tmp_path, "ROCKNUM", "ROCKNUM\n 2*1 6*2 /\n")
    ds = read_rock_qc_dataset(con, vid)
    sat, rocknum = ds["region_sources"]
    assert sat["values_read"] is True and sat["array"]["state"] == "verified"
    assert sat["array"]["reason"] == "registered_bytes_match"
    assert sat["distinct_values"] == [{"value": {"kind": "real", "value": "1.0"}, "cells": 4},
                                      {"value": {"kind": "real", "value": "2.0"}, "cells": 4}]
    cover = get(ds, "rock.region.satnum.tables_cover.swof", table="swof")
    assert cover["result"] == "pass"
    assert cover["evidence"]["max_satnum"] == 2 and cover["evidence"]["satnum_basis"] == "file_source"
    assert get(ds, "rock.region.satnum.tables_cover.swfn", table="swfn")["reason"] == "table_empty"
    ev = ds["rocknum_rock_evidence"]
    assert ev["rule"] is None and ev["rock_regions"] == [{"kind": "integer", "value": "1"},
                                                         {"kind": "integer", "value": "2"}]
    assert [d["cells"] for d in ev["rocknum_values"]] == [2, 6]
    assert not any(o["rule_id"].startswith("rock.region.rocknum.rock") for o in ds["outcomes"])
    assert "rocknum_rock_correspondence_has_no_rule" in ds["scope_gaps"]


def test_a_constant_covers_every_cell(con):
    vid = version(con, "C")
    family1(con, vid)
    rock(con, vid)
    constant(con, vid, "SATNUM", 1.0)
    ds = read_rock_qc_dataset(con, vid)
    sat = ds["region_sources"][0]
    assert sat["source"] == "constant" and sat["array"]["state"] == "not_applicable"
    assert sat["distinct_values"] == [{"value": {"kind": "real", "value": "1.0"}, "cells": NCELL}]
    assert get(ds, "rock.region.satnum.array_length")["result"] == "not_applicable"


# ------------------------------------------------------------------ verified reads: stricter than the validator
def test_changed_bytes_are_refused_and_nothing_is_inferred(con, tmp_path):
    vid = version(con, "H")
    family1(con, vid)
    family1(con, vid, satnum=2)
    rock(con, vid)
    path = array(con, vid, tmp_path, "SATNUM", "SATNUM\n 4*1 4*2 /\n")
    path.write_text("SATNUM\n 4*1 4*1 /\n")          # same size, other content
    ds = read_rock_qc_dataset(con, vid)
    sat = ds["region_sources"][0]
    assert sat["array"]["state"] == "refused" and sat["array"]["reason"] == "hash_mismatch"
    assert sat["values_read"] is False and sat["distinct_values"] is None
    read = get(ds, "rock.region.satnum.array_read")
    assert (read["result"], read["reason"]) == ("not_evaluated", "hash_mismatch")
    for t in ("swof", "sgof"):
        o = get(ds, f"rock.region.satnum.tables_cover.{t}", table=t)
        assert (o["result"], o["reason"]) == ("not_evaluated", "array_not_verified")
    # the validator reads the changed file as it is and warns about the now unused tables
    assert any(i["rule"] == "regions" and "not used by SATNUM" in i["message"] for i in legacy.validate(con, vid))
    path.write_text("SATNUM\n 4*1 4*2 /\n 1 /\n")     # other size
    assert read_rock_qc_dataset(con, vid)["region_sources"][0]["array"]["reason"] == "size_mismatch"


def test_symlink_unparseable_and_registration(con, tmp_path):
    vid = version(con, "S")
    family1(con, vid)
    rock(con, vid)
    path = array(con, vid, tmp_path, "SATNUM", "SATNUM\n 8*1 /\n")
    real = tmp_path / "real.INC"
    os.replace(path, real)
    os.symlink(real, path)
    assert read_rock_qc_dataset(con, vid)["region_sources"][0]["array"]["reason"] == "symlink"

    vid2 = version(con, "U")
    family1(con, vid2)
    rock(con, vid2)
    array(con, vid2, tmp_path, "SATNUM", "SATNUM\n 1 2.2.2 /\n")
    ds = read_rock_qc_dataset(con, vid2)
    assert ds["region_sources"][0]["array"] == {"state": "unavailable", "reason": "unparseable",
                                                "read_size_bytes": len("SATNUM\n 1 2.2.2 /\n")}
    assert get(ds, "rock.region.satnum.array_read")["result"] == "fail"
    assert region_dataset(ds) == region_legacy(con, vid2)       # the validator: "cannot read SATNUM"

    vid3 = version(con, "K")
    family1(con, vid3)
    rock(con, vid3)
    p = tmp_path / "grid.bin"
    p.write_text("SATNUM\n 8*1 /\n")
    fid = files.register_file(con, p, "grid")
    insert(con, vid3, "res_properties", keyword="SATNUM", file_id=fid)
    assert read_rock_qc_dataset(con, vid3)["region_sources"][0]["array"]["reason"] == "invalid_registration"


# ------------------------------------------------------------------ notebook diagnostics: parity with res_qc_lib
def notebook_findings(con, vid):
    """scal_checks and rock_checks on the data res_qc_lib.load would hold (no payload or static view needed)."""
    h = dict(con.execute("SELECT * FROM res_model_versions WHERE id = ?", (vid,)).fetchone())
    t = {k: [dict(r) for r in con.execute(f"SELECT * FROM {k} WHERE version_id = ? ORDER BY {o}", (vid,))]
         for k, o in (("swof", "satnum, sw"), ("sgof", "satnum, sg"), ("swfn", "satnum, sw"),
                      ("sgfn", "satnum, sg"), ("sof3", "satnum, so"), ("rock", "region"))}
    assert sat_family(t) in ("SWOF", "SWFN")
    sw, sg = swof_sgof(t)
    data = {"swof": pd.DataFrame(sw), "sgof": pd.DataFrame(sg), "tables": {"rock": t["rock"]},
            "unit_system": h["unit_system"]}
    return {(f["check"]): f["status"] for f in nb.scal_checks(data) + nb.rock_checks(data)}


LABELS = {"rock.notebook.scal.mobile_oil_window": "mobile oil window",
          "rock.notebook.scal.kro_connate": "kro at connate water, SWOF and SGOF",
          "rock.notebook.scal.sgof_within_room": "SGOF ends within 1 - Swc",
          "rock.notebook.scal.pcow_trend": "Pcow does not rise with Sw"}


def dataset_findings(ds):
    """The notebook lists a SATNUM's SGOF checks as n/a only when another SATNUM has SGOF (#473)."""
    out = {}
    any_sgof = any(o["rule_id"] == "rock.notebook.scal.kro_connate" and o["result"] != "not_applicable"
                   for o in ds["outcomes"])
    for o in ds["outcomes"]:
        if o["family"] != "notebook" or o["result"] == "not_evaluated":
            continue
        if o["result"] == "not_applicable":
            if any_sgof and o["reason"] == "no_sgof_table_for_satnum":
                out[f"SATNUM {o['scope']['satnum']['value']}: {LABELS[o['rule_id']]}"] = "n/a"
            continue
        status = o["evidence"]["legacy_status"] or "pass"
        if o["rule_id"] == "rock.notebook.scal.swof_present":
            if o["result"] == "fail":
                out["SWOF present"] = status
        elif o["rule_id"] == "rock.notebook.rock.cr_range":
            out[f"region {o['scope']['region']['value']}: compressibility in the usual range"] = status
        else:
            out[f"SATNUM {o['scope']['satnum']['value']}: {LABELS[o['rule_id']]}"] = status
    return out


NB_CASES = [
    ("valid", "METRIC", lambda c, v: family1(c, v), 4.5e-5),
    ("two_regions", "METRIC", lambda c, v: (family1(c, v), family1(c, v, satnum=2)), 4.5e-5),
    ("low_mobile", "METRIC", lambda c, v: family1(c, v, swof=[(0.5, 0, 1, 0), (0.6, 0.2, 0, 0), (0.9, 0.5, 0, 0)]),
     4.5e-5),
    ("mobile_boundary", "METRIC", lambda c, v: family1(c, v, swof=[(0.2, 0, 1, 0), (0.4, 0.2, 0, 0)]), 4.5e-5),
    ("kro_differs", "METRIC", lambda c, v: family1(c, v, sgof=[(0, 0, 0.9, 0), (0.8, 0.7, 0, 0)]), 4.5e-5),
    ("sgof_beyond_room", "METRIC", lambda c, v: family1(c, v, sgof=[(0, 0, 1, 0), (0.9, 0.7, 0, 0)]), 4.5e-5),
    ("pcow_rises", "METRIC", lambda c, v: family1(c, v, swof=[(0.2, 0, 1, 1), (0.8, 0.5, 0, 2)]), 4.5e-5),
    ("swof_only", "METRIC", lambda c, v: family1(c, v, sgof=[]), 4.5e-5),
    ("satnum_without_sgof", "METRIC", lambda c, v: (family1(c, v), family1(c, v, satnum=2, sgof=[])), 4.5e-5),
    ("no_saturation_functions", "METRIC", lambda c, v: None, 4.5e-5),
    ("family2", "METRIC", lambda c, v: family2(c, v), 4.5e-5),
    ("cr_low_metric", "METRIC", lambda c, v: family1(c, v), 1e-7),
    ("cr_high_metric", "METRIC", lambda c, v: family1(c, v), 2e-3),
    ("cr_at_low_metric", "METRIC", lambda c, v: family1(c, v), 1e-6),
    ("cr_at_high_metric", "METRIC", lambda c, v: family1(c, v), 1e-3),
    ("cr_field_in", "FIELD", lambda c, v: family1(c, v), 3e-6),
    ("cr_field_out", "FIELD", lambda c, v: family1(c, v), 4.5e-5 * 10),
]


@pytest.mark.parametrize("name,unit,fill,cr", NB_CASES, ids=[c[0] for c in NB_CASES])
def test_notebook_diagnostics_match_res_qc_lib(con, name, unit, fill, cr):
    vid = version(con, name, unit)
    fill(con, vid)
    rock(con, vid, cr=cr)
    ds = read_rock_qc_dataset(con, vid)
    json.dumps(ds, allow_nan=False)
    assert dataset_findings(ds) == notebook_findings(con, vid)


def test_end_points_are_the_notebook_s_and_labelled_derived(con):
    vid = version(con, "EP")
    family2(con, vid)
    rock(con, vid)
    ds = read_rock_qc_dataset(con, vid)
    (ep,) = ds["derived_end_points"]
    assert ep["basis"].startswith("SWFN/SGFN with krow/krog interpolated from SOF3")
    assert ep["derived_by"].endswith("res_qc_lib.py::end_points")
    t = {k: [dict(r) for r in con.execute(f"SELECT * FROM {k} WHERE version_id = ?", (vid,))]
         for k in ("swfn", "sgfn", "sof3")}
    sw, sg = swof_sgof(t)
    want = nb.end_points({"swof": pd.DataFrame(sw), "sgof": pd.DataFrame(sg)}).to_dict("records")[0]
    for k, v in ep["values"].items():
        assert v == pytest.approx(want[k]) if v is not None else want.get(k) is None
    assert {r["table"] for r in ep["source_rows"]} == {"swfn", "sgfn", "sof3"}
    cat = {r["rule_id"]: r for r in ds["rule_catalog"]}
    mob = cat["rock.notebook.scal.mobile_oil_window"]
    assert mob["definition"]["constants"] == [{"name": "MOBILE_WARN", "value": 0.2}]
    assert mob["definition"]["role"] == "qc_report_diagnostic" and mob["legacy_source"].endswith("res_qc_lib.py")


def test_a_satnum_without_sgof_is_not_applicable_in_both(con):
    vid = version(con, "NAN")
    family1(con, vid)
    family1(con, vid, satnum=2, sgof=[])
    rock(con, vid)
    nbf = notebook_findings(con, vid)                                         # n/a, no longer a NaN warning (#473)
    assert nbf["SATNUM 2: kro at connate water, SWOF and SGOF"] == nbf["SATNUM 2: SGOF ends within 1 - Swc"] == "n/a"
    assert nbf["SATNUM 1: kro at connate water, SWOF and SGOF"] == "pass"
    ds = read_rock_qc_dataset(con, vid)
    for rid in ("rock.notebook.scal.kro_connate", "rock.notebook.scal.sgof_within_room"):
        o = get(ds, rid, satnum={"kind": "integer", "value": "2"})
        assert (o["result"], o["reason"]) == ("not_applicable", "no_sgof_table_for_satnum")
        assert get(ds, rid, satnum={"kind": "integer", "value": "1"})["result"] == "pass"


def test_invalid_cells_are_not_evaluated_by_diagnostics(con):
    vid = version(con, "INV")
    family1(con, vid)
    family1(con, vid, satnum=2)
    rock(con, vid)
    con.execute("UPDATE swof SET pcow = 'x' WHERE version_id = ? AND satnum = 2 AND sw = 0.5", (vid,))
    con.execute("UPDATE rock SET cr = ? WHERE version_id = ?", (float("inf"), vid))
    ds = read_rock_qc_dataset(con, vid)
    json.dumps(ds, allow_nan=False)
    o = get(ds, "rock.notebook.scal.pcow_trend", satnum={"kind": "integer", "value": "2"})
    assert (o["result"], o["reason"]) == ("not_evaluated", "invalid_input")
    assert o["evidence"]["invalid_cells"][0]["observed"] == {"kind": "text", "value": "x"}
    assert get(ds, "rock.notebook.scal.pcow_trend", satnum={"kind": "integer", "value": "1"})["result"] == "pass"
    assert len(ds["derived_end_points"]) == 1
    cr = get(ds, "rock.notebook.rock.cr_range")
    assert (cr["result"], cr["evidence"]["observed"]) == ("not_evaluated", {"kind": "real", "value": "inf"})
    assert get(ds, "rock.notebook.scal.swof_present")["result"] == "pass"
