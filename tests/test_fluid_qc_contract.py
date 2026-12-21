"""Declared read-only fluid data transport: no HTML dependency or writer."""
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from arsnt import contract
from arsnt.cli import main
from arsnt.core import db, files, models
from arsnt.fluid import qc_data
from arsnt.validators.fluid_qc_dataset import read_fluid_qc_dataset, SCHEMA_NAME, SCHEMA_VERSION


def _toml(cfg, tmp_path):
    p = tmp_path / "fluid-qc.toml"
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
    return _run(capsys, "--config", str(_toml(cfg, tmp_path)), "fluid", "qc-data", str(vid), "--json")


def _version(con, name="fluid", origin="built"):
    vid = models.create_version(con, "fluid", name, dict(unit_system="METRIC", phases="OIL,WATER,GAS"),
                                origin=origin)["version_id"]
    con.execute("INSERT INTO pvtw(version_id,pvtnum,p_ref,bw,cw,mu_w) VALUES(?,1,100,1.02,0.00004,0.4)",
                (vid,))
    return vid


def _payload(vid, **kwargs):
    return json.dumps({
        "schema": 1, "version_id": vid, "sample": "synthetic",
        "lab": {"cce": [{"pressure": 100, "relative_volume": 1}]},
        "model": {"cce": [{"pressure": 100, "relative_volume": 1.1}]},
        "db_path": "/not/read/by/transport", **kwargs,
    }).encode()


def _link_report(con, vid, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("report is not required as visualization source")
    fid = files.register_file(con, path, "qc_report")
    con.execute("UPDATE fluid_model_versions SET qc_report_file_id=? WHERE id=?", (fid, vid))
    return fid


def _notebook(con, cfg, vid, raw=None, *, note=None, register=True, folder=None):
    folder = folder or cfg.file_store / "qc" / f"fluid_fixture_v1_id{vid}"
    report = folder / "fluid_qc.html"
    report_id = _link_report(con, vid, report)
    path = folder / "payload.json"
    path.write_bytes(_payload(vid) if raw is None else raw)
    payload_id = files.register_file(con, path, "qc_report", note if note is not None else
                                     f"QC payload, fluid version {vid}") if register else None
    return report, report_id, path, payload_id


def _selection(result):
    return result["laboratory_matching"]["artifact_selection"]


def _assert_unavailable(result, reason, state):
    info = _selection(result)
    assert info["state"] == state and info["reason"] == reason
    lab = result["laboratory_matching"]
    assert lab["source_state"] == "payload_unavailable" and lab["artifact_trust"] == "unavailable"
    assert all(s["state"] == "payload_unavailable" for s in lab["series"])
    assert result["stored_source_fingerprint"]["sha256"]
    assert next(t for t in result["tables"] if t["table"] == "pvtw")["row_count"] == 1
    assert result["engineering_eligibility"] == "not_evaluated"


def test_declared_command_and_dataset_schema_exit_contract(cfg, tmp_path, capsys):
    code, out, err = _run(capsys, "--config", str(_toml(cfg, tmp_path)), "contract", "--json")
    declaration = json.loads(out)
    command = declaration["commands"]["fluid qc-data"]
    assert code == 0 and not err and declaration["contract"] == contract.CONTRACT == 1
    assert declaration["schema"] == db.schema_version()
    assert command["args"] == "<version_id> --json"
    assert command["dataset_schema"] == {"name": SCHEMA_NAME, "version": SCHEMA_VERSION}
    assert set(command["exit"]) == {"0", "1"}
    with closing(db.connect(cfg.database)) as con:
        vid = _version(con)
        before = read_fluid_qc_dataset(con, vid)
    code, out, err = _command(capsys, cfg, tmp_path, vid)
    result = json.loads(out)
    assert code == 0 and not err and set(command["json"]) <= set(result)
    _assert_unavailable(result, "no_linked_report", "unavailable")
    # Additive transport provenance; all existing v1 source data identical.
    result["laboratory_matching"].pop("artifact_selection")
    assert result == before


def test_verified_exact_registered_payload_without_html_or_any_writes(cfg, tmp_path, capsys, monkeypatch):
    con = db.connect(cfg.database)
    vid = _version(con)
    report, report_id, path, pid = _notebook(con, cfg, vid)
    raw = path.read_bytes()
    expected = read_fluid_qc_dataset(con, vid, lab_payload_bytes=raw)
    registry_rows = con.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    con.close()
    report.unlink()  # No HTML read, render or regeneration needed.
    before_db = hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    before_files = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in cfg.file_store.rglob("*") if p.is_file()}
    monkeypatch.setattr(db, "connect", lambda *a, **k: pytest.fail("writable Core DB path used"))
    code, out, err = _command(capsys, cfg, tmp_path, vid)
    assert code == 0 and not err
    result = json.loads(out)
    info = result["laboratory_matching"].pop("artifact_selection")
    assert info == {"state": "verified", "reason": "registered_bytes_match", "report_file_id": report_id,
                    "payload_file_id": pid, "registered_sha256": hashlib.sha256(raw).hexdigest(),
                    "registered_size_bytes": len(raw)}
    assert result["laboratory_matching"]["artifact_trust"] == "registry_bytes_verified"
    result["laboratory_matching"]["artifact_trust"] = "caller_supplied_unverified"
    assert result == expected
    assert before_db == hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    assert before_files == {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in cfg.file_store.rglob("*") if p.is_file()}
    assert not report.exists()
    with closing(sqlite3.connect(cfg.database)) as check:
        assert check.execute("SELECT COUNT(*) FROM files").fetchone()[0] == registry_rows


def test_imported_and_html_only_models_remain_offline_usable(cfg, tmp_path, capsys):
    with closing(db.connect(cfg.database)) as con:
        imported = _version(con, "deck import", origin="imported")
        html_only = _version(con, "html only")
        _link_report(con, html_only, cfg.file_store / "qc" / f"fluid_html_v1_id{html_only}.html")
    for vid, reason in ((imported, "no_linked_report"), (html_only, "notebook_report_not_linked")):
        code, out, err = _command(capsys, cfg, tmp_path, vid)
        assert code == 0 and not err
        _assert_unavailable(json.loads(out), reason, "unavailable")


@pytest.mark.parametrize("case,reason,state", [
    ("unregistered", "payload_unregistered", "unavailable"),
    ("missing", "payload_missing", "unavailable"),
    ("wrong_note", "payload_registration_not_for_revision", "refused"),
    ("ambiguous", "ambiguous_payload_registration", "refused"),
    ("size_changed", "payload_size_mismatch", "refused"),
    ("same_size_changed", "payload_hash_mismatch", "refused"),
    ("bad_metadata", "invalid_payload_registration", "refused"),
    ("wrong_version", "payload_invalid_for_revision", "refused"),
    ("wrong_schema", "payload_invalid_for_revision", "refused"),
    ("bad_json", "payload_invalid_for_revision", "refused"),
    ("nonregular", "payload_not_regular_file", "refused"),
])
def test_optional_lab_artifact_never_hides_valid_stored_data(cfg, tmp_path, capsys, case, reason, state):
    with closing(db.connect(cfg.database)) as con:
        vid = _version(con)
        raw = (_payload(vid + 1) if case == "wrong_version" else
               _payload(vid, schema=2) if case == "wrong_schema" else
               b"not JSON" if case == "bad_json" else _payload(vid))
        _, _, path, pid = _notebook(con, cfg, vid, raw,
                                    note="QC payload, fluid version 999" if case == "wrong_note" else None,
                                    register=case != "unregistered")
        if case == "missing":
            path.unlink()
        elif case == "ambiguous":
            path.write_bytes(raw + b" ")
            files.register_file(con, path, "qc_report", f"QC payload, fluid version {vid}")
        elif case == "size_changed":
            path.write_bytes(raw + b" ")
        elif case == "same_size_changed":
            path.write_bytes(raw.replace(b"synthetic", b"different"))
            assert len(path.read_bytes()) == len(raw) and path.read_bytes() != raw
        elif case == "bad_metadata":
            con.execute("UPDATE files SET sha256='bad' WHERE id=?", (pid,))
        elif case == "nonregular":
            path.unlink()
            path.mkdir()
    code, out, err = _command(capsys, cfg, tmp_path, vid)
    assert code == 0 and not err
    _assert_unavailable(json.loads(out), reason, state)


def test_outside_or_symlinked_artifact_is_refused(cfg, tmp_path, capsys):
    con = db.connect(cfg.database)
    a = _version(con, "outside")
    _notebook(con, cfg, a, folder=tmp_path / "outside")
    b = _version(con, "symlink")
    _, _, path, _ = _notebook(con, cfg, b)
    outside = tmp_path / "payload-outside.json"
    outside.write_bytes(path.read_bytes())
    path.unlink()
    try:
        path.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation unavailable on this platform")
    con.close()
    for vid, reason in ((a, "outside_qc_root"), (b, "symlink_or_noncanonical_payload_path")):
        code, out, err = _command(capsys, cfg, tmp_path, vid)
        assert code == 0 and not err
        _assert_unavailable(json.loads(out), reason, "refused")


def test_other_version_registration_and_unlinked_payload_are_not_discovered(cfg, tmp_path, capsys):
    with closing(db.connect(cfg.database)) as con:
        first = _version(con, "first")
        second = _version(con, "second")
        _notebook(con, cfg, first)
        folder = cfg.file_store / "qc" / f"fluid_other_v1_id{second}"
        folder.mkdir(parents=True)
        path = folder / "payload.json"
        path.write_bytes(_payload(second))
        files.register_file(con, path, "qc_report", f"QC payload, fluid version {second}")
    code, out, err = _command(capsys, cfg, tmp_path, second)
    assert code == 0 and not err
    _assert_unavailable(json.loads(out), "no_linked_report", "unavailable")


@pytest.mark.parametrize("case", ["missing", "older", "newer", "pending", "unknown_revision", "invalid_id"])
def test_no_upgrade_creation_or_partial_json_on_workspace_refusal(cfg, tmp_path, capsys, case):
    with closing(db.connect(cfg.database)) as con:
        vid = _version(con)
    if case == "missing":
        cfg.database.unlink()
    elif case in ("older", "newer", "pending"):
        with closing(sqlite3.connect(cfg.database)) as con:
            if case == "pending":
                con.execute("DROP TABLE arsnt_meta")
            else:
                con.execute(f"PRAGMA user_version={db.schema_version() + (1 if case == 'newer' else -1)}")
    before = cfg.database.read_bytes() if cfg.database.exists() else None
    code, out, err = _command(capsys, cfg, tmp_path, 999 if case == "unknown_revision" else 0 if case == "invalid_id" else vid)
    assert code == 1 and not out and err and "Traceback" not in err
    assert (cfg.database.read_bytes() if cfg.database.exists() else None) == before


def test_registry_and_stored_data_share_snapshot(cfg, monkeypatch):
    con = db.connect(cfg.database)
    con.execute("PRAGMA journal_mode=WAL")
    vid = _version(con)
    _, _, _, pid = _notebook(con, cfg, vid)
    old = qc_data.read_workspace_fluid_qc_data(cfg, vid)
    # A writer commits after the dataset's first table read. The registry
    # and rows must both be from the already established snapshot.
    writer = db.connect(cfg.database)
    original = qc_data.dataset._capture_stored_source
    def capture_and_write(read_con, version_id):
        header, tables = original(read_con, version_id)
        writer.execute("UPDATE pvtw SET bw=1.4 WHERE version_id=?", (vid,))
        writer.execute("UPDATE files SET note='changed by writer' WHERE id=?", (pid,))
        return header, tables
    with monkeypatch.context() as patch:
        patch.setattr(qc_data.dataset, "_capture_stored_source", capture_and_write)
        observed = qc_data.read_workspace_fluid_qc_data(cfg, vid)
    writer.close()
    con.close()
    assert observed == old
    after = qc_data.read_workspace_fluid_qc_data(cfg, vid)
    _assert_unavailable(after, "payload_registration_not_for_revision", "refused")
    assert after["stored_source_fingerprint"] != old["stored_source_fingerprint"]
