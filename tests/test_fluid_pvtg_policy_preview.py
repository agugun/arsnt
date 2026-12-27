"""Stored PVTG structure and exact source identity, not Flow validation."""
import hashlib
import json

import pytest

from arsnt.core import qc_policy as qc
from arsnt.validators import fluid_pvtg_policy_preview as preview
from arsnt.validators.fluid_qc_dataset import read_fluid_qc_dataset
from tests.test_fluid_qc_dataset import connection, insert, version, key, references  # noqa: F401


def pvtg(con, vid, reg, pressure, rv, flag, bg=0.01, mu=0.02):
    insert(con, vid, "pvtg", pvtnum=reg, pressure=pressure, rv=rv, bg=bg, mu_g=mu, is_saturated=flag)


def enable(con, vid):
    con.execute("UPDATE fluid_model_versions SET phases='OIL,GAS',has_vapoil=1 WHERE id=?", (vid,))


def one(p, rule, region=None, pressure=None):
    raw = json.loads(p.evidence_bytes)
    entry = next(e for e in raw["instances"] if e["source_outcome"]["rule_id"] == rule.rule_id
                 and e["source_outcome"]["scope"]["pvtnum"] == region
                 and e["source_outcome"]["scope"]["pressure"] == pressure)
    return next(o for o in p.snapshot.run.observations if o.rule_id == entry["policy_rule_id"]), entry["source_outcome"]


def evaluate(p):
    s = p.snapshot
    return qc.evaluate(s.catalog, s.profile, s.run.identity, s.run)


@pytest.mark.parametrize("unit", ["FIELD", "METRIC"])
def test_valid_multiple_regions_single_row_branches_and_no_physical_trend_requirement(connection, unit):
    vid = version(connection, unit=unit)
    enable(connection, vid)
    # Saturated Rv may decrease and then increase across pressure groups;
    # deliberately mixed Bg/Mu trends must not become new structural errors.
    for reg in (1, 2):
        pvtg(connection, vid, reg, 100, 0, 0, bg=0.02, mu=0.03)
        pvtg(connection, vid, reg, 100, 0.2, 1)
        pvtg(connection, vid, reg, 200, 0.1, 1)  # one row at this pressure is allowed
        pvtg(connection, vid, reg, 300, 0.3, 1)
    changes = connection.total_changes
    p = preview.read_pvtg_preview(connection, vid, "valid")
    assert p == preview.read_pvtg_preview(connection, vid, "valid")
    assert connection.total_changes == changes and not connection.in_transaction
    assert len(p.snapshot.run.observations) == 14
    assert len({o.rule_id for o in p.snapshot.run.observations}) == 14
    assert evaluate(p).eligible  # only this narrow preview scope
    d = json.loads(p.evidence_bytes)
    assert hashlib.sha256(p.evidence_bytes).hexdigest() == p.evidence_sha256
    assert d["stored_source_fingerprint"]["sha256"] == p.snapshot.run.identity.revision_sha256
    assert {o["source_outcome"]["rule_id"] for o in d["instances"]} == {r.rule_id for r in preview.RULES}
    table = next(t for t in d["tables"] if t["table"] == "pvtg")
    cols = {c["name"]: c["unit"] for c in table["columns"]}
    assert cols["pressure"] == ("psia" if unit == "FIELD" else "bar")
    assert cols["rv"] == ("stb/Mscf" if unit == "FIELD" else "sm3/sm3")
    rows = {key(row["ref"]) for row in table["rows"]}
    for obs in p.snapshot.run.observations:
        for ref in obs.evidence:
            assert ref.sha256 == p.evidence_sha256
            entry = d["instances"][int(ref.anchor.split("/")[2])]
            assert entry["policy_rule_id"] == obs.rule_id
            assert set(references(entry["source_outcome"])) <= rows
    assert read_fluid_qc_dataset(connection, vid)["engineering_eligibility"] == "not_evaluated"


def test_branch_count_position_and_region_size_block_independently(connection):
    vid = version(connection)
    enable(connection, vid)
    # Region 1: one branch, saturated point at lower Rv.
    pvtg(connection, vid, 1, 100, 0.1, 1)
    pvtg(connection, vid, 1, 100, 0.2, 0)
    # Region 2: invalid flag counts in two distinct pressure branches.
    pvtg(connection, vid, 2, 100, 0.1, 0)
    pvtg(connection, vid, 2, 200, 0.1, 1)
    pvtg(connection, vid, 2, 200, 0.2, 1)
    p = preview.read_pvtg_preview(connection, vid, "bad")
    assert one(p, preview.REGION_SIZE, 1)[0].result == "fail"
    assert one(p, preview.REGION_SIZE, 2)[0].result == "pass"
    assert one(p, preview.COUNT, 1, 100)[0].result == "pass"
    obs, raw = one(p, preview.POSITION, 1, 100)
    assert obs.result == "fail"
    assert raw["evidence"]["observed_rv"] == 0.1
    assert raw["evidence"]["expected_maximum_rv"] == 0.2
    assert len(raw["evidence"]["higher_rv_refs"]) == 1
    for pressure in (100, 200):
        assert one(p, preview.COUNT, 2, pressure)[0].result == "fail"
        assert one(p, preview.POSITION, 2, pressure)[0].reason == "saturated_count_failed"
    findings = {f.rule_id: f for f in evaluate(p).findings}
    assert findings[obs.rule_id].blocker == "mandatory_failed"
    assert not evaluate(p).eligible


def test_empty_presence_proof_and_populated_alternate(connection):
    vid = version(connection)
    enable(connection, vid)
    p = preview.read_pvtg_preview(connection, vid, "required")
    assert all(o.applicability == "unknown" and o.result == "not_evaluated" for o in p.snapshot.run.observations)
    assert not evaluate(p).eligible
    connection.execute("UPDATE fluid_model_versions SET has_vapoil=0 WHERE id=?", (vid,))
    p = preview.read_pvtg_preview(connection, vid, "dry")
    assert all(o.applicability == "not_applicable" and len(o.evidence) == 2 for o in p.snapshot.run.observations)
    connection.execute("UPDATE fluid_model_versions SET has_vapoil=2 WHERE id=?", (vid,))
    p = preview.read_pvtg_preview(connection, vid, "unknown")
    assert all(o.applicability == "unknown" for o in p.snapshot.run.observations)
    connection.execute("UPDATE fluid_model_versions SET has_vapoil=0 WHERE id=?", (vid,))
    pvtg(connection, vid, 1, 100, 0.1, 0)
    p = preview.read_pvtg_preview(connection, vid, "populated-alternate")
    assert one(p, preview.COUNT, 1, 100)[0].result == "fail"


def test_invalid_grouping_saturation_rv_and_scope_change(connection):
    vid = version(connection)
    enable(connection, vid)
    pvtg(connection, vid, 1, 100, 0.1, 1)
    pvtg(connection, vid, 1, 200, 0.1, 1)
    valid = preview.read_pvtg_preview(connection, vid, "same")
    # Simulate already-corrupt imported legacy database, not a production write path.
    connection.execute("PRAGMA ignore_check_constraints=ON")
    connection.execute("UPDATE pvtg SET is_saturated=2 WHERE version_id=? AND pressure=100", (vid,))
    p = preview.read_pvtg_preview(connection, vid, "same")
    assert one(p, preview.COUNT, 1, 100)[0].reason == "invalid_saturation_flag"
    assert one(p, preview.COUNT, 1, 200)[0].result == "pass"
    assert p.snapshot.catalog.sha256 == valid.snapshot.catalog.sha256
    assert p.evidence_sha256 != valid.evidence_sha256
    assert p.snapshot.run.identity.sha256 != valid.snapshot.run.identity.sha256
    with pytest.raises(qc.PolicyError, match="stale"):
        s = p.snapshot
        qc.evaluate(s.catalog, s.profile, valid.snapshot.run.identity, s.run)
    connection.execute("UPDATE pvtg SET rv='bad' WHERE version_id=? AND pressure=200", (vid,))
    p = preview.read_pvtg_preview(connection, vid, "bad-rv")
    assert one(p, preview.POSITION, 1, 200)[0].reason == "invalid_rv_evidence"
    connection.execute("UPDATE pvtg SET pressure='bad' WHERE version_id=? AND pressure=100", (vid,))
    p = preview.read_pvtg_preview(connection, vid, "bad-group")
    assert len(p.snapshot.run.observations) == 3
    assert all(o.reason == "invalid_grouping_evidence" for o in p.snapshot.run.observations)
    assert not evaluate(p).eligible
    connection.execute("PRAGMA ignore_check_constraints=OFF")


def test_transaction_ownership_and_source_isolation(connection):
    vid = version(connection)
    other = version(connection, name="other")
    enable(connection, vid)
    connection.execute("BEGIN")
    pvtg(connection, vid, 1, 100, 0.1, 1)
    pvtg(connection, other, 1, 100, 0.1, 0)
    p = preview.read_pvtg_preview(connection, vid, "uncommitted")
    assert one(p, preview.COUNT, 1, 100)[0].result == "pass"
    assert connection.in_transaction
    connection.execute("ROLLBACK")
    p = preview.read_pvtg_preview(connection, vid, "rolled-back")
    assert one(p, preview.COUNT)[0].reason == "table_empty"
