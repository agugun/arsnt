"""Tests for #518 / #442: read-only versioned simulation run QA/QC dataset (arsnt results qc-data <run_id> --json)."""
from __future__ import annotations

import hashlib
import json

import pytest

from arsnt import contract
from arsnt.cli import main
from arsnt.core import db
from arsnt.sim.qc_data import read_workspace_sim_qc_data
from arsnt.validators.sim_qc_dataset import SCHEMA_NAME, SCHEMA_VERSION


def _seed_deck(con, prepare_geo=None) -> int:
    """A ready deck on approved fluid, geo, well and res versions. prepare_geo(con, geo_version_id), if given, sets
    up the geo version before it is approved (approved versions are immutable)."""
    fm_id = con.execute("INSERT INTO fluid_models (name) VALUES ('F1')").lastrowid
    f_vid = con.execute(
        "INSERT INTO fluid_model_versions (fluid_model_id, version, status, unit_system, model_type, phases) "
        "VALUES (?, 1, 'draft', 'METRIC', 'black_oil', 'OIL,WATER,GAS')",
        (fm_id,),
    ).lastrowid

    gm_id = con.execute("INSERT INTO geo_models (name) VALUES ('G1')").lastrowid
    g_vid = con.execute(
        "INSERT INTO geo_model_versions (geo_model_id, version, status, unit_system, grid_type, nx, ny, nz) "
        "VALUES (?, 1, 'draft', 'METRIC', 'cartesian', 5, 5, 2)",
        (gm_id,),
    ).lastrowid

    if prepare_geo is not None:
        prepare_geo(con, g_vid)

    wm_id = con.execute("INSERT INTO well_models (name) VALUES ('W1')").lastrowid
    w_vid = con.execute(
        "INSERT INTO well_model_versions (well_model_id, version, status, unit_system, geo_version_id, start_date, origin) "
        "VALUES (?, 1, 'draft', 'METRIC', ?, '2025-01-01', 'built')",
        (wm_id, g_vid),
    ).lastrowid

    rm_id = con.execute("INSERT INTO res_models (name) VALUES ('R1')").lastrowid
    r_vid = con.execute(
        "INSERT INTO res_model_versions (res_model_id, version, status, unit_system, geo_version_id) "
        "VALUES (?, 1, 'draft', 'METRIC', ?)",
        (rm_id, g_vid),
    ).lastrowid

    rep_id = con.execute(
        "INSERT INTO files (path, sha256, kind, size_bytes) VALUES ('qc/report.html', '0000', 'qc_report', 10)"
    ).lastrowid
    for kind, vid in (("fluid", f_vid), ("geo", g_vid), ("well", w_vid), ("res", r_vid)):
        con.execute(
            f"UPDATE {kind}_model_versions SET status = 'qc_ready', qc_json = '{{}}', qc_report_file_id = ? WHERE id = ?",
            (rep_id, vid),
        )
        con.execute(
            "INSERT INTO approvals (model_kind, version_id, decision, reviewer, comment, qc_report_file_id) "
            "VALUES (?, ?, 'approved', 'tester', 'ok', ?)",
            (kind, vid, rep_id),
        )

    deck_id = con.execute(
        "INSERT INTO decks (name, requirement_text, spec_json, fluid_version_id, geo_version_id, well_version_id, res_version_id, status, origin) "
        "VALUES ('SYNTH_DECK', 'Base case', '{}', ?, ?, ?, ?, 'ready', 'built')",
        (f_vid, g_vid, w_vid, r_vid),
    ).lastrowid
    con.commit()
    return deck_id


def _seed_run(
    con,
    deck_id: int,
    *,
    status: str = "done",
    returncode: int | None = 0,
    out_dir: str = "/nonexistent/out",
    log_path: str | None = None,
    with_results: bool = True,
) -> int:
    run_id = con.execute(
        "INSERT INTO runs (deck_id, status, engine, out_dir, returncode, log_path, smspec_path, note) "
        "VALUES (?, ?, 'flow', ?, ?, ?, ?, 'test run')",
        (deck_id, status, out_dir, returncode, log_path, None),
    ).lastrowid
    if with_results:
        con.executemany(
            "INSERT INTO results (run_id, vector, time_days, value) VALUES (?, ?, ?, ?)",
            [
                (run_id, "FOPR", 0.0, 0.0),
                (run_id, "FOPR", 30.0, 500.0),
                (run_id, "FOPR", 60.0, 480.0),
                (run_id, "WBHP:P1", 30.0, 180.0),
                (run_id, "WBHP:P1", 60.0, 172.5),
                (run_id, "GOPR:GPROD", 30.0, 500.0),
            ],
        )
    con.commit()
    return run_id


def test_read_sim_qc_dataset_done_run_with_log_and_artifacts(cfg, tmp_path):
    out_dir = tmp_path / "run_1"
    out_dir.mkdir()
    (out_dir / "CASE.SMSPEC").write_bytes(b"smspec")
    (out_dir / "CASE.UNSMRY").write_bytes(b"unsmry-data")
    (out_dir / "CASE.UNRST").write_bytes(b"unrst-data")
    (out_dir / "README.txt").write_text("ignored", encoding="utf-8")
    log_file = out_dir / "run.log"
    log_file.write_text(
        "Report step 1/2 at day 30.0/60.0, date = 2025-01-31\n"
        "Report step 2/2 at day 60.0/60.0, date = 2025-03-02\n"
        "Simulation time: 1.25 s\n"
        "End of simulation\n",
        encoding="utf-8",
    )

    with db.connect(cfg.database) as con:
        deck_id = _seed_deck(con)
        run_id = _seed_run(con, deck_id, status="done", returncode=0, out_dir=str(out_dir), log_path=str(log_file))

    ds1 = read_workspace_sim_qc_data(cfg, run_id)
    ds2 = read_workspace_sim_qc_data(cfg, run_id)

    assert ds1 == ds2
    assert ds1["schema"] == {"name": SCHEMA_NAME, "version": SCHEMA_VERSION}
    assert ds1["run"]["id"] == run_id
    assert ds1["run"]["status"] == "done"
    assert ds1["deck"]["name"] == "SYNTH_DECK"
    assert ds1["stored_source_fingerprint"].startswith("sha256:")

    assert ds1["counts"]["vectors"] == 3
    assert ds1["counts"]["field_vectors"] == 1
    assert ds1["counts"]["well_vectors"] == 1
    assert ds1["counts"]["group_vectors"] == 1
    assert ds1["counts"]["total_points"] == 6
    assert ds1["counts"]["output_files"] == 3

    by_vec = {v["vector"]: v for v in ds1["summary_vectors"]}
    assert by_vec["FOPR"]["scope"] == "field"
    assert by_vec["FOPR"]["value_max"] == 500.0
    assert by_vec["FOPR"]["value_last"] == 480.0
    assert by_vec["WBHP:P1"]["scope"] == "well"
    assert by_vec["WBHP:P1"]["entity"] == "P1"
    assert by_vec["GOPR:GPROD"]["scope"] == "group"

    assert ds1["log_diagnostics"]["status"] == "available"
    assert ds1["log_diagnostics"]["state"] == "finished"
    assert ds1["log_diagnostics"]["report_step"] == 2
    assert ds1["log_diagnostics"]["report_steps"] == 2
    assert ds1["log_diagnostics"]["pct"] == 100.0 and ds1["log_diagnostics"]["sim_s"] == 1.25
    assert "simulation_did_not_reach_its_end" not in ds1["scope_gaps"]
    assert ds1["log_diagnostics"]["errors"] == []

    art_names = [f["name"] for f in ds1["output_artifacts"]["files"]]
    assert art_names == ["CASE.SMSPEC", "CASE.UNRST", "CASE.UNSMRY"]
    assert "no_3d_restart_file" not in ds1["scope_gaps"]
    assert ds1["execution_vs_qc"] == {
        "execution_status": "done",
        "returncode": 0,
        "simulation_ended": True,
        "qc_evaluated": False,
        "human_review_required": True,
    }


@pytest.mark.parametrize("status, gap", [("stored", True), ("done", True), ("failed", True), ("running", False)])
def test_a_log_without_an_end_is_said_whatever_the_status(cfg, tmp_path, status, gap):
    log = tmp_path / "run.log"
    log.write_text("Report step 1/10 at day 10.0/100.0, date = 2025-01-11\n", encoding="utf-8")
    with db.connect(cfg.database) as con:
        rid = _seed_run(con, _seed_deck(con), status=status, returncode=0, log_path=str(log))
    ds = read_workspace_sim_qc_data(cfg, rid)
    assert ds["execution_vs_qc"]["simulation_ended"] is False
    assert ("simulation_did_not_reach_its_end" in ds["scope_gaps"]) is gap
    assert ds["log_diagnostics"]["pct"] == 10.0


def test_without_a_log_the_end_is_unknown(cfg):
    with db.connect(cfg.database) as con:
        rid = _seed_run(con, _seed_deck(con), status="stored")
    ds = read_workspace_sim_qc_data(cfg, rid)
    assert ds["execution_vs_qc"]["simulation_ended"] is None
    assert "simulation_did_not_reach_its_end" not in ds["scope_gaps"] and "log_file_unavailable" in ds["scope_gaps"]


def test_read_sim_qc_dataset_failed_run_and_missing_files(cfg, tmp_path):
    out_dir = tmp_path / "run_failed"
    out_dir.mkdir()
    log_file = out_dir / "run.log"
    log_file.write_text(
        "Report step 1/10 at day 10.0/100.0, date = 2025-01-11\n"
        "Error: linear solver failed to converge\n",
        encoding="utf-8",
    )

    with db.connect(cfg.database) as con:
        deck_id = _seed_deck(con)
        failed_id = _seed_run(
            con, deck_id, status="failed", returncode=1,
            out_dir=str(out_dir), log_path=str(log_file), with_results=False,
        )
        missing_id = _seed_run(
            con, deck_id, status="stored", returncode=0,
            out_dir=str(tmp_path / "does_not_exist"), log_path=None, with_results=False,
        )

    ds_fail = read_workspace_sim_qc_data(cfg, failed_id)
    assert ds_fail["execution_vs_qc"]["execution_status"] == "failed"
    assert ds_fail["execution_vs_qc"]["returncode"] == 1
    assert ds_fail["counts"]["log_errors"] == 1
    assert "no_summary_results" in ds_fail["scope_gaps"]
    assert "no_3d_restart_file" in ds_fail["scope_gaps"]

    ds_miss = read_workspace_sim_qc_data(cfg, missing_id)
    assert ds_miss["log_diagnostics"]["status"] == "not_available"
    assert ds_miss["output_artifacts"]["status"] == "not_available"
    assert "log_file_unavailable" in ds_miss["scope_gaps"]
    assert "out_dir_unavailable" in ds_miss["scope_gaps"]


def test_cli_results_qc_data_readonly_and_errors(cfg, capsys, tmp_path):
    with db.connect(cfg.database) as con:
        deck_id = _seed_deck(con)
        run_id = _seed_run(con, deck_id, out_dir=str(tmp_path / "missing"))

    toml = tmp_path / "arsnt.toml"
    toml.write_text(
        f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n',
        encoding="utf-8",
    )

    before = hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    main(["--config", str(toml), "results", "qc-data", str(run_id), "--json"])
    out = capsys.readouterr().out
    after = hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    assert before == after

    payload = json.loads(out)
    assert payload["schema"] == {"name": SCHEMA_NAME, "version": SCHEMA_VERSION}
    assert payload["run"]["id"] == run_id

    # Nonexistent run -> exit 1 with stderr diagnostic
    with pytest.raises(SystemExit) as exc:
        main(["--config", str(toml), "results", "qc-data", "99999", "--json"])
    assert exc.value.code == 1
    assert "not found" in capsys.readouterr().err

    # Invalid run_id <= 0 -> exit 1
    with pytest.raises(SystemExit) as exc:
        main(["--config", str(toml), "results", "qc-data", "0", "--json"])
    assert exc.value.code == 1
    assert "positive integer" in capsys.readouterr().err


def test_contract_declares_results_qc_data():
    cmd = contract.COMMANDS["results qc-data"]
    assert cmd["args"] == "<run_id> --json"
    assert cmd["dataset_schema"] == {"name": SCHEMA_NAME, "version": SCHEMA_VERSION}
    for key in (
        "schema", "run", "deck", "stored_source_fingerprint", "summary_vectors",
        "series", "log_diagnostics", "numerical_diagnostics", "output_artifacts",
        "counts", "scope_gaps", "execution_vs_qc",
    ):
        assert key in cmd["json"]


def test_numerical_diagnostics_full_partial_and_missing(cfg, tmp_path):
    out_full = tmp_path / "run_full"
    out_full.mkdir()
    full_log = out_full / "run.log"
    full_log.write_text(
        "Report step 1/2 at day 30.0/60.0, date = 2025-01-31\n"
        "Chopping time step due to convergence failure\n"
        "Reducing time step size\n"
        "Report step 2/2 at day 60.0/60.0, date = 2025-03-02\n"
        "Total time steps:          24\n"
        "Total nonlinear iterations: 68\n"
        "Total linear iterations:    412\n"
        "Number of failed time steps: 2\n"
        "Solver time:               3.45 s\n"
        "End of simulation\n",
        encoding="utf-8",
    )

    out_partial = tmp_path / "run_partial"
    out_partial.mkdir()
    partial_log = out_partial / "run.log"
    partial_log.write_text("Report step 1/2 at day 30.0/60.0, date = 2025-01-31\n", encoding="utf-8")

    with db.connect(cfg.database) as con:
        deck_id = _seed_deck(con)
        id_full = _seed_run(con, deck_id, status="done", out_dir=str(out_full), log_path=str(full_log))
        id_partial = _seed_run(con, deck_id, status="running", out_dir=str(out_partial), log_path=str(partial_log))
        id_missing = _seed_run(con, deck_id, status="stored", out_dir=str(out_partial), log_path=None)

    ds_full = read_workspace_sim_qc_data(cfg, id_full)
    nd = ds_full["numerical_diagnostics"]
    assert nd["status"] == "available"
    assert nd["total_time_steps"] == 24
    assert nd["nonlinear_iterations"] == 68
    assert nd["linear_iterations"] == 412
    assert nd["failed_time_steps"] == 2
    assert nd["timestep_cuts"] == 2
    assert nd["solver_time_s"] == 3.45
    assert len(nd["convergence_warnings"]) == 1
    assert ds_full["counts"]["convergence_warnings"] == 1
    assert "numerical_convergence_not_evaluated" not in ds_full["scope_gaps"]

    ds_partial = read_workspace_sim_qc_data(cfg, id_partial)
    assert ds_partial["numerical_diagnostics"]["status"] == "partial"
    assert "numerical_convergence_not_evaluated" in ds_partial["scope_gaps"]

    ds_missing = read_workspace_sim_qc_data(cfg, id_missing)
    assert ds_missing["numerical_diagnostics"]["status"] == "not_available"
    assert "numerical_convergence_not_evaluated" in ds_missing["scope_gaps"]


def test_summary_checks_pass_fail_and_not_available(cfg, tmp_path):
    from arsnt.validators.sim_qc_dataset import evaluate_summary_checks

    assert "summary_checks" in contract.COMMANDS["results qc-data"]["json"]

    # Empty series -> not_available
    empty = evaluate_summary_checks({})
    assert empty["status"] == "not_available"
    assert empty["counts"] == {"pass": 0, "warn": 0, "fail": 0}

    # Consistent series -> all pass
    ok = evaluate_summary_checks({
        "FOPT": {"time_days": [0.0, 30.0, 60.0], "values": [0.0, 15000.0, 29400.0]},
        "FOPR": {"time_days": [0.0, 30.0, 60.0], "values": [0.0, 500.0, 480.0]},
        "FPR": {"time_days": [0.0, 30.0, 60.0], "values": [250.0, 245.0, 240.0]},
        "WBHP:P1": {"time_days": [30.0, 60.0], "values": [180.0, 175.0]},
        "FWCT": {"time_days": [0.0, 30.0, 60.0], "values": [0.0, 0.12, 0.25]},
    })
    assert ok["status"] == "available"
    assert ok["counts"]["fail"] == 0
    assert ok["counts"]["pass"] == 6

    # Violations: decreasing FOPT, negative FOPR, negative FPR, FWCT > 1
    bad = evaluate_summary_checks({
        "FOPT": {"time_days": [0.0, 30.0, 60.0], "values": [0.0, 15000.0, 14000.0]},
        "FOPR": {"time_days": [0.0, 30.0], "values": [500.0, -5.0]},
        "FPR": {"time_days": [0.0, 30.0], "values": [250.0, -1.0]},
        "FWCT": {"time_days": [0.0, 30.0], "values": [0.1, 1.25]},
    })
    assert bad["status"] == "available"
    assert bad["counts"]["fail"] == 4
    failed = {(c["vector"], c["check"]) for c in bad["checks"] if c["status"] == "fail"}
    assert failed == {
        ("FOPT", "cumulative_monotonic"),
        ("FOPR", "non_negative_volumes_and_rates"),
        ("FPR", "pressure_non_negative"),
        ("FWCT", "water_cut_bounds"),
    }

    # DB-backed dataset flags scope_gaps when a summary check fails
    with db.connect(cfg.database) as con:
        deck_id = _seed_deck(con)
        run_id = _seed_run(con, deck_id, out_dir=str(tmp_path / "missing"), with_results=False)
        con.executemany(
            "INSERT INTO results (run_id, vector, time_days, value) VALUES (?, ?, ?, ?)",
            [
                (run_id, "FOPT", 0.0, 100.0),
                (run_id, "FOPT", 30.0, 90.0),
            ],
        )
        con.commit()
    ds = read_workspace_sim_qc_data(cfg, run_id)
    assert ds["summary_checks"]["counts"]["fail"] == 1
    assert "summary_consistency_check_failures" in ds["scope_gaps"]
    assert ds["execution_vs_qc"]["qc_evaluated"] is False


def test_summary_checks_well_level_vectors():
    from arsnt.validators.sim_qc_dataset import evaluate_summary_checks

    ok = evaluate_summary_checks({
        "WOPT:P1": {"time_days": [0.0, 30.0], "values": [0.0, 5000.0]},
        "WOPR:P1": {"time_days": [0.0, 30.0], "values": [0.0, 180.0]},
        "WWCT:P1": {"time_days": [0.0, 30.0], "values": [0.0, 0.35]},
    })
    assert ok["status"] == "available"
    assert ok["counts"] == {"pass": 4, "warn": 0, "fail": 0}

    bad = evaluate_summary_checks({
        "WOPT:P1": {"time_days": [0.0, 30.0], "values": [5000.0, 4900.0]},
        "WOPR:P1": {"time_days": [0.0, 30.0], "values": [100.0, -2.0]},
        "WWCT:P1": {"time_days": [0.0, 30.0], "values": [0.2, 1.15]},
    })
    assert bad["counts"]["fail"] == 3
    failed = {(c["vector"], c["check"]) for c in bad["checks"] if c["status"] == "fail"}
    assert failed == {
        ("WOPT:P1", "cumulative_monotonic"),
        ("WOPR:P1", "non_negative_volumes_and_rates"),
        ("WWCT:P1", "water_cut_bounds"),
    }


def test_material_balance_closed_imbalanced_aquifer_and_not_tested():
    from arsnt.validators.sim_qc_dataset import evaluate_material_balance

    # Closed 3-phase balance including water injection (FWIT) and aquifer influx (FAQT)
    closed = evaluate_material_balance({
        "FOIP": {"time_days": [0.0, 30.0, 60.0], "values": [100000.0, 95000.0, 90000.0]},
        "FOPT": {"time_days": [0.0, 30.0, 60.0], "values": [0.0, 5000.0, 10000.0]},
        "FWIP": {"time_days": [0.0, 30.0, 60.0], "values": [50000.0, 51500.0, 53000.0]},
        "FWPT": {"time_days": [0.0, 30.0, 60.0], "values": [0.0, 1000.0, 2000.0]},
        "FWIT": {"time_days": [0.0, 30.0, 60.0], "values": [0.0, 2000.0, 4000.0]},
        "FAQT": {"time_days": [0.0, 30.0, 60.0], "values": [0.0, 500.0, 1000.0]},
        "FGIP": {"time_days": [0.0, 30.0, 60.0], "values": [200000.0, 192000.0, 184000.0]},
        "FGPT": {"time_days": [0.0, 30.0, 60.0], "values": [0.0, 10000.0, 20000.0]},
        "FGIT": {"time_days": [0.0, 30.0, 60.0], "values": [0.0, 2000.0, 4000.0]},
    })
    assert closed["status"] == "available"
    assert closed["counts"] == {"pass": 3, "fail": 0, "not_tested": 0}
    by_phase = {p["phase"]: p for p in closed["phases"]}
    assert by_phase["oil"]["max_abs_residual"] == pytest.approx(0.0)
    assert by_phase["water"]["influx_vector"] == "FAQT"
    assert by_phase["water"]["max_abs_residual"] == pytest.approx(0.0)
    assert by_phase["gas"]["max_abs_residual"] == pytest.approx(0.0)

    # Imbalanced oil (>0.1% tolerance) + missing water/gas -> partial, 1 fail, 2 not_tested (never pass)
    imbalanced = evaluate_material_balance({
        "FOIP": {"time_days": [0.0, 30.0], "values": [100000.0, 90000.0]},
        "FOPT": {"time_days": [0.0, 30.0], "values": [0.0, 5000.0]},
    })
    assert imbalanced["status"] == "partial"
    assert imbalanced["counts"] == {"pass": 0, "fail": 1, "not_tested": 2}
    oil = next(p for p in imbalanced["phases"] if p["phase"] == "oil")
    assert oil["status"] == "fail"
    assert oil["max_abs_residual"] == pytest.approx(5000.0)
    assert oil["max_rel_residual"] == pytest.approx(0.05)


def test_numerical_diagnostics_step_series_and_cnv_mb(tmp_path):
    from arsnt.validators.sim_qc_dataset import inspect_numerical_diagnostics

    log = tmp_path / "run.log"
    log.write_text(
        "Report step 1/3 at day 10.0/60.0, date = 2025-01-11\n"
        "  CNV = 1.2e-4  MB = 3.5e-7\n"
        "Report step 2/3 at day 30.0/60.0, date = 2025-01-31\n"
        "  CNV = 2.5e-4  MB = 8.0e-7\n"
        "Report step 3/3 at day 60.0/60.0, date = 2025-03-02\n"
        "Total time steps: 15\n",
        encoding="utf-8",
    )
    diag = inspect_numerical_diagnostics(str(log))
    assert diag["status"] == "available"
    assert len(diag["step_series"]) == 3
    assert [s["dt_days"] for s in diag["step_series"]] == [10.0, 20.0, 30.0]
    assert diag["cnv_max"] == pytest.approx(2.5e-4)
    assert diag["mb_max"] == pytest.approx(8.0e-7)


def test_results_qc_data_includes_operational_controls_and_history_alignment(cfg, tmp_path):
    with db.connect(cfg.database) as con:
        deck_id = _seed_deck(con)
        wm_id = con.execute("INSERT INTO well_models (name) VALUES ('W_M4')").lastrowid
        g_vid = con.execute("SELECT geo_version_id FROM decks WHERE id = ?", (deck_id,)).fetchone()[0]
        w_vid = con.execute(
            "INSERT INTO well_model_versions (well_model_id, version, status, unit_system, geo_version_id, start_date, origin) "
            "VALUES (?, 1, 'draft', 'METRIC', ?, '2025-01-01', 'built')",
            (wm_id, g_vid),
        ).lastrowid
        con.execute("INSERT INTO well_groups (version_id, group_name, parent_group) VALUES (?, 'G1', 'FIELD')", (w_vid,))
        con.execute(
            "INSERT INTO wells (version_id, well_name, group_name, well_type, preferred_phase, head_i, head_j, ref_depth) "
            "VALUES (?, 'P1', 'G1', 'PRODUCER', 'OIL', 1, 1, 2000.0)",
            (w_vid,),
        )
        con.execute(
            "INSERT INTO well_events (version_id, well_name, event_date, mode, status, control, oil_rate, bhp) "
            "VALUES (?, 'P1', '2025-01-01', 'PREDICTION', 'OPEN', 'ORAT', 120.0, 150.0)",
            (w_vid,),
        )
        deck_row = con.execute(
            "SELECT fluid_version_id, geo_version_id, res_version_id FROM decks WHERE id = ?",
            (deck_id,),
        ).fetchone()
        rep_id = con.execute("SELECT id FROM files LIMIT 1").fetchone()[0]
        con.execute(
            "UPDATE well_model_versions SET status = 'qc_ready', qc_json = '{}', qc_report_file_id = ? WHERE id = ?",
            (rep_id, w_vid),
        )
        con.execute(
            "INSERT INTO approvals (model_kind, version_id, decision, reviewer, comment, qc_report_file_id) "
            "VALUES ('well', ?, 'approved', 'tester', 'ok', ?)",
            (w_vid, rep_id),
        )
        m4_deck_id = con.execute(
            "INSERT INTO decks (name, requirement_text, spec_json, fluid_version_id, geo_version_id, well_version_id, res_version_id, status, origin) "
            "VALUES ('M4_CTRL_DECK', 'M4 controls test', '{}', ?, ?, ?, ?, 'ready', 'built')",
            (deck_row["fluid_version_id"], deck_row["geo_version_id"], w_vid, deck_row["res_version_id"]),
        ).lastrowid
        run_id = _seed_run(con, m4_deck_id, out_dir=str(tmp_path / "no_out"), with_results=False)
        con.executemany(
            "INSERT INTO results (run_id, vector, time_days, value) VALUES (?, ?, ?, ?)",
            [
                (run_id, "WOPR:P1", 30.0, 100.0),
                (run_id, "WOPRH:P1", 30.0, 105.0),
                (run_id, "WBHP:P1", 30.0, 180.0),
                (run_id, "WBHPH:P1", 30.0, 175.0),
            ],
        )
        con.commit()

    before = hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    ds = read_workspace_sim_qc_data(cfg, run_id)
    assert hashlib.sha256(cfg.database.read_bytes()).hexdigest() == before

    assert ds["operational_controls"]["status"] == "available"
    assert ds["operational_controls"]["wells"][0]["well_name"] == "P1"
    assert ds["operational_controls"]["wells"][0]["status"] == "shortfall_info"

    assert ds["history_alignment"]["status"] == "available"
    assert ds["history_alignment"]["counts"]["pairs"] == 2
    assert "history_alignment_not_evaluated" not in ds["scope_gaps"]




FLOW_LOG = """
Report step  0/120 at day 0/3650, date = 01-Jan-2015

Problem: Solver convergence failure - Iteration limit reached
Timestep chopped to 0.33 days


Starting time step 0, stepsize 0.33 days, at day 0/31, date = 01-Jan-2015
 Newton its= 2, linearizations= 3 (0.0sec), linear its=  1 (0.0sec)

Problem: Solver convergence failure - Iteration limit reached
Timestep chopped to 1.9219093524995225 days

================    End of simulation     ===============

Number of timesteps:           221
  Linear solve time:             0.43 s (Wasted: 0.1 s; 28.2%)
Overall Linearizations:        663      (Wasted:   138; 20.8%)
Overall Newton Iterations:     488      (Wasted:   138; 28.3%)
Overall Linear Iterations:     625      (Wasted:   176; 28.2%)
"""


def test_flow_s_own_wording_is_read(tmp_path):
    """#825: lines of OPM Flow 2026.04's log of SPE1 with --newton-max-iterations=2; its cuts were reported as 0."""
    from arsnt.validators.sim_qc_dataset import inspect_numerical_diagnostics
    log = tmp_path / "run.log"
    log.write_text(FLOW_LOG, encoding="utf-8")
    nd = inspect_numerical_diagnostics(str(log))
    assert (nd["total_time_steps"], nd["nonlinear_iterations"], nd["linear_iterations"]) == (221, 488, 625)
    assert nd["timestep_cuts"] == 2 and len(nd["convergence_warnings"]) == 2 and nd["solver_time_s"] == 0.43
    assert nd["failed_time_steps"] is None and nd["cnv_max"] is None and nd["mb_max"] is None    # not in Flow's log


def test_a_real_run_s_totals_are_its_log_s(cfg, spe1_run):
    from pathlib import Path
    nd = read_workspace_sim_qc_data(cfg, spe1_run)["numerical_diagnostics"]
    with db.connect(cfg.database) as con:
        log = Path(con.execute("SELECT log_path FROM runs WHERE id = ?", (spe1_run,)).fetchone()[0]).read_text()
    steps = log.count("Starting time step")
    assert steps > 100 and nd["total_time_steps"] == steps and nd["nonlinear_iterations"] >= steps
    assert nd["linear_iterations"] > 0 and nd["timestep_cuts"] == log.count("Timestep chopped")
