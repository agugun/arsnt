"""Read-only source registry diagnostic with actual files and SQLite relations."""
import hashlib
import json
import os

import pytest

from arsnt.core import files, models
from arsnt.validators import fluid_source_integrity as integrity
from tests.test_fluid_qc_dataset import connection  # noqa: F401


def revision(con, origin="imported", deck=None, linked=()):
    return models.create_version(con, "fluid", "test", {
        "unit_system": "METRIC", "phases": "OIL,WATER,GAS",
        "source_deck_file_id": deck}, origin=origin, source_file_ids=list(linked))["version_id"]


def registered(con, tmp_path, name="root.DATA", kind="deck", data=b"RUNSPEC\n"):
    path = tmp_path / name
    path.write_bytes(data)
    return files.register_file(con, path, kind), path


def test_registered_source_integrity_actual_bytes_and_roles(connection, tmp_path):
    con = connection
    deck, path = registered(con, tmp_path, data=b"RUNSPEC\nINCLUDE 'extra.inc' /\n")
    lab, lab_path = registered(con, tmp_path, "lab.csv", "lab_report", b"p,bo\n100,1\n")
    vid = revision(con, deck=deck, linked=(lab, deck))
    changes = con.total_changes
    evidence = integrity.read_source_integrity(con, vid)
    assert evidence == integrity.read_source_integrity(con, vid)
    assert evidence["result"] == "pass"
    assert evidence["engineering_acceptance"] == "not_evaluated"
    assert "include_closure" in evidence["not_evaluated"]
    assert evidence["files"][0]["roles"] == ["source_deck", "linked_source"]
    assert evidence["files"][1]["roles"] == ["linked_source"]
    assert [r["file_id"] for r in evidence["files"]] == [deck, lab]
    for item, p in zip(evidence["files"], (path, lab_path)):
        assert item["observed_sha256"] == item["registered_sha256"] == hashlib.sha256(p.read_bytes()).hexdigest()
        assert item["observed_size_bytes"] == item["registered_size_bytes"] == p.stat().st_size
    assert str(tmp_path) not in json.dumps(evidence)
    assert con.total_changes == changes and not con.in_transaction


@pytest.mark.parametrize("change,reason,result", [
    ("same_size", "registered_content_mismatch", "fail"),
    ("different_size", "registered_content_mismatch", "fail"),
    ("missing", "source_missing", "fail"),
    ("directory", "source_not_regular_file", "not_evaluated"),
    ("symlink", "source_not_regular_file", "not_evaluated"),
    ("fifo", "source_not_regular_file", "not_evaluated"),
    ("kind", "invalid_registry_kind", "fail"),
    ("digest", "registry_digest_or_size_unavailable", "not_evaluated"),
    ("size", "registry_digest_or_size_unavailable", "not_evaluated"),
    ("relative", "nonabsolute_registry_path", "not_evaluated"),
])
def test_registered_drift_is_explicit(connection, tmp_path, change, reason, result):
    con = connection
    fid, path = registered(con, tmp_path, data=b"1234")
    vid = revision(con, deck=fid)
    if change == "same_size":
        path.write_bytes(b"5678")
    elif change == "different_size":
        path.write_bytes(b"12345")
    elif change in ("missing", "directory", "symlink", "fifo"):
        path.unlink()
        if change == "directory":
            path.mkdir()
        elif change == "symlink":
            target = tmp_path / "other"
            target.write_bytes(b"1234")
            path.symlink_to(target)
        elif change == "fifo":
            if not hasattr(os, "mkfifo"):
                pytest.skip("FIFO not available on this platform")
            os.mkfifo(path)
    else:
        field, value = {"kind": ("kind", "other_input"), "digest": ("sha256", "bad"),
                        "size": ("size_bytes", None), "relative": ("path", "root.DATA")}[change]
        con.execute(f"UPDATE files SET {field}=? WHERE id=?", (value, fid))
    changes = con.total_changes
    evidence = integrity.read_source_integrity(con, vid)
    assert evidence["result"] == result
    assert evidence["files"][0]["reason"] == reason
    assert evidence["files"][0]["result"] == result
    assert con.total_changes == changes


@pytest.mark.parametrize("origin,expected", [("imported", "fail"), ("built", "not_evaluated"), ("demo", "not_evaluated")])
def test_no_registered_sources_never_promotes_acceptance(connection, origin, expected):
    vid = revision(connection, origin=origin)
    evidence = integrity.read_source_integrity(connection, vid)
    assert evidence["result"] == expected
    assert evidence["imported_source_deck_missing"] == (origin == "imported")
    assert evidence["files"] == []
    assert evidence["engineering_acceptance"] == "not_evaluated"


def test_linked_source_does_not_replace_import_deck(connection, tmp_path):
    fid, _ = registered(connection, tmp_path, "input.csv", "other_input")
    vid = revision(connection, linked=(fid,))
    e = integrity.read_source_integrity(connection, vid)
    assert e["files"][0]["result"] == "pass"
    assert e["result"] == "fail" and e["imported_source_deck_missing"]


def test_caller_transaction_and_unavailable_read(connection, tmp_path, monkeypatch):
    vid = revision(connection, origin="built")
    fid, _ = registered(connection, tmp_path, "input.csv", "other_input")
    connection.execute("BEGIN")
    connection.execute("INSERT INTO fluid_version_sources(version_id,file_id) VALUES(?,?)", (vid, fid))
    assert integrity.read_source_integrity(connection, vid)["result"] == "pass"
    assert connection.in_transaction
    monkeypatch.setattr(integrity.os, "open", lambda *a, **k: (_ for _ in ()).throw(PermissionError()))
    assert integrity.read_source_integrity(connection, vid)["files"][0]["reason"] == "source_unreadable"
    connection.execute("ROLLBACK")
    assert integrity.read_source_integrity(connection, vid)["files"] == []


def test_missing_version_and_invalid_id(connection):
    for invalid in (0, True, "1"):
        with pytest.raises(ValueError):
            integrity.read_source_integrity(connection, invalid)
    with pytest.raises(LookupError):
        integrity.read_source_integrity(connection, 1)
    assert not connection.in_transaction


def test_changed_during_read_never_returns_match(connection, tmp_path, monkeypatch):
    fid, path = registered(connection, tmp_path, data=b"old bytes")
    vid = revision(connection, deck=fid)
    original = integrity.os.fstat
    calls = 0

    def changing(fd):
        nonlocal calls
        calls += 1
        if calls == 2:
            path.write_bytes(b"new bytes and changed size")
        return original(fd)

    monkeypatch.setattr(integrity.os, "fstat", changing)
    item, = integrity.read_source_integrity(connection, vid)["files"]
    assert item["result"] == "not_evaluated"
    assert item["reason"] == "source_changed_during_read"
    assert item["observed_sha256"] is None


def test_missing_registry_record_is_not_ignored(connection):
    vid = revision(connection)
    connection.execute("PRAGMA foreign_keys=OFF")
    connection.execute("UPDATE fluid_model_versions SET source_deck_file_id=999 WHERE id=?", (vid,))
    result = integrity.read_source_integrity(connection, vid)
    assert result["result"] == "fail"
    assert result["files"][0]["file_id"] == 999
    assert result["files"][0]["reason"] == "registry_record_missing"
