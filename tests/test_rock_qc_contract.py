"""Declared read-only rock (SCAL) QA/QC data transport, `res qc-data` (#475): no writer, no HTML, the same dataset
as the in-process reader."""
import hashlib
import json
import sqlite3
import subprocess
import sys
from contextlib import closing

import pytest

from arsnt import contract
from arsnt.cli import main
from arsnt.core import db, files, models
from arsnt.res import qc_data
from arsnt.validators.rock_qc_dataset import SCHEMA_NAME, SCHEMA_VERSION, read_rock_qc_dataset

SWOF = [(0.2, 0.0, 1.0, 3.0), (0.5, 0.1, 0.4, 1.0), (0.8, 0.5, 0.0, 0.0)]
SGOF = [(0.0, 0.0, 1.0, 0.0), (0.3, 0.2, 0.3, 0.1), (0.8, 0.7, 0.0, 0.5)]
SWFN = [(0.2, 0.0, 2.0), (0.6, 0.3, 0.5), (1.0, 1.0, 0.0)]
SGFN = [(0.0, 0.0, 0.0), (0.4, 0.3, 0.2), (0.8, 0.9, 0.6)]
SOF3 = [(0.0, 0.0, 0.0), (0.4, 0.2, 0.1), (0.8, 1.0, 1.0)]


def _toml(cfg, tmp_path):
    p = tmp_path / "rock-qc.toml"
    p.write_text(f'[paths]\ndatabase = "{cfg.database.as_posix()}"\nfile_store = "{cfg.file_store.as_posix()}"\n')
    return p


def _run(capsys, *args):
    capsys.readouterr()
    try:
        main(list(args))
        code = 0
    except SystemExit as e:
        code = e.code or 0
    capture = capsys.readouterr()
    return code, capture.out, capture.err


def _command(capsys, cfg, tmp_path, vid):
    return _run(capsys, "--config", str(_toml(cfg, tmp_path)), "res", "qc-data", str(vid), "--json")


def _insert(con, vid, table, **values):
    row = {"version_id": vid, **values}
    con.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' for _ in row)})", tuple(row.values()))


def _version(con, name="R"):
    geo = models.create_version(con, "geo", f"G{name}", dict(
        unit_system="METRIC", grid_type="cartesian", nx=2, ny=2, nz=2, dx=100, dy=100, dz=10, tops=2600))["version_id"]
    return models.create_version(con, "res", name, dict(unit_system="METRIC", geo_version_id=geo))["version_id"]


def _family1(con, vid, satnum=1, sgof=SGOF):
    for sw, krw, krow, pc in SWOF:
        _insert(con, vid, "swof", satnum=satnum, sw=sw, krw=krw, krow=krow, pcow=pc)
    for sg, krg, krog, pc in sgof:
        _insert(con, vid, "sgof", satnum=satnum, sg=sg, krg=krg, krog=krog, pcog=pc)


def _family2(con, vid):
    for sw, krw, pc in SWFN:
        _insert(con, vid, "swfn", satnum=1, sw=sw, krw=krw, pcow=pc)
    for sg, krg, pc in SGFN:
        _insert(con, vid, "sgfn", satnum=1, sg=sg, krg=krg, pcog=pc)
    for so, krow, krog in SOF3:
        _insert(con, vid, "sof3", satnum=1, so=so, krow=krow, krog=krog)


def _rock(con, vid):
    _insert(con, vid, "rock", region=1, p_ref=260.0, cr=4.5e-5)


def _satnum_file(con, vid, folder):
    """A registered SATNUM array outside the file store, where deck imports leave them (no containment rule)."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"SATNUM_{vid}.INC"
    path.write_text("SATNUM\n 4*1 4*2 /\n")
    fid = files.register_file(con, path, "property")
    _insert(con, vid, "res_properties", keyword="SATNUM", file_id=fid)
    return path, fid


def _model(con, tmp_path):
    vid = _version(con)
    _family1(con, vid)
    _family1(con, vid, satnum=2)
    _rock(con, vid)
    path, fid = _satnum_file(con, vid, tmp_path / "deck")
    return vid, path, fid


def _expected(cfg, vid):
    with closing(sqlite3.connect(cfg.database.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        return read_rock_qc_dataset(con, vid)


def _store_digests(cfg):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in cfg.file_store.rglob("*") if p.is_file()}


def test_declared_command_dataset_schema_and_exit_contract(cfg, tmp_path, capsys):
    code, out, err = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "contract", "--json")
    declaration = json.loads(out)
    command = declaration["commands"]["res qc-data"]
    assert code == 0 and not err and declaration["contract"] == contract.CONTRACT == 1
    assert declaration["schema"] == db.schema_version()
    assert command["args"] == "<version_id> --json"
    assert command["dataset_schema"] == {"name": SCHEMA_NAME, "version": SCHEMA_VERSION} \
        == {"name": "arsnt.rock_qc_dataset", "version": 1}
    assert set(command["exit"]) == {"0", "1"}
    assert "fluid qc-data" in declaration["commands"]          # the fluid transport is still declared
    with closing(db.connect(cfg.database)) as con:
        vid, _, _ = _model(con, tmp_path)
    code, out, err = _command(capsys, cfg, tmp_path, vid)
    result = json.loads(out)
    assert code == 0 and not err
    assert list(result) == command["json"]                     # exactly the declared keys, in order
    assert result["schema"] == command["dataset_schema"]


def test_the_contract_does_not_load_the_dataset_s_notebook_imports():
    code = ("import sys, arsnt.contract as c; assert 'res qc-data' in c.COMMANDS; "
            "print('pandas' in sys.modules, 'plotly' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.split() == ["False", "False"]


def test_same_dataset_as_the_in_process_reader_and_no_writes(cfg, tmp_path, capsys, monkeypatch):
    with closing(db.connect(cfg.database)) as con:
        vid, path, fid = _model(con, tmp_path)
        registry_rows = con.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    expected = _expected(cfg, vid)
    sat = expected["region_sources"][0]
    assert sat["array"] == {"state": "verified", "reason": "registered_bytes_match",
                            "read_size_bytes": path.stat().st_size} and sat["file_id"] == fid
    before_db = hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    before_store, before_array = _store_digests(cfg), path.read_bytes()
    wal = cfg.database.with_name(cfg.database.name + "-wal")
    before_wal = wal.read_bytes() if wal.exists() else None
    monkeypatch.setattr(db, "connect", lambda *a, **k: pytest.fail("writable Core DB path used"))
    code, out, err = _command(capsys, cfg, tmp_path, vid)
    assert code == 0 and not err
    assert json.loads(out) == expected
    assert json.loads(out, parse_constant=lambda c: pytest.fail(f"non-strict JSON {c}"))
    assert before_db == hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    assert before_store == _store_digests(cfg) and before_array == path.read_bytes()
    assert (wal.read_bytes() if wal.exists() else None) == before_wal   # no write or checkpoint either
    with closing(sqlite3.connect(cfg.database)) as check:
        assert check.execute("SELECT COUNT(*) FROM files").fetchone()[0] == registry_rows


def test_the_new_scope_gap_names_run_binding_only(cfg, tmp_path, capsys):
    with closing(db.connect(cfg.database)) as con:
        vid, _, _ = _model(con, tmp_path)
    gaps = json.loads(_command(capsys, cfg, tmp_path, vid)[1])["scope_gaps"]
    assert "immutable_run_binding_not_implemented" in gaps
    assert "transport_and_immutable_run_binding_not_implemented" not in gaps
    assert "engineering_policy_and_acceptance_not_evaluated" in gaps


@pytest.mark.parametrize("case", ["family1", "family2", "swof_only", "empty"])
def test_every_model_shape_returns_the_dataset(cfg, tmp_path, capsys, case):
    with closing(db.connect(cfg.database)) as con:
        vid = _version(con)
        if case == "family1":
            _family1(con, vid)
        elif case == "family2":
            _family2(con, vid)
        elif case == "swof_only":
            _family1(con, vid, sgof=[])
        if case != "empty":
            _rock(con, vid)
    code, out, err = _command(capsys, cfg, tmp_path, vid)
    assert code == 0 and not err
    result = json.loads(out)
    assert result == _expected(cfg, vid)
    assert result["revision"]["id"] == vid and result["engineering_eligibility"] == "not_evaluated"
    if case == "empty":                                     # failed checks are still exit 0
        assert result["counts"]["by_result"]["fail"] > 0


@pytest.mark.parametrize("case,state,reason", [
    ("missing", "unavailable", "file_missing"),
    ("changed", "refused", "hash_mismatch"),
    ("resized", "refused", "size_mismatch"),
    ("symlink", "refused", "symlink"),
])
def test_an_unreadable_region_array_is_an_explicit_state_not_a_refusal(cfg, tmp_path, capsys, case, state, reason):
    with closing(db.connect(cfg.database)) as con:
        vid, path, _ = _model(con, tmp_path)
    original = path.read_bytes()
    if case == "missing":
        path.unlink()
    elif case == "changed":
        path.write_text("SATNUM\n 4*1 4*1 /\n")                     # same size, other content
    elif case == "resized":
        path.write_text("SATNUM\n 4*1 4*2 /\n 1 /\n")
    else:
        target = tmp_path / "elsewhere.INC"
        target.write_bytes(original)
        path.unlink()
        path.symlink_to(target)
    code, out, err = _command(capsys, cfg, tmp_path, vid)
    assert code == 0 and not err
    result = json.loads(out)
    sat = result["region_sources"][0]
    assert (sat["array"]["state"], sat["array"]["reason"]) == (state, reason)
    assert sat["values_read"] is False and sat["distinct_values"] is None
    assert result == _expected(cfg, vid)
    assert next(t for t in result["tables"] if t["table"] == "swof")["row_count"] == 6   # stored rows still usable


@pytest.mark.parametrize("case", ["missing", "older", "newer", "pending", "unknown_revision", "invalid_id",
                                  "other_kind"])
def test_no_upgrade_creation_or_partial_json_on_refusal(cfg, tmp_path, capsys, case):
    with closing(db.connect(cfg.database)) as con:
        vid, _, _ = _model(con, tmp_path)
        fluid = models.create_version(con, "fluid", "F", dict(unit_system="METRIC", phases="OIL,WATER,GAS"),
                                      origin="built")["version_id"]
    if case == "missing":
        cfg.database.unlink()
    elif case in ("older", "newer", "pending"):
        with closing(sqlite3.connect(cfg.database)) as con:
            if case == "pending":
                con.execute("DROP TABLE arsnt_meta")
            else:
                con.execute(f"PRAGMA user_version={db.schema_version() + (1 if case == 'newer' else -1)}")
    before = cfg.database.read_bytes() if cfg.database.exists() else None
    target = {"unknown_revision": 999, "invalid_id": 0, "other_kind": fluid + 1000}.get(case, vid)
    code, out, err = _command(capsys, cfg, tmp_path, target)
    assert code == 1 and not out and err and "Traceback" not in err
    assert (cfg.database.read_bytes() if cfg.database.exists() else None) == before


def test_the_reader_refuses_a_non_integer_version_id(cfg):
    for bad in (True, 1.0, "1", -1, 0):
        with pytest.raises(ValueError):
            qc_data.read_workspace_rock_qc_data(cfg, bad)


def test_rows_and_registry_records_share_one_snapshot(cfg, tmp_path, monkeypatch):
    con = db.connect(cfg.database)
    con.execute("PRAGMA journal_mode=WAL")
    vid, path, fid = _model(con, tmp_path)
    old = qc_data.read_workspace_rock_qc_data(cfg, vid)
    # A writer commits after the capture's reads: rows and the registry record it read stay from that snapshot.
    writer = db.connect(cfg.database)
    original = qc_data.dataset._capture

    def capture_and_write(read_con, version_id):
        captured = original(read_con, version_id)
        writer.execute("UPDATE swof SET krw = 0.2 WHERE version_id = ? AND satnum = 1 AND sw = 0.5", (vid,))
        writer.execute("UPDATE files SET sha256 = ? WHERE id = ?", ("cd" * 32, fid))
        return captured

    with monkeypatch.context() as patch:
        patch.setattr(qc_data.dataset, "_capture", capture_and_write)
        observed = qc_data.read_workspace_rock_qc_data(cfg, vid)
    writer.close()
    con.close()
    assert observed == old
    after = qc_data.read_workspace_rock_qc_data(cfg, vid)
    assert after["stored_source_fingerprint"] != old["stored_source_fingerprint"]
    assert after["region_sources"][0]["array"]["reason"] == "hash_mismatch"
