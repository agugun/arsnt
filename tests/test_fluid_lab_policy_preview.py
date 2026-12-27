"""Registry-backed laboratory diagnostic projection, no fit verdict."""
from contextlib import closing
import hashlib
import json

import pytest

from arsnt.core import db, qc_policy as qc
from arsnt.fluid import lab_policy_preview as preview, qc_data
from arsnt.validators import fluid_lab_match as lab
from tests.test_fluid_lab_match import payload
from tests.test_fluid_qc_contract import _notebook, _version


def raw_for(vid, **kwargs):
    p = payload()
    p.update(version_id=vid, **kwargs)
    return json.dumps(p).encode()


def decoded(p):
    return json.loads(p.evidence_bytes)


def finding(p, rule_id):
    return next(o for o in p.snapshot.run.observations if o.rule_id == rule_id)


def test_verified_registry_complete_pairing_and_zero_denominator_no_fit_pass(cfg, monkeypatch):
    with closing(db.connect(cfg.database)) as con:
        vid = _version(con)
        raw = raw_for(vid)
        _, report_id, _, file_id = _notebook(con, cfg, vid, raw)
    db_before = hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    files_before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in cfg.file_store.rglob("*") if p.is_file()}
    monkeypatch.setattr(db, "connect", lambda *a, **k: pytest.fail("writable database connection"))
    p = preview.read_lab_preview(cfg, vid, "complete")
    assert p == preview.read_lab_preview(cfg, vid, "complete")
    d = decoded(p)
    assert hashlib.sha256(p.evidence_bytes).hexdigest() == p.evidence_sha256
    assert p.snapshot.run.identity.revision_sha256 == d["stored_source_fingerprint"]["sha256"]
    assert p.snapshot.run.identity.dependencies_sha256 == hashlib.sha256(json.dumps(
        d["dependencies"], ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    match = d["laboratory_matching"]
    assert match["artifact_trust"] == "registry_bytes_verified"
    assert match["payload_sha256"] == hashlib.sha256(raw).hexdigest()
    assert match["artifact_selection"]["payload_file_id"] == file_id
    assert match["artifact_selection"]["report_file_id"] == report_id
    assert d["dependencies"]["payload_sha256"] == match["payload_sha256"]
    assert d["dependencies"]["external_dependencies_evaluated"] == []
    assert len(p.snapshot.run.observations) == 5
    assert {r.rule_id for r in p.snapshot.catalog.rules} == {r.rule_id for r in lab.RULES}
    assert all(r.severity == "advisory" and not r.materiality_configurable for r in p.snapshot.catalog.rules)
    for obs in p.snapshot.run.observations:
        assert obs.result == "not_evaluated" and obs.applicability == "unknown"
        assert obs.reason == "fit_criterion_not_approved"
        ref, = obs.evidence
        assert ref.sha256 == p.evidence_sha256
        i = int(ref.anchor.split("/")[-1])
        assert match["series"][i]["rule"]["rule_id"] == obs.rule_id
        assert match["series"][i]["state"] == "complete"
    rs = next(s for s in match["series"] if s["rule"]["rule_id"] == "fluid.lab_match.dl.rs")
    assert rs["statistics"]["matched_count"] == 2 and rs["statistics"]["relative_count"] == 1
    assert rs["pairs"][1]["relative_reason"] == "zero_lab_denominator"
    assert rs["pairs"][1]["residual_pct"] is None
    assert rs["pairs"][1]["model_candidates"][0]["pointer"] == "/model/dl_lab_steps/1"
    s = p.snapshot
    # No approved warning/fit decision exists; generic advisory evaluation
    # does not constitute engineering acceptance.
    with pytest.raises(qc.PolicyError, match="material warning"):
        qc.evaluate(s.catalog, s.profile, s.run.identity, s.run, (
            qc.WarningAcknowledgment(s.run.observations[0].sha256, "engineer", "not a warning", True),))
    assert not hasattr(p, "eligible")
    assert qc_data.read_workspace_fluid_qc_data(cfg, vid)["engineering_eligibility"] == "not_evaluated"
    assert db_before == hashlib.sha256(cfg.database.read_bytes()).hexdigest()
    assert files_before == {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in cfg.file_store.rglob("*") if p.is_file()}


def test_partial_missing_series_and_exact_zero_are_not_fit_approval(cfg):
    with closing(db.connect(cfg.database)) as con:
        vid = _version(con)
        data = payload()
        data["version_id"] = vid
        data["lab"]["cce"].append({"pressure": 300, "relative_volume": 3})
        data["model"]["dl_lab_steps"] = []
        data["model"]["viscosity"] = data["lab"]["viscosity"]
        _notebook(con, cfg, vid, json.dumps(data).encode())
    p = preview.read_lab_preview(cfg, vid, "partial")
    assert finding(p, "fluid.lab_match.cce.relative_volume").reason == "partial_pairing_fit_criterion_not_approved"
    assert finding(p, "fluid.lab_match.dl.bo").reason == "model_experiment_series_unavailable"
    assert finding(p, "fluid.lab_match.viscosity.mu_o").result == "not_evaluated"
    match = decoded(p)["laboratory_matching"]
    mu = next(s for s in match["series"] if s["rule"]["rule_id"] == "fluid.lab_match.viscosity.mu_o")
    assert mu["statistics"]["rmse"] == 0
    assert all(o.result == "not_evaluated" for o in p.snapshot.run.observations)


@pytest.mark.parametrize("case,expected", [
    ("no_report", "no_linked_report"), ("missing", "payload_missing"),
    ("wrong_hash", "payload_hash_mismatch"), ("wrong_version", "payload_invalid_for_revision"),
    ("wrong_schema", "payload_invalid_for_revision"), ("unregistered", "payload_unregistered"),
])
def test_unavailable_or_refused_registry_never_substitutes_evidence(cfg, case, expected):
    with closing(db.connect(cfg.database)) as con:
        vid = _version(con, origin="imported" if case == "no_report" else "built")
        if case != "no_report":
            raw = raw_for(vid + 1) if case == "wrong_version" else raw_for(vid, schema=2) if case == "wrong_schema" else raw_for(vid)
            _, _, path, _ = _notebook(con, cfg, vid, raw, register=case != "unregistered")
            if case == "missing":
                path.unlink()
            if case == "wrong_hash":
                changed = raw.replace(b"synthetic", b"different")
                assert len(changed) == len(raw) and changed != raw
                path.write_bytes(changed)
    p = preview.read_lab_preview(cfg, vid, "unavailable")
    match = decoded(p)["laboratory_matching"]
    assert match["artifact_selection"]["reason"] == expected
    assert match["payload_sha256"] is None
    assert match["artifact_trust"] == "unavailable"
    assert all(s["statistics"]["matched_count"] == 0 for s in match["series"])
    assert all(o.result == "not_evaluated" and o.applicability == "unknown" for o in p.snapshot.run.observations)
    assert all(o.reason == f"lab_artifact_{match['artifact_selection']['state']}" for o in p.snapshot.run.observations)


def test_new_selected_artifact_changes_dependency_not_stored_revision(cfg):
    with closing(db.connect(cfg.database)) as con:
        vid = _version(con)
        raw = raw_for(vid)
        _notebook(con, cfg, vid, raw)
    before = preview.read_lab_preview(cfg, vid, "same-id")
    changed = raw.replace(b"synthetic", b"different")
    with closing(db.connect(cfg.database)) as con:
        _notebook(con, cfg, vid, changed, folder=cfg.file_store / "qc" / "new-selection")
    after = preview.read_lab_preview(cfg, vid, "same-id")
    assert after.snapshot.catalog.sha256 == before.snapshot.catalog.sha256
    assert after.snapshot.run.identity.revision_sha256 == before.snapshot.run.identity.revision_sha256
    assert after.snapshot.run.identity.dependencies_sha256 != before.snapshot.run.identity.dependencies_sha256
    assert after.evidence_sha256 != before.evidence_sha256
    s = after.snapshot
    with pytest.raises(qc.PolicyError, match="stale"):
        qc.evaluate(s.catalog, s.profile, before.snapshot.run.identity, s.run)


@pytest.mark.parametrize("alteration", ["missing", "duplicate", "version", "unverified"])
def test_malformed_internal_projection_refused(cfg, alteration):
    with closing(db.connect(cfg.database)) as con:
        vid = _version(con)
        _notebook(con, cfg, vid, raw_for(vid))
    d = qc_data.read_workspace_fluid_qc_data(cfg, vid)
    m = d["laboratory_matching"]
    if alteration == "missing":
        m["series"].pop()
    elif alteration == "duplicate":
        m["series"].append(m["series"][0])
    elif alteration == "version":
        m["series"][0]["rule"]["version"] = 2
    else:
        m["artifact_trust"] = "caller_supplied_unverified"
    with pytest.raises(qc.PolicyError):
        preview._project(d, vid, "invalid")
