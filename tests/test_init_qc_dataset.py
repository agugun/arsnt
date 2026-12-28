"""Tests for #522 / #441: read-only versioned initialization & FIP QA/QC dataset (arsnt deck qc-data <deck_id> --json)."""
from __future__ import annotations

import hashlib
import json

import pytest

from arsnt import contract
from arsnt.cli import main
from arsnt.core import db
from arsnt.deck.qc_data import read_workspace_init_qc_data
from arsnt.validators.init_qc_dataset import SCHEMA_NAME, SCHEMA_VERSION


def _seed_validated_deck(con, *, name: str = "SYNTH_DECK") -> int:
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
        "VALUES (?, 'Base case', '{}', ?, ?, ?, ?, 'validated', 'built')",
        (name, f_vid, g_vid, w_vid, r_vid),
    ).lastrowid
    con.commit()
    return deck_id


def _write_init_view(file_store, deck_name: str, deck_id: int, *, foip: float = 1250000.0) -> tuple[str, str]:
    folder = file_store / "init_views" / f"{deck_name}_deck{deck_id}"
    folder.mkdir(parents=True, exist_ok=True)
    payload = {
        "deck_id": deck_id,
        "deck": deck_name,
        "in_place": {"FOIP": foip, "FGIP": 45000000.0, "FWIP": 900000.0, "FPR": 250.5},
        "units": {"FOIP": "SM3", "FGIP": "SM3", "FWIP": "SM3", "FPR": "BARSA"},
        "regions": {"1": {"ROIP": foip, "RWIP": 900000.0}},
        "pressure": [240.0, 265.0],
        "hydrocarbon_pv_fraction": 0.62,
        "checks": [
            {"check": "owc_water_below", "status": "pass", "detail": "OK"},
            {"check": "goc_gas_above", "status": "warn", "detail": "Minor transition zone"},
        ],
        "made_from": {"deck_file_id": 1, "deck_sha256": "abc123", "inputs": {}, "flow_options": [], "case": {}},
    }
    text = json.dumps(payload, indent=1)
    (folder / "init_view.json").write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest(), text


def test_read_init_qc_dataset_accepted_current_and_stale_acceptance(cfg):
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con)
        sha, text = _write_init_view(cfg.file_store, "SYNTH_DECK", deck_id, foip=1250000.0)
        con.execute(
            "INSERT INTO init_reviews (deck_id, decision, reviewer, comment, init_view_sha256, view_json) "
            "VALUES (?, 'accepted', 'lead_eng', 'FIP verified', ?, ?)",
            (deck_id, sha, text),
        )
        con.commit()

    ds1 = read_workspace_init_qc_data(cfg, deck_id)
    ds2 = read_workspace_init_qc_data(cfg, deck_id)
    assert ds1 == ds2
    assert ds1["schema"] == {"name": SCHEMA_NAME, "version": SCHEMA_VERSION}
    assert ds1["deck"]["name"] == "SYNTH_DECK"
    assert len(ds1["components"]) == 4
    assert ds1["acceptance_gate"]["all_components_approved"] is True
    assert ds1["acceptance_gate"]["unit_systems"] == ["METRIC"]
    assert ds1["init_view"]["status"] == "available"
    assert ds1["init_view"]["in_place"]["FOIP"] == 1250000.0
    assert ds1["counts"]["regions"] == 1
    assert ds1["counts"]["checks"] == 2
    assert ds1["counts"]["warn_checks"] == 1
    assert ds1["init_review"]["state"] == "accepted_current"
    assert ds1["acceptance_gate"]["review_state"] == "accepted_current"
    assert "stale_init_acceptance" not in ds1["scope_gaps"]

    # Mutate init_view.json -> hash mismatch must flag stale_acceptance
    new_sha, _ = _write_init_view(cfg.file_store, "SYNTH_DECK", deck_id, foip=1300000.0)
    assert new_sha != sha
    ds_stale = read_workspace_init_qc_data(cfg, deck_id)
    assert ds_stale["init_review"]["state"] == "stale_acceptance"
    assert ds_stale["acceptance_gate"]["view_sha256"] == new_sha
    assert ds_stale["acceptance_gate"]["accepted_sha256"] == sha
    assert "stale_init_acceptance" in ds_stale["scope_gaps"]


def test_read_init_qc_dataset_missing_view_and_rejected(cfg):
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con, name="NO_VIEW_DECK")
        con.execute(
            "INSERT INTO init_reviews (deck_id, decision, reviewer, comment, init_view_sha256, view_json) "
            "VALUES (?, 'rejected', 'lead_eng', 'OWC mismatch', 'deadbeef', '{}')",
            (deck_id,),
        )
        con.commit()

    ds = read_workspace_init_qc_data(cfg, deck_id)
    assert ds["init_view"]["status"] == "not_available"
    assert ds["init_review"]["state"] == "rejected"
    assert "init_view_unavailable" in ds["scope_gaps"]


def test_cli_deck_qc_data_readonly_and_errors(cfg, capsys, tmp_path):
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con)

    toml = tmp_path / "arsnt.toml"
    toml.write_text(
        f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n',
        encoding="utf-8",
    )

    before = hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    main(["--config", str(toml), "deck", "qc-data", str(deck_id), "--json"])
    out = capsys.readouterr().out
    after = hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    assert before == after

    payload = json.loads(out)
    assert payload["schema"] == {"name": SCHEMA_NAME, "version": SCHEMA_VERSION}
    assert payload["deck"]["id"] == deck_id
    assert payload["init_review"]["state"] == "pending"

    with pytest.raises(SystemExit) as exc:
        main(["--config", str(toml), "deck", "qc-data", "99999", "--json"])
    assert exc.value.code == 1
    assert "not found" in capsys.readouterr().err

    with pytest.raises(SystemExit) as exc:
        main(["--config", str(toml), "deck", "qc-data", "0", "--json"])
    assert exc.value.code == 1
    assert "positive integer" in capsys.readouterr().err


def test_contract_declares_deck_qc_data():
    cmd = contract.COMMANDS["deck qc-data"]
    assert cmd["args"] == "<deck_id> --json"
    assert cmd["dataset_schema"] == {"name": SCHEMA_NAME, "version": SCHEMA_VERSION}
    for key in (
        "schema", "deck", "components", "stored_source_fingerprint", "init_view",
        "fip_reconciliation", "init_review", "counts", "scope_gaps", "acceptance_gate",
    ):
        assert key in cmd["json"]


def test_fip_reconciliation_closed_mismatch_and_missing(cfg):
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con, name="FIP_DECK")

    folder = cfg.file_store / "init_views" / f"FIP_DECK_deck{deck_id}"
    folder.mkdir(parents=True, exist_ok=True)
    view_file = folder / "init_view.json"

    # 1. Missing init_view.json
    ds_miss = read_workspace_init_qc_data(cfg, deck_id)
    assert ds_miss["fip_reconciliation"]["status"] == "not_available"
    assert ds_miss["fip_reconciliation"]["all_closed"] is None

    # 2. Closed multi-region FIP (region 1 + region 2 == field total)
    view_file.write_text(json.dumps({
        "in_place": {"FOIP": 1000.0, "FWIP": 500.0},
        "units": {"FOIP": "SM3", "FWIP": "SM3"},
        "regions": {"1": {"ROIP": 600.0, "RWIP": 300.0}, "2": {"ROIP": 400.0, "RWIP": 200.0}},
    }), encoding="utf-8")
    ds_c = read_workspace_init_qc_data(cfg, deck_id)
    rec_c = ds_c["fip_reconciliation"]
    assert rec_c["status"] == "available"
    assert rec_c["all_closed"] is True
    assert len(rec_c["phases"]) == 2
    assert "regional_fip_closure_mismatch" not in ds_c["scope_gaps"]
    assert "independent_fip_reconciliation_not_evaluated" in ds_c["scope_gaps"]

    # 3. Mismatched regional FIP (ROIP sums to 900 vs FOIP 1000 -> 10% delta)
    view_file.write_text(json.dumps({
        "in_place": {"FOIP": 1000.0},
        "units": {"FOIP": "SM3"},
        "regions": {"1": {"ROIP": 500.0}, "2": {"ROIP": 400.0}},
    }), encoding="utf-8")
    ds_m = read_workspace_init_qc_data(cfg, deck_id)
    rec_m = ds_m["fip_reconciliation"]
    assert rec_m["status"] == "available"
    assert rec_m["all_closed"] is False
    assert rec_m["phases"][0]["abs_delta"] == pytest.approx(-100.0)
    assert rec_m["phases"][0]["rel_delta"] == pytest.approx(0.1)
    assert rec_m["phases"][0]["closed"] is False
    assert "regional_fip_closure_mismatch" in ds_m["scope_gaps"]


def test_deck_checks_pass_warn_and_failures(cfg, tmp_path):
    from arsnt.validators.init_qc_dataset import evaluate_deck_checks

    assert "deck_checks" in contract.COMMANDS["deck qc-data"]["json"]

    # All approved, uniform units, non-negative FIP, accepted_current -> all pass
    ok = evaluate_deck_checks(
        components=[
            {"kind": "fluid", "status": "approved", "unit_system": "METRIC"},
            {"kind": "geo", "status": "approved", "unit_system": "METRIC"},
        ],
        init_view={
            "status": "available",
            "in_place": {"FOIP": 1000.0, "FPR": 250.0},
            "regions": [{"region": 1, "ROIP": 1000.0}],
        },
        review_state="accepted_current",
    )
    assert ok["status"] == "available"
    assert ok["counts"] == {"pass": 4, "warn": 0, "fail": 0}

    # Mixed units, unapproved component, negative FIP, stale acceptance -> 4 failures
    bad = evaluate_deck_checks(
        components=[
            {"kind": "fluid", "status": "draft", "unit_system": "METRIC"},
            {"kind": "geo", "status": "approved", "unit_system": "FIELD"},
        ],
        init_view={
            "status": "available",
            "in_place": {"FOIP": -50.0, "FPR": 250.0},
            "regions": [{"region": 1, "ROIP": 100.0}],
        },
        review_state="stale_acceptance",
    )
    assert bad["counts"]["fail"] == 4
    failed = {c["check"] for c in bad["checks"] if c["status"] == "fail"}
    assert failed == {
        "components_approved",
        "unit_system_uniformity",
        "fip_non_negative",
        "acceptance_hash_freshness",
    }

    # DB-backed deck with negative FOIP flags deck_consistency_check_failures
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con, name="CHK_DECK")
    folder = cfg.file_store / "init_views" / f"CHK_DECK_deck{deck_id}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "init_view.json").write_text(
        json.dumps({"in_place": {"FOIP": -10.0}, "units": {"FOIP": "SM3"}}),
        encoding="utf-8",
    )
    ds = read_workspace_init_qc_data(cfg, deck_id)
    assert ds["deck_checks"]["counts"]["fail"] >= 1
    assert "deck_consistency_check_failures" in ds["scope_gaps"]




def test_a_view_that_no_longer_describes_the_deck_says_so(cfg, monkeypatch):
    """#622: deck qc-data asks the acceptance's own check (init_review.not_the_decks) whether the view still describes
    the deck; when it doesn't, the view says why and the scope gap and the gate say so too."""
    from arsnt.deck import init_review
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con)
    _write_init_view(cfg.file_store, "SYNTH_DECK", deck_id)
    seen = []

    def check(cfg_, con_, deck_, view, sha):
        seen.append((deck_, sha, view.get("made_from")))
        return why
    monkeypatch.setattr(init_review, "not_the_decks", check)
    why = None
    ds = read_workspace_init_qc_data(cfg, deck_id)
    assert seen[0][0] == deck_id and seen[0][1] == ds["init_view"]["view_sha256"] and seen[0][2]["deck_sha256"]
    assert ds["init_view"]["current"] is True and ds["init_view"]["not_current_reason"] is None
    assert ds["acceptance_gate"]["view_current"] is True and "init_view_not_current" not in ds["scope_gaps"]
    why = "its deck file changed"
    ds = read_workspace_init_qc_data(cfg, deck_id)
    assert ds["init_view"]["current"] is False and ds["init_view"]["not_current_reason"] == why
    assert ds["acceptance_gate"]["view_current"] is False and "init_view_not_current" in ds["scope_gaps"]


def test_no_view_is_neither_current_nor_not(cfg):
    with db.connect(cfg.database) as con:
        deck_id = _seed_validated_deck(con)
    ds = read_workspace_init_qc_data(cfg, deck_id)
    assert ds["init_view"]["current"] is None and ds["acceptance_gate"]["view_current"] is None
    assert "init_view_not_current" not in ds["scope_gaps"] and "init_view_unavailable" in ds["scope_gaps"]
