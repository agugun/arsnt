"""JSON evidence envelope from actual scoped producers, never approval."""
from contextlib import closing
from dataclasses import replace
import hashlib
import json

import pytest

from arsnt.core import db, qc_policy as qc
from arsnt.fluid import lab_policy_preview, review_envelope
from arsnt.validators import (
    fluid_policy_preview, fluid_curve_policy_preview, fluid_region_depth_policy_preview,
    fluid_pvtg_policy_preview, fluid_plausibility_policy_preview,
)
from arsnt.validators.fluid_policy_preview import _bytes
from arsnt.validators.fluid_review_inventory import SCOPES, build_review_inventory
from tests.test_fluid_qc_dataset import populate, version
from tests.test_fluid_qc_contract import _notebook
from tests.test_fluid_lab_policy_preview import raw_for
from tests.test_fluid_review_inventory import change_run


@pytest.fixture
def captured(cfg):
    with closing(db.connect(cfg.database)) as con:
        vid = version(con)
        populate(con, vid)
        _notebook(con, cfg, vid, raw_for(vid))
        previews = tuple(reader(con, vid, "review") for reader in (
            fluid_policy_preview.read_preview, fluid_curve_policy_preview.read_curve_preview,
            fluid_region_depth_policy_preview.read_region_depth_preview,
            fluid_pvtg_policy_preview.read_pvtg_preview, fluid_plausibility_policy_preview.read_plausibility_preview,
        ))
    previews += (lab_policy_preview.read_lab_preview(cfg, vid, "review"),)
    return vid, previews[0].snapshot.run.identity.revision_sha256, previews


def inventory(captured, previews=None):
    vid, fp, original = captured
    return build_review_inventory(vid, "review", fp, original if previews is None else previews)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digests(cfg):
    return (sha(cfg.database.read_bytes()),
            {str(p): sha(p.read_bytes()) for p in cfg.file_store.rglob("*") if p.is_file()})


def test_actual_six_scopes_exact_documents_and_json_roundtrip(cfg, captured, monkeypatch):
    inv = inventory(captured)
    previews = captured[2]
    before = digests(cfg)
    monkeypatch.setattr(db, "connect", lambda *a, **k: pytest.fail("unexpected DB connection"))
    payload = review_envelope.build_review_envelope(inv, previews)
    assert payload == json.loads(_bytes(payload))
    assert payload == review_envelope.build_review_envelope(inv, previews[::-1])
    assert payload["schema"] == {"name": "arsnt.fluid_review_envelope", "version": 1}
    assert payload["inventory_sha256"] == inv.sha256 == sha(_bytes(payload["inventory"]))
    assert payload["inventory"]["engineering_acceptance"] == "not_evaluated"
    assert "eligible" not in payload["inventory"]
    assert [doc["scope"] for doc in payload["evidence_documents"]] == [s.scope for s in SCOPES]
    assert [s["capture_state"] for s in payload["inventory"]["scopes"]] == ["recorded"] * 6
    for scope, record, preview in zip(payload["inventory"]["scopes"], payload["evidence_documents"], previews):
        raw = record["canonical_json"].encode("ascii")
        assert raw == preview.evidence_bytes
        assert sha(raw) == record["sha256"] == scope["evidence_sha256"]
        doc = json.loads(raw)
        for finding in scope["findings"]:
            for ref in finding["evidence"]:
                assert (ref["source"], ref["sha256"]) == (record["source"], record["sha256"])
                node = doc
                for token in ref["anchor"].split("/")[1:]:
                    key = token.replace("~1", "/").replace("~0", "~")
                    node = node[int(key)] if isinstance(node, list) else node[key]
                assert node is not None
    findings = [f["assessment"] for s in payload["inventory"]["scopes"] for f in s["findings"]]
    assert any(f["blocker"] == "mandatory_failed" for f in findings)
    warnings = [f for f in findings if f["outcome"] == "material_warning"]
    assert len(warnings) >= 2 and len({f["finding_sha256"] for f in warnings}) == len(warnings)
    assert all(f["blocker"] == "material_warning_unacknowledged" for f in warnings)
    assert all(f["assessment"]["outcome"] == "not_evaluated"
               for f in payload["inventory"]["scopes"][-1]["findings"])
    assert digests(cfg) == before
    # Return values are detached; changing them never changes the source inventory.
    payload["inventory"]["scopes"].clear()
    assert len(review_envelope.build_review_envelope(inv, previews)["inventory"]["scopes"]) == 6


def test_missing_and_incomplete_scopes(captured):
    p = captured[2][0]
    partial = (change_run(p, observations=p.snapshot.run.observations[1:]),)
    result = review_envelope.build_review_envelope(inventory(captured, partial), partial)
    scopes = result["inventory"]["scopes"]
    assert scopes[0]["capture_state"] == "incomplete"
    assert scopes[0]["findings"][0]["assessment"]["blocker"] == "missing_rule_record"
    assert all(s["capture_state"] == "missing" and s["evidence_sha256"] is None for s in scopes[1:])
    assert len(result["evidence_documents"]) == 1
    empty = review_envelope.build_review_envelope(inventory(captured, ()), ())
    assert empty["evidence_documents"] == []
    assert all(s["capture_state"] == "missing" for s in empty["inventory"]["scopes"])


@pytest.mark.parametrize("alteration", ["missing", "duplicate", "digest", "review", "inventory"])
def test_reject_mismatched_envelope(captured, alteration):
    inv = inventory(captured)
    previews = captured[2]
    p = previews[0]
    if alteration == "missing":
        previews = previews[:-1]
    elif alteration == "duplicate":
        previews += (p,)
    elif alteration == "digest":
        previews = (replace(p, evidence_bytes=p.evidence_bytes + b" "),) + previews[1:]
    elif alteration == "review":
        inv = replace(inv, review_id="different")
    else:
        scope = replace(inv.scopes[0], capture_state="missing")
        inv = replace(inv, scopes=(scope,) + inv.scopes[1:])
    with pytest.raises(qc.PolicyError):
        review_envelope.build_review_envelope(inv, previews)
