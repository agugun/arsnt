"""Exact stored region/depth scope and draft policy evidence."""
import hashlib
import json
from collections import Counter

import pytest

from arsnt.core import qc_policy as qc
from arsnt.validators import fluid_region_depth_policy_preview as preview
from arsnt.validators.fluid_qc_dataset import read_fluid_qc_dataset
from tests.test_fluid_qc_dataset import connection, insert, version, key, references  # noqa: F401


def pvto(con, vid, reg, rs, p, sat=1):
    insert(con, vid, "pvto", pvtnum=reg, rs=rs, pressure=p, bo=1.1, mu_o=1, is_saturated=sat)


def evaluate(p, acks=()):
    s = p.snapshot
    return qc.evaluate(s.catalog, s.profile, s.run.identity, s.run, acks)


def one(p, rule, eqlnum=None):
    raw = json.loads(p.evidence_bytes)
    entry = next(e for e in raw["instances"] if e["source_outcome"]["rule_id"] == rule
                 and e["source_outcome"]["scope"].get("eqlnum") == eqlnum)
    return next(o for o in p.snapshot.run.observations if o.rule_id == entry["policy_rule_id"]), entry["source_outcome"]


def test_actual_region_gap_and_present_table_coverage(connection):
    con = connection
    vid = version(con)
    con.execute("UPDATE fluid_model_versions SET phases='OIL',has_disgas=1 WHERE id=?", (vid,))
    pvto(con, vid, 1, 20, 100)
    pvto(con, vid, 3, 20, 100)
    insert(con, vid, "density", pvtnum=1, oil=850, water=1000, gas=1)
    changes = con.total_changes
    p = preview.read_region_depth_preview(con, vid, "regions")
    assert p == preview.read_region_depth_preview(con, vid, "regions")
    assert con.total_changes == changes and not con.in_transaction
    assert p.evidence_sha256 == hashlib.sha256(p.evidence_bytes).hexdigest()
    obs, raw = one(p, "fluid.region.contiguous")
    assert obs.result == "fail" and raw["evidence"]["observed"] == [1, 3]
    assert raw["evidence"]["expected"] == [1, 2]
    obs, raw = one(p, "fluid.region.density.coverage")
    assert obs.result == "fail" and raw["evidence"]["observed"] == [1]
    assert raw["evidence"]["expected"] == [1, 3]
    assert one(p, "fluid.region.pvdo.coverage")[0].applicability == "not_applicable"
    assert len(one(p, "fluid.region.pvdo.coverage")[0].evidence) == 2
    assert one(p, "fluid.depth.rsvd_pbvd_exclusive")[0].applicability == "not_applicable"
    assert one(p, "fluid.depth.rsvd_range")[0].applicability == "not_applicable"
    assert not evaluate(p).eligible
    d = json.loads(p.evidence_bytes)
    assert len({e["source_outcome"]["rule_id"] for e in d["instances"]}) == 10
    expected = Counter((o["rule_id"], o["rule_version"], o["result"], o["reason"])
                       for o in read_fluid_qc_dataset(con, vid)["outcomes"]
                       if o["rule_id"].startswith(("fluid.region.", "fluid.depth.")))
    actual = Counter((o["rule_id"], o["rule_version"], o["result"], o["reason"])
                     for o in (e["source_outcome"] for e in d["instances"]))
    assert actual == expected
    assert d["stored_source_fingerprint"]["sha256"] == p.snapshot.run.identity.revision_sha256
    rows = {key(r["ref"]) for t in d["tables"] for r in t["rows"]}
    for obs in p.snapshot.run.observations:
        for ref in obs.evidence:
            assert ref.sha256 == p.evidence_sha256
            if ref.anchor.startswith("/instances"):
                entry = d["instances"][int(ref.anchor.split("/")[2])]
                assert entry["policy_rule_id"] == obs.rule_id
                assert set(references(entry["source_outcome"])) <= rows


def test_empty_required_unknown_and_invalid_regions(connection):
    vid = version(connection)
    connection.execute("UPDATE fluid_model_versions SET phases='OIL',has_disgas=1 WHERE id=?", (vid,))
    p = preview.read_region_depth_preview(connection, vid, "empty")
    assert one(p, "fluid.region.contiguous")[0].applicability == "unknown"
    assert one(p, "fluid.region.pvto.coverage")[0].applicability == "unknown"
    assert one(p, "fluid.region.pvdo.coverage")[0].applicability == "not_applicable"
    connection.execute("UPDATE fluid_model_versions SET has_disgas=2 WHERE id=?", (vid,))
    p = preview.read_region_depth_preview(connection, vid, "unknown")
    assert one(p, "fluid.region.pvdo.coverage")[0].applicability == "unknown"
    insert(connection, vid, "pvdo", pvtnum="bad", pressure=100, bo=1, mu_o=1)
    p = preview.read_region_depth_preview(connection, vid, "bad-region")
    obs, _ = one(p, "fluid.region.contiguous")
    assert obs.result == "not_evaluated" and obs.reason == "invalid_region_evidence"


@pytest.mark.parametrize("unit", ["METRIC", "FIELD"])
def test_depth_global_reference_ties_and_warning_isolation(connection, unit):
    vid = version(connection, unit=unit)
    pvto(connection, vid, 1, 30, 100)
    pvto(connection, vid, 2, 30, 200)
    pvto(connection, vid, 2, 99, 300, sat=0)  # RSVD must not use unsaturated Rs
    insert(connection, vid, "rsvd", eqlnum=7, depth=1000, rs=31)
    insert(connection, vid, "rsvd", eqlnum=8, depth=1100, rs=32)
    insert(connection, vid, "pbvd", eqlnum=7, depth=1000, pb=301)  # overlap
    insert(connection, vid, "pbvd", eqlnum=9, depth=1200, pb=300)  # unsaturated max pressure
    p = preview.read_region_depth_preview(connection, vid, "range")
    a, raw = one(p, "fluid.depth.rsvd_range", 7)
    b, _ = one(p, "fluid.depth.rsvd_range", 8)
    assert a.result == b.result == "fail" and a.rule_id != b.rule_id and a.sha256 != b.sha256
    assert raw["evidence"]["reference_max"] == 30
    assert raw["evidence"]["relative_tolerance"] == 1e-9
    assert len(raw["evidence"]["reference_rows"]) == 2
    assert raw["evidence"]["depth_unit"] == ("m" if unit == "METRIC" else "ft")
    exclusive, raw = one(p, "fluid.depth.rsvd_pbvd_exclusive")
    assert exclusive.result == "fail" and raw["evidence"]["overlap_eqlnums"] == [7]
    pb, raw = one(p, "fluid.depth.pbvd_range", 9)
    assert pb.result == "pass" and raw["evidence"]["reference_max"] == 300
    assert one(p, "fluid.depth.pbvd_range", 7)[0].result == "fail"
    f = evaluate(p)
    assert sum(x.blocker == "material_warning_unacknowledged" for x in f.findings) == 2
    ack = qc.WarningAcknowledgment(a.sha256, "engineer", "fixture", True)
    f = {x.rule_id: x for x in evaluate(p, (ack,)).findings}
    assert f[a.rule_id].blocker is None and f[b.rule_id].blocker == "material_warning_unacknowledged"
    assert f[exclusive.rule_id].blocker == "mandatory_failed"
    with pytest.raises(qc.PolicyError, match="not refer"):
        evaluate(p, (qc.WarningAcknowledgment(exclusive.sha256, "engineer", "cannot waive", True),))
    connection.execute("UPDATE rsvd SET rs=33 WHERE version_id=? AND eqlnum=7", (vid,))
    changed = preview.read_region_depth_preview(connection, vid, "range")
    assert changed.snapshot.catalog.sha256 == p.snapshot.catalog.sha256
    assert changed.evidence_sha256 != p.evidence_sha256
    with pytest.raises(qc.PolicyError, match="stale"):
        evaluate(changed, (ack,))
    assert read_fluid_qc_dataset(connection, vid)["engineering_eligibility"] == "not_evaluated"


def test_populated_profiles_with_missing_reference_not_na(connection):
    vid = version(connection)
    insert(connection, vid, "rsvd", eqlnum=1, depth=1000, rs=1)
    insert(connection, vid, "pbvd", eqlnum=2, depth=1000, pb=100)
    p = preview.read_region_depth_preview(connection, vid, "missing-ref")
    for name, eql in (("fluid.depth.rsvd_range", 1), ("fluid.depth.pbvd_range", 2)):
        obs, _ = one(p, name, eql)
        assert obs.result == "not_evaluated" and obs.reason == "pvto_empty"
        assert obs.applicability == "unknown"
    assert one(p, "fluid.depth.rsvd_pbvd_exclusive")[0].result == "pass"
    by_id = {x.rule_id: x for x in evaluate(p).findings}
    assert by_id[one(p, "fluid.depth.pbvd_range", 2)[0].rule_id].blocker == "mandatory_not_evaluated"


@pytest.mark.parametrize("alteration", ["omitted", "duplicate", "version"])
def test_scope_coverage_refused(connection, alteration):
    vid = version(connection)
    pvto(connection, vid, 1, 30, 100)
    for reg in (1, 2):
        insert(connection, vid, "rsvd", eqlnum=reg, depth=1000, rs=40)
    d = read_fluid_qc_dataset(connection, vid)
    o = next(o for o in d["outcomes"] if o["rule_id"] == "fluid.depth.rsvd_range")
    if alteration == "omitted":
        d["outcomes"].remove(o)
    elif alteration == "duplicate":
        d["outcomes"].append(o)
    else:
        o["rule_version"] = 2
    with pytest.raises(qc.PolicyError):
        preview._project(d, "invalid")


def test_invalid_eqlnum_refuses_false_scope_and_keeps_caller_transaction(connection):
    vid = version(connection)
    connection.execute("BEGIN")
    insert(connection, vid, "rsvd", eqlnum="bad", depth=1000, rs=10)
    p = preview.read_region_depth_preview(connection, vid, "bad-eql")
    assert one(p, "fluid.depth.rsvd_pbvd_exclusive")[0].reason == "invalid_eqlnum_evidence"
    assert one(p, "fluid.depth.rsvd_range")[0].applicability == "unknown"
    assert connection.in_transaction
    connection.execute("ROLLBACK")
    p = preview.read_region_depth_preview(connection, vid, "empty-eql")
    assert one(p, "fluid.depth.rsvd_range")[0].applicability == "not_applicable"
