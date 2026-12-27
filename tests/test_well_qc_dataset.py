"""Tests for #512: read-only versioned well QA/QC dataset (arsnt well qc-data <version_id> --json)."""
from __future__ import annotations

import hashlib
import json

import pytest

from arsnt import contract
from arsnt.cli import main
from arsnt.core import db
from arsnt.notebooks import runner
from arsnt.validators import well_qc_dataset as WQD
from arsnt.validators.well_qc_schema import SCHEMA_NAME, SCHEMA_VERSION


def _seed_well_model(con, *, with_trajectory: bool = True, with_history: bool = True, with_geo: bool = True) -> int:
    geo_vid = None
    if with_geo:
        gm_id = con.execute("INSERT INTO geo_models (name) VALUES ('G1')").lastrowid
        geo_vid = con.execute(
            "INSERT INTO geo_model_versions (geo_model_id, version, status, unit_system, grid_type, nx, ny, nz) "
            "VALUES (?, 1, 'draft', 'METRIC', 'cartesian', 10, 10, 5)",
            (gm_id,),
        ).lastrowid

    wm_id = con.execute("INSERT INTO well_models (name) VALUES ('W1')").lastrowid
    vid = con.execute(
        "INSERT INTO well_model_versions "
        "(well_model_id, version, status, unit_system, geo_version_id, start_date, origin, assumptions_json) "
        "VALUES (?, 1, 'draft', 'METRIC', ?, '2020-01-01', ?, ?)",
        (wm_id, geo_vid, "built" if with_trajectory else "imported", json.dumps(["Standard BHP limit"])),
    ).lastrowid

    con.execute("INSERT INTO well_groups (version_id, group_name, parent_group) VALUES (?, 'GPROD', 'FIELD')", (vid,))
    con.execute(
        "INSERT INTO wells (version_id, well_name, group_name, well_type, preferred_phase, head_i, head_j, ref_depth) "
        "VALUES (?, 'P1', 'GPROD', 'PRODUCER', 'OIL', 2, 3, 2000.0)",
        (vid,),
    )
    con.execute(
        "INSERT INTO wells (version_id, well_name, group_name, well_type, preferred_phase, head_i, head_j, ref_depth) "
        "VALUES (?, 'I1', 'FIELD', 'INJECTOR', 'WATER', 8, 8, 2050.0)",
        (vid,),
    )

    if with_trajectory:
        con.executemany(
            "INSERT INTO well_trajectory (version_id, well_name, md, x, y, tvd) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (vid, "P1", 0.0, 100.0, 200.0, 0.0),
                (vid, "P1", 2000.0, 105.0, 210.0, 1995.0),
                (vid, "P1", 2100.0, 110.0, 215.0, 2090.0),
            ],
        )

    con.execute(
        "INSERT INTO well_completions "
        "(version_id, well_name, event_date, state, top_md, bottom_md, i, j, k1, k2, diameter, skin) "
        "VALUES (?, 'P1', '2020-01-01', 'OPEN', ?, ?, 2, 3, 1, 3, 0.2, 0.0)",
        (vid, 2000.0 if with_trajectory else None, 2080.0 if with_trajectory else None),
    )
    con.execute(
        "INSERT INTO well_completions "
        "(version_id, well_name, event_date, state, i, j, k1, k2, diameter, skin) "
        "VALUES (?, 'I1', '2020-01-01', 'SHUT', 8, 8, 2, 4, 0.2, -1.0)",
        (vid,),
    )

    if with_history:
        con.execute(
            "INSERT INTO well_events (version_id, well_name, event_date, mode, status, control, oil_rate, bhp) "
            "VALUES (?, 'P1', '2020-02-01', 'HISTORY', 'OPEN', 'ORAT', 120.0, 180.0)",
            (vid,),
        )
    con.execute(
        "INSERT INTO well_events (version_id, well_name, event_date, mode, status, control, oil_rate, bhp) "
        "VALUES (?, 'P1', '2021-01-01', 'PREDICTION', 'OPEN', 'ORAT', 100.0, 150.0)",
        (vid,),
    )
    con.execute(
        "INSERT INTO well_econ_limits (version_id, well_name, min_oil_rate, max_wct, workover) "
        "VALUES (?, 'P1', 5.0, 0.95, 'CON')",
        (vid,),
    )
    con.commit()
    return vid


def test_read_well_qc_dataset_populated_with_qc_summary(cfg, tmp_path):
    con = db.connect(cfg.database)
    try:
        vid = _seed_well_model(con, with_trajectory=True, with_history=True, with_geo=True)
        qc_path = tmp_path / "qc_summary.json"
        qc_path.write_text(json.dumps({
            "findings": [
                {"area": "trajectory", "check": "md_monotonic", "status": "pass", "detail": "ok"},
                {"area": "completions", "check": "contact_proximity", "status": "warn", "detail": "P1 near OWC"},
            ]
        }))
        ds = WQD.read_well_qc_dataset(con, vid, qc_summary_path=qc_path)
    finally:
        con.close()

    assert ds["schema"] == {"name": SCHEMA_NAME, "version": SCHEMA_VERSION}
    assert set(ds.keys()) == set(contract.COMMANDS["well qc-data"]["json"])
    assert ds["revision"]["version_id"] == vid
    assert ds["revision"]["model_name"] == "W1"
    assert ds["revision"]["geo_revision"]["model_name"] == "G1"
    assert ds["revision"]["assumptions"] == ["Standard BHP limit"]
    assert ds["stored_source_fingerprint"].startswith("arsnt.well_qc_source.v1:")

    assert ds["counts"]["wells"] == 2
    assert ds["counts"]["producers"] == 1
    assert ds["counts"]["injectors"] == 1
    assert ds["counts"]["groups"] == 1
    assert ds["counts"]["trajectory_stations"] == 3
    assert ds["counts"]["wells_with_trajectory"] == 1
    assert ds["counts"]["completions"] == 2
    assert ds["counts"]["history_events"] == 1
    assert ds["counts"]["prediction_events"] == 1
    assert ds["counts"]["econ_limits"] == 1
    assert ds["counts"]["findings_total"] == 2
    assert ds["counts"]["findings_by_status"] == {"pass": 1, "warn": 1, "fail": 0, "other": 0}

    by_name = {s["well_name"]: s for s in ds["well_summaries"]}
    assert by_name["P1"]["coordinate_mode"] == "trajectory_and_ijk"
    assert by_name["P1"]["has_trajectory"] is True
    assert by_name["P1"]["trajectory_station_count"] == 3
    assert by_name["P1"]["has_econ_limits"] is True
    assert by_name["I1"]["coordinate_mode"] == "ijk_only"
    assert by_name["I1"]["open_completion_count"] == 0

    assert ds["qc_summary"]["status"] == "available"
    assert "recorded_qc_summary_not_available" not in ds["scope_gaps"]
    assert ds["engineering_eligibility"] == {
        "read_only_inspection_only": True,
        "human_approval_required": True,
        "replaces_qc_or_simulator_validation": False,
    }


def test_read_well_qc_dataset_ijk_only_and_missing_qc_summary(cfg):
    con = db.connect(cfg.database)
    try:
        vid = _seed_well_model(con, with_trajectory=False, with_history=False, with_geo=True)
        ds1 = WQD.read_well_qc_dataset(con, vid, qc_summary_path=None)
        ds2 = WQD.read_well_qc_dataset(con, vid, qc_summary_path=None)
        assert ds1["stored_source_fingerprint"] == ds2["stored_source_fingerprint"]

        # Mutating a stored row changes the fingerprint
        con.execute("UPDATE wells SET ref_depth = 2010.0 WHERE version_id = ? AND well_name = 'P1'", (vid,))
        con.commit()
        ds3 = WQD.read_well_qc_dataset(con, vid, qc_summary_path=None)
    finally:
        con.close()

    assert ds1["revision"]["geo_revision"]["model_name"] == "G1"
    assert ds1["qc_summary"]["status"] == "not_available"
    assert ds1["qc_summary"]["findings"] == []
    assert "no_stored_trajectory_stations" in ds1["scope_gaps"]
    assert "no_stored_history_events" in ds1["scope_gaps"]
    assert "recorded_qc_summary_not_available" in ds1["scope_gaps"]
    assert ds3["stored_source_fingerprint"] != ds1["stored_source_fingerprint"]


def test_cli_well_qc_data_strictly_read_only_and_matches_contract(cfg, tmp_path, capsys):
    con = db.connect(cfg.database)
    try:
        vid = _seed_well_model(con, with_trajectory=True, with_history=True, with_geo=True)
    finally:
        con.close()

    qc_dir = runner.qc_dir(cfg.file_store, "W1", 1, kind="well", version_id=vid)
    qc_dir.mkdir(parents=True, exist_ok=True)
    (qc_dir / "qc_summary.json").write_text(json.dumps({
        "findings": [{"area": "wells", "check": "names", "status": "pass", "detail": "ok"}]
    }))

    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    before_sha = hashlib.sha256(cfg.database.read_bytes()).hexdigest()

    main(["--config", str(toml), "well", "qc-data", str(vid), "--json"])
    out = json.loads(capsys.readouterr().out)
    after_sha = hashlib.sha256(cfg.database.read_bytes()).hexdigest()

    assert after_sha == before_sha
    assert set(out.keys()) == set(contract.COMMANDS["well qc-data"]["json"])
    assert out["schema"] == contract.COMMANDS["well qc-data"]["dataset_schema"]
    assert out["qc_summary"]["status"] == "available"

    # Non-existent version fails cleanly with exit 1 and message on stderr
    with pytest.raises(SystemExit) as exc:
        main(["--config", str(toml), "well", "qc-data", "9999", "--json"])
    assert exc.value.code == 1
    assert "not found" in capsys.readouterr().err


def test_well_checks_pass_on_consistent_model(cfg):
    con = db.connect(cfg.database)
    try:
        vid = _seed_well_model(con, with_trajectory=True, with_history=True, with_geo=True)
        ds = WQD.read_well_qc_dataset(con, vid, qc_summary_path=None)
    finally:
        con.close()

    wc = ds["well_checks"]
    assert wc["status"] == "available"
    assert wc["counts"]["fail"] == 0
    assert wc["counts"]["warn"] == 0
    assert wc["counts"]["pass"] >= 5
    assert "well_consistency_check_failures" not in ds["scope_gaps"]


def test_well_checks_detect_trajectory_completion_and_control_violations(cfg):
    con = db.connect(cfg.database)
    try:
        vid = _seed_well_model(con, with_trajectory=True, with_history=True, with_geo=True)
        # 1. Trajectory violation: TVD > MD on P1
        con.execute(
            "INSERT INTO well_trajectory (version_id, well_name, md, x, y, tvd) "
            "VALUES (?, 'P1', 2200.0, 112.0, 218.0, 2250.0)",
            (vid,),
        )
        # 2. Completion MD out of trajectory range + IJK outside 10x10x5 grid on P1
        con.execute(
            "INSERT INTO well_completions "
            "(version_id, well_name, event_date, state, top_md, bottom_md, i, j, k1, k2, diameter, skin) "
            "VALUES (?, 'P1', '2020-01-02', 'OPEN', 2150.0, 2500.0, 12, 3, 1, 6, 0.2, 0.0)",
            (vid,),
        )
        # 3. Injector with producer-only control (ORAT)
        con.execute(
            "INSERT INTO well_events (version_id, well_name, event_date, mode, status, control, oil_rate, bhp) "
            "VALUES (?, 'I1', '2020-03-01', 'PREDICTION', 'OPEN', 'ORAT', 10.0, 250.0)",
            (vid,),
        )
        con.commit()
        ds = WQD.read_well_qc_dataset(con, vid, qc_summary_path=None)
    finally:
        con.close()

    wc = ds["well_checks"]
    assert wc["status"] == "available"
    assert wc["counts"]["fail"] >= 4
    assert "well_consistency_check_failures" in ds["scope_gaps"]
    failed_checks = {(c["well_name"], c["check"]) for c in wc["checks"] if c["status"] == "fail"}
    assert ("P1", "tvd_le_md") in failed_checks
    assert ("P1", "completion_md_bounds") in failed_checks
    assert ("P1", "completion_ijk_bounds") in failed_checks
    assert ("I1", "event_control_consistency") in failed_checks


def test_evaluate_well_checks_duplicate_md_and_empty_wells():
    empty = WQD.evaluate_well_checks({"wells": [], "well_trajectory": [], "well_completions": [], "well_events": []})
    assert empty["status"] == "not_available"
    assert empty["counts"] == {"pass": 0, "warn": 0, "fail": 0}

    dup = WQD.evaluate_well_checks({
        "wells": [{"well_name": "P1", "well_type": "PRODUCER"}],
        "well_trajectory": [
            {"well_name": "P1", "md": 100.0, "tvd": 100.0},
            {"well_name": "P1", "md": 100.0, "tvd": 100.0},
        ],
        "well_completions": [],
        "well_events": [
            {"well_name": "P1", "status": "OPEN", "control": "RATE", "oil_rate": 50.0},
            {"well_name": "GHOST", "status": "OPEN", "control": "ORAT", "oil_rate": 10.0},
        ],
    })
    assert dup["status"] == "available"
    by_check = {(c["well_name"], c["check"]): c["status"] for c in dup["checks"]}
    assert by_check[("P1", "md_monotonic")] == "fail"
    assert by_check[("P1", "event_control_consistency")] == "warn"
    assert by_check[(None, "event_well_reference")] == "fail"


def test_evaluate_well_checks_diameter_and_duplicate_events():
    res = WQD.evaluate_well_checks({
        "wells": [{"well_name": "P1", "well_type": "PRODUCER"}],
        "well_trajectory": [],
        "well_completions": [
            {"well_name": "P1", "i": 1, "j": 1, "k1": 1, "k2": 1, "diameter": 0.0},
        ],
        "well_events": [
            {"well_name": "P1", "event_date": "2025-01-01", "mode": "HISTORY", "status": "OPEN", "control": "ORAT", "oil_rate": 100.0},
            {"well_name": "P1", "event_date": "2025-01-01", "mode": "HISTORY", "status": "OPEN", "control": "ORAT", "oil_rate": 120.0},
        ],
    })
    by_check = {(c["well_name"], c["check"]): c["status"] for c in res["checks"]}
    assert by_check[("P1", "completion_diameter_positive")] == "fail"
    assert by_check[("P1", "event_date_uniqueness")] == "warn"


