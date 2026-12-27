"""Stored plausibility source and exact draft warning identity."""
import hashlib
import json
from collections import Counter

import pytest

from arsnt.core import qc_policy as qc
from arsnt.validators import fluid_plausibility as source, fluid_plausibility_policy_preview as preview
from arsnt.validators.fluid_qc_dataset import read_fluid_qc_dataset
from tests.test_fluid_qc_dataset import connection, insert, version, key, references  # noqa: F401


def water(con, vid, reg, bw, mu):
    insert(con, vid, "pvtw", pvtnum=reg, p_ref=100, bw=bw, mu_w=mu, cw=0)


def density(con, vid, reg, oil, water, gas):
    insert(con, vid, "density", pvtnum=reg, oil=oil, water=water, gas=gas)


def evaluate(p, acks=()):
    s = p.snapshot
    return qc.evaluate(s.catalog, s.profile, s.run.identity, s.run, acks)


def one(p, rule_id, reg):
    entry = next(e for e in json.loads(p.evidence_bytes)["instances"]
                 if e["source_outcome"]["rule_id"] == rule_id and e["source_outcome"]["scope"]["pvtnum"] == reg)
    return next(o for o in p.snapshot.run.observations if o.rule_id == entry["policy_rule_id"]), entry["source_outcome"]


@pytest.mark.parametrize("unit,lo,hi", [
    ("METRIC", (600, 950, 0.5), (1100, 1250, 5)),
    ("FIELD", (37, 59, 0.03), (69, 78, 0.31)),
])
def test_inclusive_exact_source_ranges_and_evidence(connection, unit, lo, hi):
    vid = version(connection, unit=unit)
    water(connection, vid, 1, 0.9, 0.1)
    water(connection, vid, 2, 1.2, 2)
    density(connection, vid, 1, *lo)
    density(connection, vid, 2, *hi)
    changes = connection.total_changes
    p = preview.read_plausibility_preview(connection, vid, "valid")
    assert p == preview.read_plausibility_preview(connection, vid, "valid")
    assert connection.total_changes == changes and not connection.in_transaction
    assert len(p.snapshot.run.observations) == 10
    assert all(r.severity == "material" and not r.materiality_configurable for r in p.snapshot.catalog.rules)
    assert all(o.result == "pass" for o in p.snapshot.run.observations)
    d = json.loads(p.evidence_bytes)
    assert hashlib.sha256(p.evidence_bytes).hexdigest() == p.evidence_sha256
    assert d["stored_source_fingerprint"]["sha256"] == p.snapshot.run.identity.revision_sha256
    assert {e["source_outcome"]["rule_id"] for e in d["instances"]} == {r.rule_id for r in source.RULES}
    expected = Counter((o["rule_id"], o["rule_version"], o["result"], o["reason"])
                       for o in read_fluid_qc_dataset(connection, vid)["outcomes"] if o["family"] == "plausibility")
    actual = Counter((o["rule_id"], o["rule_version"], o["result"], o["reason"])
                     for o in (e["source_outcome"] for e in d["instances"]))
    assert actual == expected
    rows = {key(row["ref"]) for t in d["tables"] for row in t["rows"]}
    for obs in p.snapshot.run.observations:
        for ref in obs.evidence:
            assert ref.sha256 == p.evidence_sha256
            entry = d["instances"][int(ref.anchor.split("/")[2])]
            assert entry["policy_rule_id"] == obs.rule_id
            assert set(references(entry["source_outcome"])) <= rows
    _, raw = one(p, "fluid.plausibility.density.oil", 1)
    assert raw["evidence"]["lower"] == lo[0] and raw["evidence"]["upper"] == hi[0]
    assert raw["evidence"]["unit"] == ("kg/m3" if unit == "METRIC" else "lb/ft3")


def test_acknowledgment_exact_property_and_region_and_staleness(connection):
    vid = version(connection)
    water(connection, vid, 1, 1.3, 0.05)
    water(connection, vid, 2, 1.4, 0.5)
    density(connection, vid, 1, 500, 1000, 0.4)
    p = preview.read_plausibility_preview(connection, vid, "warnings")
    f = evaluate(p)
    warnings = [x for x in f.findings if x.blocker == "material_warning_unacknowledged"]
    assert len(warnings) == 5 and len({w.finding_sha256 for w in warnings}) == 5
    a, raw = one(p, "fluid.plausibility.pvtw.bw", 1)
    b, _ = one(p, "fluid.plausibility.pvtw.bw", 2)
    other, _ = one(p, "fluid.plausibility.pvtw.mu_w", 1)
    assert len({a.rule_id, b.rule_id, other.rule_id}) == 3
    assert raw["evidence"]["violation_direction"] == "above"
    assert raw["evidence"]["numeric_value"] == 1.3
    with pytest.raises(qc.PolicyError, match="nonblank"):
        qc.WarningAcknowledgment(a.sha256, "engineer", "  ", True)
    ack = qc.WarningAcknowledgment(a.sha256, "engineer", "fixture only", True)
    f = {x.rule_id: x for x in evaluate(p, (ack,)).findings}
    assert f[a.rule_id].blocker is None
    assert f[b.rule_id].blocker == f[other.rule_id].blocker == "material_warning_unacknowledged"
    acks = tuple(qc.WarningAcknowledgment(w.finding_sha256, "engineer", "fixture", True) for w in warnings)
    assert evaluate(p, acks).eligible  # scope only
    connection.execute("UPDATE pvtw SET bw=1.5 WHERE version_id=? AND pvtnum=1", (vid,))
    changed = preview.read_plausibility_preview(connection, vid, "warnings")
    assert p.snapshot.catalog.sha256 == changed.snapshot.catalog.sha256
    assert p.evidence_sha256 != changed.evidence_sha256
    with pytest.raises(qc.PolicyError, match="stale"):
        evaluate(changed, (ack,))
    assert read_fluid_qc_dataset(connection, vid)["engineering_eligibility"] == "not_evaluated"


def test_empty_required_unknown_and_inactive_populated_checks(connection):
    vid = version(connection)
    p = preview.read_plausibility_preview(connection, vid, "empty")
    assert len(p.snapshot.run.observations) == 5
    assert all(o.result == "not_evaluated" and o.applicability == "unknown" for o in p.snapshot.run.observations)
    connection.execute("UPDATE fluid_model_versions SET phases='OIL' WHERE id=?", (vid,))
    p = preview.read_plausibility_preview(connection, vid, "absent")
    assert one(p, "fluid.plausibility.pvtw.bw", None)[0].applicability == "not_applicable"
    assert one(p, "fluid.plausibility.density.oil", None)[0].applicability == "unknown"
    water(connection, vid, 1, 1.5, 1)
    p = preview.read_plausibility_preview(connection, vid, "populated")
    assert one(p, "fluid.plausibility.pvtw.bw", 1)[0].result == "fail"
    connection.execute("DELETE FROM pvtw WHERE version_id=?", (vid,))
    connection.execute("UPDATE fluid_model_versions SET phases='UNKNOWN' WHERE id=?", (vid,))
    p = preview.read_plausibility_preview(connection, vid, "unknown")
    assert one(p, "fluid.plausibility.pvtw.bw", None)[0].applicability == "unknown"


def test_malformed_region_keys_remain_independent_and_not_evaluated(connection):
    vid = version(connection)
    water(connection, vid, "bad-a", 1, 1)
    water(connection, vid, "bad-b", 1, 1)
    density(connection, vid, 1, "bad", 1000, 1)
    p = preview.read_plausibility_preview(connection, vid, "malformed")
    d = json.loads(p.evidence_bytes)
    entries = [e for e in d["instances"] if e["source_outcome"]["rule_id"] == "fluid.plausibility.pvtw.bw"]
    assert len(entries) == 2 and entries[0]["policy_rule_id"] != entries[1]["policy_rule_id"]
    assert all(e["source_outcome"]["scope"]["pvtnum"] is None for e in entries)
    assert all(e["source_outcome"]["reason"] == "invalid_pvtnum_evidence" for e in entries)
    assert one(p, "fluid.plausibility.density.oil", 1)[0].reason == "invalid_numeric_evidence"
    assert one(p, "fluid.plausibility.density.water", 1)[0].result == "pass"


@pytest.mark.parametrize("alteration", ["omit", "duplicate", "version", "bounds"])
def test_invalid_instance_coverage_refused(connection, alteration):
    vid = version(connection)
    water(connection, vid, 1, 1.3, 1)
    water(connection, vid, 2, 1, 1)
    d = read_fluid_qc_dataset(connection, vid)
    o = next(o for o in d["outcomes"] if o["rule_id"] == "fluid.plausibility.pvtw.bw")
    if alteration == "omit":
        d["outcomes"].remove(o)
    elif alteration == "duplicate":
        d["outcomes"].append(o)
    elif alteration == "version":
        o["rule_version"] = 2
    else:
        o["evidence"]["upper"] = 2
    with pytest.raises(qc.PolicyError):
        preview._project(d, "bad")


def test_caller_transaction_ownership(connection):
    vid = version(connection)
    connection.execute("BEGIN")
    water(connection, vid, 1, 1.3, 1)
    assert one(preview.read_plausibility_preview(connection, vid, "tx"),
               "fluid.plausibility.pvtw.bw", 1)[0].result == "fail"
    assert connection.in_transaction
    connection.execute("ROLLBACK")
    assert one(preview.read_plausibility_preview(connection, vid, "after"),
               "fluid.plausibility.pvtw.bw", None)[0].result == "not_evaluated"
