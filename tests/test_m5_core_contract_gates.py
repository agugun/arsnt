"""Core-side M5 cross-repository contract, current-schema, and read-only release gates (#582 / #445).

Runs with pure Python stdlib (no numpy/pandas/opm required) to lock in the
Core–Studio v1.3.0 contract surface before release.
"""
from __future__ import annotations

import hashlib
import json

import pytest

from arsnt import contract
from arsnt.core import db


def test_m5_contract_identity_current_schema_and_review_api():
    desc = contract.describe()
    assert desc["contract"] == 1
    assert desc["schema"] == db.schema_version()
    assert desc["schema"] >= 27  # M5 baseline, later additive migrations are supported
    assert desc["workspace"] is None

    expected_api = {
        "GET /api/meta",
        "GET /api/comments",
        "GET /api/diff",
        "POST /api/view",
        "POST /api/locate",
        "POST /api/comments",
        "POST /api/messages",
        "POST /api/decide",
    }
    assert expected_api <= set(desc["review_api"])


@pytest.mark.parametrize(
    "cmd_name,schema_name,required_keys",
    [
        ("fluid qc-data", "arsnt.fluid_qc_dataset", {"schema", "revision", "tables", "outcomes", "scope_gaps"}),
        ("res qc-data", "arsnt.rock_qc_dataset", {"schema", "revision", "tables", "outcomes", "scope_gaps"}),
        ("well qc-data", "arsnt.well_qc_dataset", {"schema", "revision", "tables", "well_summaries", "well_checks", "scope_gaps"}),
        (
            "results qc-data",
            "arsnt.sim_qc_dataset",
            {
                "schema", "run", "deck", "summary_vectors", "series",
                "summary_checks", "material_balance", "operational_controls",
                "history_alignment", "numerical_diagnostics", "scope_gaps",
            },
        ),
        (
            "deck qc-data",
            "arsnt.init_qc_dataset",
            {"schema", "deck", "components", "init_view", "fip_reconciliation", "deck_checks", "acceptance_gate", "scope_gaps"},
        ),
    ],
)
def test_m5_all_five_qc_dataset_commands_and_additive_keys_declared(cmd_name, schema_name, required_keys):
    cmds = contract.describe()["commands"]
    assert cmd_name in cmds
    spec = cmds[cmd_name]
    assert spec["dataset_schema"] == {"name": schema_name, "version": 1}
    assert required_keys <= set(spec["json"])
    assert "0" in spec["exit"] and "1" in spec["exit"]


def test_m5_restart_state_readiness_remaster_and_resinsight_handoff_declared():
    cmds = contract.describe()["commands"]

    # Restart state slices
    rs = cmds["results state"]
    assert {"run", "files", "grid", "unit_system"} <= set(rs["json"])

    # Review readiness
    rr = cmds["review readiness"]
    assert {"kind", "version_id", "status", "legacy_review", "engineering_acceptance"} <= set(rr["json"])

    # ResInsight & Remaster handoff preserved
    ro = cmds["results open"]
    assert "--dry-run" in ro["args"]
    assert {"ok", "spoken_summary"} <= set(ro["json"])
    for name in ("remaster run", "remaster status", "remaster list", "remaster remove", "projects"):
        assert name in cmds
        assert isinstance(cmds[name]["json"], list)


def test_m5_fresh_current_schema_database_state_is_current_and_readonly(tmp_path):
    db_path = tmp_path / "opm.db"
    db.init_db(db_path)
    before_sha = hashlib.sha256(db_path.read_bytes()).hexdigest()

    state = contract.database_state(db_path)
    assert state["state"] == "current"
    assert state["schema"] == db.schema_version()
    assert state["pending"] == []

    # JSON-serializable without NaN/Infinity
    blob = json.dumps(contract.describe(), allow_nan=False)
    assert '"contract": 1' in blob

    after_sha = hashlib.sha256(db_path.read_bytes()).hexdigest()
    assert after_sha == before_sha


@pytest.mark.parametrize(
    "cmd_name,schema_name,required_keys",
    [
        (
            "fluid review-data",
            "arsnt.fluid_review_summary",
            {"schema", "inventory", "inventory_sha256"},
        ),
        (
            "fluid review-evidence",
            "arsnt.fluid_review_evidence",
            {
                "schema",
                "version_id",
                "review_id",
                "revision_sha256",
                "inventory_sha256",
                "engineering_acceptance",
                "evidence",
            },
        ),
    ],
)
def test_m5_fluid_review_transport_commands_declared(cmd_name, schema_name, required_keys):
    cmds = contract.describe()["commands"]
    assert cmd_name in cmds
    spec = cmds[cmd_name]
    assert spec["dataset_schema"] == {"name": schema_name, "version": 1}
    assert required_keys <= set(spec["json"])
    assert "0" in spec["exit"] and "1" in spec["exit"]


@pytest.mark.parametrize("old_schema", [26, 27])
def test_m5_historical_schema_upgrade_gate_and_readonly_stability(tmp_path, old_schema):
    db_path = tmp_path / "data" / "opm.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = db.connect(db_path, upgrade=False, create=True)
    try:
        con.executescript(db.schema_sql())
        for name, sql in db.MIGRATIONS[:old_schema]:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone():
                for stmt in db._statements(sql):
                    con.execute(stmt)
        con.execute(f"PRAGMA user_version = {old_schema}")
        con.execute("INSERT OR REPLACE INTO arsnt_meta(key, value) VALUES ('schema_by', '1.2.0')")
        con.commit()
    finally:
        con.close()

    pre_upgrade_sha = hashlib.sha256(db_path.read_bytes()).hexdigest()
    pre_state = contract.database_state(db_path)
    assert pre_state["state"] == "upgrade"
    assert pre_state["schema"] == old_schema
    assert pre_state["pending"] == [name for name, _ in db.MIGRATIONS[old_schema:]]
    assert hashlib.sha256(db_path.read_bytes()).hexdigest() == pre_upgrade_sha

    # Explicit upgrade to the current schema
    upgraded = db.connect(db_path, upgrade=True)
    try:
        assert upgraded.execute("PRAGMA user_version").fetchone()[0] == db.schema_version()
    finally:
        upgraded.close()

    post_upgrade_sha = hashlib.sha256(db_path.read_bytes()).hexdigest()
    post_state = contract.database_state(db_path)
    assert post_state["state"] == "current"
    assert post_state["schema"] == db.schema_version()
    assert post_state["pending"] == []
    assert hashlib.sha256(db_path.read_bytes()).hexdigest() == post_upgrade_sha


def test_m5_fluid_review_receipt_and_preflight_commands_declared():
    cmds = contract.describe()["commands"]

    for name in ("fluid review-register", "fluid review-receipt"):
        assert name in cmds
        spec = cmds[name]
        assert spec["dataset_schema"] == {"name": "arsnt.fluid_review_receipt", "version": 1}
        assert {
            "schema",
            "version_id",
            "review_id",
            "inventory_sha256",
            "file_id",
            "file_sha256",
            "source_check",
            "engineering_acceptance",
            "acceptance_enabled",
        } <= set(spec["json"])
        assert "0" in spec["exit"] and "1" in spec["exit"]

    pre = cmds["fluid review-preflight"]
    assert pre["dataset_schema"] == {"name": "arsnt.fluid_preflight", "version": 1}
    assert pre["request_schema"] == {"name": "arsnt.fluid_preflight_request", "version": 1}
    assert pre["max_request_bytes"] == 262144
    assert pre["max_intents"] == 512
    assert {
        "schema",
        "version_id",
        "review_id",
        "revision_sha256",
        "inventory_sha256",
        "receipt",
        "source_check",
        "intent_batch_sha256",
        "bound_intents",
        "legacy",
        "blockers",
        "engineering_acceptance",
        "acceptance_enabled",
    } <= set(pre["json"])
    assert "0" in pre["exit"] and "1" in pre["exit"]


