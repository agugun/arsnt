"""Declared strict stdin preflight, checked with actual registered fluid evidence."""
from contextlib import closing
from copy import deepcopy
from dataclasses import asdict
import json
import subprocess
import sys

import pytest

from arsnt import contract
from arsnt.core import db, qc_policy as qc
from arsnt.fluid import preflight_transport as transport, review_registry as registry, review_store
from arsnt.fluid.acceptance_preflight import read_preflight
from tests.test_fluid_qc_contract import _toml
from tests.test_fluid_review_store import capture  # noqa: F401
from tests.test_fluid_warning_intents import findings, intent


def _request(captured, selected=()):
    inv = captured.inventory
    return {"schema": {"name": transport.REQUEST_SCHEMA, "version": 1},
            "version_id": inv.version_id, "review_id": inv.review_id, "inventory_sha256": inv.sha256,
            "intents": [asdict(i) for i in selected]}


def _bytes(request):
    return json.dumps(request, ensure_ascii=True, separators=(",", ":")).encode()


def _register(cfg, captured):
    inv = captured.inventory
    return registry.register_current(cfg, inv.version_id, inv.review_id, inv.sha256)


def _cli(cfg, tmp_path, raw):
    config = str(_toml(cfg, tmp_path))
    return subprocess.run([sys.executable, "-m", "arsnt.cli", "--config", config, "fluid",
                           "review-preflight", "--request-stdin", "--json"], input=raw,
                          capture_output=True, timeout=30)


def _store(cfg):
    return {p: p.read_bytes() for p in cfg.file_store.rglob("*") if p.is_file()}


def _refusal(proc, message=b""):
    assert proc.returncode == 1 and not proc.stdout and proc.stderr
    assert message in proc.stderr


def test_contract_subprocess_exact_bindings_and_no_writes(cfg, tmp_path, capture):
    captured, _ = capture
    registered = _register(cfg, captured)
    selections = tuple(intent(s, f, f"  Private synthetic reason {i}: μo\n  ") for i, (s, f) in
                       enumerate(findings(captured, "material_warning")))
    declaration = subprocess.run([sys.executable, "-m", "arsnt.cli", "--config", str(_toml(cfg, tmp_path)),
                                  "contract", "--json"], capture_output=True, timeout=30)
    assert declaration.returncode == 0 and not declaration.stderr
    spec = json.loads(declaration.stdout)["commands"]["fluid review-preflight"]
    assert spec == contract.COMMANDS["fluid review-preflight"]
    assert spec["args"] == transport.ARGS
    assert spec["request_schema"] == {"name": transport.REQUEST_SCHEMA, "version": 1}
    assert spec["dataset_schema"] == {"name": transport.RESPONSE_SCHEMA, "version": 1}
    assert spec["max_request_bytes"] == transport.MAX_REQUEST_BYTES and spec["max_intents"] == 512
    before_db, before_store = cfg.database.read_bytes(), _store(cfg)
    request = _request(captured, selections)
    decoded = transport.parse_request(_bytes(request))
    assert decoded.intents == selections
    proc = _cli(cfg, tmp_path, _bytes(request))
    assert proc.returncode == 0 and not proc.stderr
    response = json.loads(proc.stdout)
    inv = captured.inventory
    direct = read_preflight(cfg, inv.version_id, inv.review_id, inv.sha256, selections)
    assert set(response) == set(spec["json"])
    assert (response["version_id"], response["review_id"], response["revision_sha256"],
            response["inventory_sha256"]) == (inv.version_id, inv.review_id, inv.revision_sha256, inv.sha256)
    assert response["receipt"] == {"file_id": registered.file_id, "file_sha256": registered.receipt.file_sha256}
    assert response["source_check"] == "matched_at_capture"
    assert response["intent_batch_sha256"] == direct.warning_intents.sha256
    assert response["legacy"] == json.loads(json.dumps(asdict(direct.legacy)))
    assert response["blockers"] == [asdict(b) for b in direct.blockers]
    assert any(b["code"] == "mandatory_failed" for b in response["blockers"])
    assert {b["finding_sha256"] for b in response["blockers"] if b["draft_intent_supplied"]} == {
        i.finding_sha256 for i in selections}
    assert response["engineering_acceptance"] == "not_evaluated" and response["acceptance_enabled"] is False
    assert b"Private synthetic reason" not in proc.stdout
    assert b"justification" not in proc.stdout
    for returned, bound in zip(response["bound_intents"], direct.warning_intents.warnings):
        assert returned == {"scope": bound.intent.scope, "finding_sha256": bound.intent.finding_sha256,
                            "rule_id": bound.rule_id, "rule_version": bound.rule_version,
                            "run_sha256": bound.run_sha256, "snapshot_sha256": bound.snapshot_sha256,
                            "evidence": [asdict(ref) for ref in bound.evidence]}
    assert cfg.database.read_bytes() == before_db and _store(cfg) == before_store
    reverse = _request(captured, selections[::-1])
    assert json.loads(_cli(cfg, tmp_path, _bytes(reverse)).stdout) == response
    changed = _request(captured, (intent(*findings(captured, "material_warning")[0], "Different rationale"),))
    changed_response = json.loads(_cli(cfg, tmp_path, _bytes(changed)).stdout)
    assert changed_response["intent_batch_sha256"] != response["intent_batch_sha256"]


@pytest.mark.parametrize("change", ["actor", "accepted", "unknown_intent", "schema_extra", "schema_bool",
                                    "version_bool", "version_zero", "blank_review", "bad_digest",
                                    "intents_object", "too_many", "blank_reason", "false_confirm",
                                    "int_confirm", "duplicate_intent", "wrong_scope", "surrogate"])
def test_strict_request_rejects_wrong_fields_and_types(capture, change):
    captured, _ = capture
    request = _request(captured, (intent(*findings(captured, "material_warning")[0]),))
    item = request["intents"][0]
    if change == "actor":
        request["actor"] = "engineer"
    elif change == "accepted":
        request["acceptance_enabled"] = True
    elif change == "unknown_intent":
        item["reviewer"] = "engineer"
    elif change == "schema_extra":
        request["schema"]["extra"] = 1
    elif change == "schema_bool":
        request["schema"]["version"] = True
    elif change == "version_bool":
        request["version_id"] = True
    elif change == "version_zero":
        request["version_id"] = 0
    elif change == "blank_review":
        request["review_id"] = " "
    elif change == "bad_digest":
        request["inventory_sha256"] = "invalid"
    elif change == "intents_object":
        request["intents"] = item
    elif change == "too_many":
        request["intents"] = [item] * 513
    elif change == "blank_reason":
        item["justification"] = " \n "
    elif change == "false_confirm":
        item["confirmed"] = False
    elif change == "int_confirm":
        item["confirmed"] = 1
    elif change == "duplicate_intent":
        request["intents"].append(deepcopy(item))
    elif change == "wrong_scope":
        item["scope"] = "unknown"
    else:
        item["justification"] = "\ud800"
    with pytest.raises(qc.PolicyError):
        transport.parse_request(_bytes(request))


@pytest.mark.parametrize("raw", [b"", b"{}", b"null", b'{"a":1,"a":2}', b'{"a":NaN}',
                                  b'{"a":Infinity}', b"\xff", b"{} trailing",
                                  b"["*3000, b"x"*(transport.MAX_REQUEST_BYTES + 1)])
def test_strict_json_framing_and_limits(raw):
    with pytest.raises(qc.PolicyError):
        transport.parse_request(raw)


@pytest.mark.parametrize("change", ["missing", "orphan", "stored", "lab", "bundle", "registry",
                                    "wrong_inventory", "mandatory", "unrelated", "old_schema"])
def test_preflight_cli_refuses_entire_request_no_writes(cfg, tmp_path, capture, change):
    captured, lab = capture
    inv = captured.inventory
    request = _request(captured, (intent(*findings(captured, "material_warning")[0]),))
    if change == "orphan":
        review_store.publish(cfg, inv.version_id, inv.review_id, inv.sha256)
    elif change != "missing":
        record = _register(cfg, captured)
        if change == "stored":
            with closing(db.connect(cfg.database)) as con:
                con.execute("UPDATE pvtw SET bw=2 WHERE version_id=?", (inv.version_id,))
        elif change == "lab":
            lab.write_bytes(lab.read_bytes().replace(b"synthetic", b"different"))
        elif change == "bundle":
            registry._path(cfg, inv.version_id, inv.review_id).write_text("corrupt")
        elif change == "registry":
            with closing(db.connect(cfg.database)) as con:
                con.execute("UPDATE files SET note='' WHERE id=?", (record.file_id,))
        elif change == "wrong_inventory":
            request["inventory_sha256"] = "a"*64
        elif change == "mandatory":
            request["intents"].append(asdict(intent(*findings(captured, "fail")[0])))
        elif change == "unrelated":
            request["intents"][0]["finding_sha256"] = "b"*64
        else:
            with closing(db.connect(cfg.database, upgrade=False)) as con:
                con.execute("PRAGMA user_version=26")
    before_db, before_store = cfg.database.read_bytes(), _store(cfg)
    _refusal(_cli(cfg, tmp_path, _bytes(request)))
    assert cfg.database.read_bytes() == before_db and _store(cfg) == before_store


def test_cli_bound_and_malformed_refusal_before_workspace(tmp_path):
    config = tmp_path / "nonexistent.toml"
    proc = subprocess.run([sys.executable, "-m", "arsnt.cli", "--config", str(config), "fluid",
                           "review-preflight", "--request-stdin", "--json"], input=b"x"*(transport.MAX_REQUEST_BYTES+1),
                          capture_output=True, timeout=30)
    _refusal(proc, b"262144")
    assert not config.exists()


def test_empty_draft_intents_and_no_implicit_registration(cfg, tmp_path, capture):
    captured, _ = capture
    _register(cfg, captured)
    before_db, before_store = cfg.database.read_bytes(), _store(cfg)
    proc = _cli(cfg, tmp_path, _bytes(_request(captured)))
    assert proc.returncode == 0 and not proc.stderr
    result = json.loads(proc.stdout)
    assert result["bound_intents"] == [] and not result["acceptance_enabled"]
    assert any(b["code"] == "material_warning_unacknowledged" for b in result["blockers"])
    assert all(b["draft_intent_supplied"] is False for b in result["blockers"])
    assert cfg.database.read_bytes() == before_db and _store(cfg) == before_store


def test_valid_request_missing_workspace_is_readonly(tmp_path, capture):
    captured, _ = capture
    db_path, store = tmp_path / "missing.db", tmp_path / "missing-store"
    config = tmp_path / "missing.toml"
    config.write_text(f'[paths]\ndatabase = "{db_path}"\nfile_store = "{store}"\n')
    proc = subprocess.run([sys.executable, "-m", "arsnt.cli", "--config", str(config), "fluid",
                           "review-preflight", "--request-stdin", "--json"],
                          input=_bytes(_request(captured)), capture_output=True, timeout=30)
    _refusal(proc)
    assert not db_path.exists() and not store.exists()
