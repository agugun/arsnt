"""Tests for immutable parser-consumed source and INCLUDE closure capture (#657)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat

import pytest

from arsnt.deck import immutable_source_capture as cap, import_pipeline
from arsnt.fluid import acceptance_preflight
from arsnt.fluid.review_inventory import read_workspace_fluid_review
from arsnt.servers.data_server import DataService
from tests.spe1_template import DECK


def _make_nested_deck(tmp_path: Path):
    root = tmp_path / "CASE.DATA"
    sub = tmp_path / "inc" / "pvt"
    sub.mkdir(parents=True)
    leaf = tmp_path / "inc" / "leaf.inc"
    leaf.write_text("-- leaf comment\n", encoding="utf-8")
    mid = sub / "mid.inc"
    mid.write_text("INCLUDE\n 'inc/leaf.inc' /\n", encoding="utf-8")
    root.write_text(
        DECK.read_text().replace("RUNSPEC\n", "RUNSPEC\nINCLUDE\n 'inc/pvt/mid.inc' /\n", 1),
        encoding="utf-8",
    )
    return root, mid, leaf


def test_capture_and_verify_nested_immutable_closure(tmp_path):
    root, mid, leaf = _make_nested_deck(tmp_path)
    snap_dir = tmp_path / "snapshot"
    record, snap_root = cap.capture_immutable_closure(root, snap_dir)

    assert record["schema"] == cap.SCHEMA
    assert record["result"] == "captured"
    assert record["reason"] == "immutable_closure_captured"
    assert record["engineering_acceptance"] == "not_evaluated"
    assert snap_root == snap_dir.resolve() / "CASE.DATA"
    assert len(record["files"]) == 3
    assert len(record["includes"]) == 2
    assert str(tmp_path) not in json.dumps(record)

    # All captured files and manifest are read-only
    for rel in ("CASE.DATA", "inc/pvt/mid.inc", "inc/leaf.inc", cap.MANIFEST_NAME):
        mode = stat.S_IMODE((snap_dir / rel).stat().st_mode)
        assert mode == 0o444

    verified = cap.verify_immutable_closure(snap_dir, record)
    assert verified["result"] == "verified"
    assert verified["file_count"] == 3
    assert verified["closure_sha256"] == record["sha256"]

    # External drift check before and after external modification/deletion
    assert cap.compare_external_drift(root, record)["result"] == "matches_immutable_closure"
    leaf.write_text("-- externally modified after capture\n", encoding="utf-8")
    drift = cap.compare_external_drift(root, record)
    assert drift["result"] == "external_drift_detected"
    assert drift["reason"] == "external_source_modified"
    # Immutable snapshot remains intact despite external modification
    assert cap.verify_immutable_closure(snap_dir, record)["result"] == "verified"

    leaf.unlink()
    drift_missing = cap.compare_external_drift(root, record)
    assert drift_missing["result"] == "external_drift_detected"
    assert drift_missing["reason"] == "external_source_missing_or_unreadable"
    assert cap.verify_immutable_closure(snap_dir, record)["result"] == "verified"


def test_verify_detects_snapshot_tampering_and_extra_files(tmp_path):
    root, _, _ = _make_nested_deck(tmp_path)
    snap_dir = tmp_path / "snapshot"
    record, _ = cap.capture_immutable_closure(root, snap_dir)

    # Extra file injected into snapshot_dir
    extra = snap_dir / "extra.inc"
    extra.write_text("-- unexpected\n", encoding="utf-8")
    assert cap.verify_immutable_closure(snap_dir, record)["reason"] == "snapshot_extra_file"
    extra.unlink()

    # Tampered snapshot file bytes
    leaf_snap = snap_dir / "inc" / "leaf.inc"
    os.chmod(leaf_snap, 0o600)
    leaf_snap.write_text("-- tampered\n", encoding="utf-8")
    assert cap.verify_immutable_closure(snap_dir, record)["reason"] == "snapshot_file_modified"


@pytest.mark.parametrize(
    "case,expected_reason",
    [
        ("missing_include", "source_missing"),
        ("cycle", "include_cycle"),
        ("path_escape", "external_include_name"),
        ("absolute_path", "external_include_name"),
        ("symlink", "symlink_or_noncanonical_path"),
        ("unsupported_directive", "unsupported_directive_paths"),
    ],
)
def test_capture_fails_closed_and_cleans_up_partial_snapshot(tmp_path, case, expected_reason):
    root = tmp_path / "CASE.DATA"
    if case == "missing_include":
        root.write_text("RUNSPEC\nINCLUDE\n 'does_not_exist.inc' /\n", encoding="utf-8")
    elif case == "cycle":
        (tmp_path / "a.inc").write_text("INCLUDE\n 'b.inc' /\n", encoding="utf-8")
        (tmp_path / "b.inc").write_text("INCLUDE\n 'a.inc' /\n", encoding="utf-8")
        root.write_text("RUNSPEC\nINCLUDE\n 'a.inc' /\n", encoding="utf-8")
    elif case == "path_escape":
        root.write_text("RUNSPEC\nINCLUDE\n '../outside.inc' /\n", encoding="utf-8")
    elif case == "absolute_path":
        root.write_text("RUNSPEC\nINCLUDE\n '/etc/passwd' /\n", encoding="utf-8")
    elif case == "symlink":
        target = tmp_path / "real.inc"
        target.write_text("-- real\n", encoding="utf-8")
        (tmp_path / "link.inc").symlink_to(target)
        root.write_text("RUNSPEC\nINCLUDE\n 'link.inc' /\n", encoding="utf-8")
    elif case == "unsupported_directive":
        root.write_text("RUNSPEC\nPATHS\n 'INC' './inc' /\n", encoding="utf-8")

    snap_dir = tmp_path / "snapshot"
    record, snap_root = cap.capture_immutable_closure(root, snap_dir)
    assert record["result"] == "not_captured"
    assert record["reason"] == expected_reason
    assert snap_root is None
    assert not snap_dir.exists()


def test_direct_import_parses_immutable_snapshot_and_binds_dependency_manifest(cfg, tmp_path, monkeypatch):
    root, _mid, leaf = _make_nested_deck(tmp_path)
    seen_parse_paths: list[Path] = []
    real_import = import_pipeline.import_deck

    def spy_import(path, folder):
        seen_parse_paths.append(Path(path))
        return real_import(path, folder)

    monkeypatch.setattr(import_pipeline, "import_deck", spy_import)
    result = import_pipeline.import_to_drafts(cfg, str(root), "IMMSRC")
    assert result["ok"], result
    assert result["immutable_source_closure"]["result"] == "captured"

    snap_dir = Path(result["immutable_source_closure"]["snapshot_dir"])
    assert len(seen_parse_paths) == 1
    # OPM parsed the Core-managed immutable snapshot, NOT the mutable external root
    assert seen_parse_paths[0].resolve() == (snap_dir / "CASE.DATA").resolve()
    assert seen_parse_paths[0].resolve() != root.resolve()

    con = DataService("reviewer", cfg).con
    vid = result["versions"]["fluid"]
    row = con.execute("SELECT spec_json FROM fluid_model_versions WHERE id=?", (vid,)).fetchone()
    spec = json.loads(row["spec_json"])
    closure = spec[cap.SPEC_KEY]
    assert closure["sha256"] == result["immutable_source_closure"]["sha256"]
    assert cap.verify_immutable_closure(snap_dir, closure)["result"] == "verified"

    # Dependency manifest binds immutable_source_closure without raw paths and stays locked
    review = read_workspace_fluid_review(cfg, vid, "imm-review-1")
    manifest = json.loads(review.previews[0].evidence_bytes)["dependencies"]["component_dependencies"]
    assert manifest["immutable_source_closure"]["result"] == "captured"
    assert manifest["immutable_source_closure"]["external_drift"] == "matches_immutable_closure"
    assert manifest["immutable_source_closure"]["file_count"] == 3
    assert str(tmp_path) not in review.previews[0].evidence_bytes.decode("ascii")
    assert str(snap_dir) not in review.previews[0].evidence_bytes.decode("ascii")

    # Modifying external INCLUDE after import is detected as external drift while snapshot stays intact
    leaf.write_text("-- external drift after import\n", encoding="utf-8")
    drifted = read_workspace_fluid_review(cfg, vid, "imm-review-2")
    drifted_manifest = json.loads(drifted.previews[0].evidence_bytes)["dependencies"]["component_dependencies"]
    assert drifted_manifest["immutable_source_closure"]["external_drift"] == "external_drift_detected"
    assert cap.verify_immutable_closure(snap_dir, closure)["result"] == "verified"

    # Production acceptance remains locked
    assert acceptance_preflight.FluidAcceptancePreflight.__dataclass_fields__["acceptance_enabled"].default is False
