"""Contacts per equilibration region from the study data (#102): geo.json's contacts as one set or a list per EQLNUM;
data_contacts keeps the EQLNUM; they read back per region and res_spec passes the list. A region without its datum, or
EQLNUMs that don't run 1..n, are required gaps. Databases from before keep their one set, as EQLNUM 1."""
import json
import shutil
import sqlite3

import pytest

from arsnt.core import db
from arsnt.data import store
from tests.study_start import start_study

TWO = [{"eqlnum": 1, "datum_depth": 2000.0, "datum_pressure": 200.0, "owc_depth": 2100.0},
       {"eqlnum": 2, "datum_depth": 2050.0, "datum_pressure": 204.0, "owc_depth": 2080.0, "goc_depth": 2010.0}]


def _load(cfg, tmp_path, name, contacts):
    pytest.importorskip("lasio")
    from arsnt.servers.data_server import DataService, wrap
    from tests.study_data import write_raw
    call = lambda prof, tool, **k: wrap(DataService(prof, cfg), tool)(**k)  # noqa: E731
    folder = start_study(cfg, name=name, requirement="contacts per EQLNUM")["study"]["folder"]
    write_raw(tmp_path / name)
    spec = json.loads((tmp_path / name / "grid.json").read_text())
    spec["contacts"] = contacts
    (tmp_path / name / "grid.json").write_text(json.dumps(spec))
    shutil.copytree(tmp_path / name, f"{folder}/inbox", dirs_exist_ok=True)
    call("data", "start_task", name=name)
    return call, call("data", "load_study_data", name=name)


def test_a_list_of_contacts_is_stored_read_back_and_passed_per_eqlnum(cfg, tmp_path):
    call, m = _load(cfg, tmp_path, "TwoEq", TWO)
    con = db.connect(cfg.database)
    assert not [i for i in m["issues"] if i["item"] == "contacts"], m["issues"]
    back = call("res", "study_data_rows", name="TwoEq", dataset="contacts")["rows"]
    assert [{k: v for k, v in r.items() if v is not None and k != "source"} for r in back] == TWO
    assert {r["source"] for r in back} == {"grid.json"}
    ds = call("res", "study_data", name="TwoEq")["datasets"]["contacts"]
    assert ds["rows"] == 2 and ds["sources"] == ["grid.json"] and [e["eqlnum"] for e in ds["eqlnum"]] == [1, 2]
    assert store.res_spec(con, "TwoEq")["contacts"] == TWO
    assert "contacts" not in store.geo_spec(con, "TwoEq")          # the HCPV summary takes one OWC


def test_one_set_works_as_before(cfg, tmp_path):
    one = {k: v for k, v in TWO[0].items() if k != "eqlnum"}
    call, _ = _load(cfg, tmp_path, "OneEq", one)
    con = db.connect(cfg.database)
    assert store.res_spec(con, "OneEq")["contacts"] == one and store.geo_spec(con, "OneEq")["contacts"] == one
    assert [r["eqlnum"] for r in call("res", "study_data_rows", name="OneEq", dataset="contacts")["rows"]] == [1]


@pytest.mark.parametrize("contacts, want", [
    ([TWO[0], {"eqlnum": 2, "datum_depth": 2050.0}], "contacts need datum_depth and datum_pressure (EQLNUM 2)"),
    ([TWO[0], dict(TWO[1], eqlnum=3)], "contacts: EQLNUM must run 1..2; found [1, 3]"),
    ([TWO[0], dict(TWO[1], eqlnum=1)], "contacts: EQLNUM 1 is not a new whole number from 1"),
    ([TWO[0], "OWC 2100"], "contacts must be one set"),
])
def test_what_a_region_lacks_is_a_required_gap(cfg, tmp_path, contacts, want):
    _, m = _load(cfg, tmp_path, "BadEq", contacts)
    req = [i["message"] for i in m["issues"] if i["modeler"] == "res" and i["severity"] == "required"]
    assert any(x.startswith(want) for x in req), req
    assert not m["ready"]["res"]


def test_a_database_from_before_keeps_its_contacts_as_eqlnum_1(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript(db.schema_sql())
    for name, sql in db.MIGRATIONS:         # as db.migrate, all but this one
        if name != "data_contacts_eqlnum" and not con.execute("SELECT 1 FROM sqlite_master WHERE name = ?",
                                                              (name,)).fetchone():
            con.executescript(sql)
    assert "eqlnum" not in [c[1] for c in con.execute("PRAGMA table_info(data_contacts)")]
    con.execute("INSERT INTO studies(id, name, requirement, spec_json, folder) VALUES (7, 'Old', 'r', '{}', '/x')")
    con.execute("INSERT INTO data_contacts(study_id, datum_depth, datum_pressure, owc_depth) VALUES (7, 2000, 200, 2100)")
    con.commit()
    con.close()
    con = db.connect(path)
    row = con.execute("SELECT * FROM data_contacts").fetchone()
    assert dict(row) == {"study_id": 7, "eqlnum": 1, "source_id": None, "datum_depth": 2000.0, "datum_pressure": 200.0,
                         "owc_depth": 2100.0, "goc_depth": None}
