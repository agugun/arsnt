"""Actual stored-source and exact region/branch warning identity tests."""
import hashlib
import json
from collections import Counter

import pytest

from arsnt.core import qc_policy as qc
from arsnt.validators import fluid_curve_policy_preview as preview
from arsnt.validators.fluid_qc_dataset import read_fluid_qc_dataset
from tests.test_fluid_qc_dataset import connection, insert, version, key, references  # noqa: F401


def live(con, vid, reg, rs, p, *, bad_bo=False, bad_mu=False):
    insert(con, vid, "pvto", pvtnum=reg, rs=rs, pressure=p, bo=1.2, mu_o=1, is_saturated=1)
    insert(con, vid, "pvto", pvtnum=reg, rs=rs, pressure=p+30,
           bo=1.3 if bad_bo else 1.1, mu_o=0.9 if bad_mu else 1.1, is_saturated=0)


def findings(p, acknowledgments=()):
    s = p.snapshot
    return qc.evaluate(s.catalog, s.profile, s.run.identity, s.run, acknowledgments)


def instance(p, base, reg=None, rs=None):
    raw = json.loads(p.evidence_bytes)
    entry = next(e for e in raw["instances"] if e["source_outcome"]["rule_id"] == base
                 and e["source_outcome"]["scope"]["pvtnum"] == reg
                 and e["source_outcome"]["scope"]["branch_rs"] == rs)
    return next(o for o in p.snapshot.run.observations if o.rule_id == entry["policy_rule_id"])


def test_actual_regions_branch_warnings_have_exact_independent_identities(connection):
    con = connection
    vid = version(con)
    con.execute("UPDATE fluid_model_versions SET has_disgas=1,phases='OIL' WHERE id=?", (vid,))
    for reg in (1, 2):
        live(con, vid, reg, 10, 100, bad_mu=True)
        live(con, vid, reg, 20, 200, bad_mu=True)
    changes = con.total_changes
    p = preview.read_curve_preview(con, vid, "curve")
    assert p == preview.read_curve_preview(con, vid, "curve")
    assert con.total_changes == changes and not con.in_transaction
    assert p.evidence_sha256 == hashlib.sha256(p.evidence_bytes).hexdigest()
    d = json.loads(p.evidence_bytes)
    assert d["stored_source_fingerprint"]["sha256"] == p.snapshot.run.identity.revision_sha256
    assert len(d["instances"]) == 28  # 11 per live-oil region + 3 each absent PVDO/PVDG
    assert len({entry["source_outcome"]["rule_id"] for entry in d["instances"]}) == 13
    expected = Counter((o["rule_id"], o["rule_version"], o["result"], o["reason"])
                       for o in read_fluid_qc_dataset(con, vid)["outcomes"]
                       if o["rule_id"].startswith("fluid.curve."))
    actual = Counter((o["rule_id"], o["rule_version"], o["result"], o["reason"])
                     for o in (e["source_outcome"] for e in d["instances"]))
    assert actual == expected
    rows = {key(r["ref"]) for t in d["tables"] for r in t["rows"]}
    for observation in p.snapshot.run.observations:
        for ref in observation.evidence:
            assert ref.sha256 == p.evidence_sha256
            if ref.anchor.startswith("/instances"):
                entry = d["instances"][int(ref.anchor.split("/")[2])]
                assert entry["policy_rule_id"] == observation.rule_id
                assert set(references(entry["source_outcome"])) <= rows
    f = findings(p)
    warnings = [x for x in f.findings if x.blocker == "material_warning_unacknowledged"]
    assert len(warnings) == 4 and len({w.finding_sha256 for w in warnings}) == 4
    assert not f.eligible
    a = qc.WarningAcknowledgment(warnings[0].finding_sha256, "engineer", "test justification", True)
    assert sum(x.blocker == "material_warning_unacknowledged" for x in findings(p, (a,)).findings) == 3
    all_acks = tuple(qc.WarningAcknowledgment(w.finding_sha256, "engineer", "test only", True)
                     for w in warnings)
    assert findings(p, all_acks).eligible  # Narrow scope only; no production decision.
    first = instance(p, "fluid.curve.pvto.undersaturated_mu", 1, 10)
    other = instance(p, "fluid.curve.pvto.undersaturated_mu", 2, 10)
    assert first.rule_id != other.rule_id and first.sha256 != other.sha256
    con.execute("UPDATE pvto SET mu_o=0.8 WHERE version_id=? AND pvtnum=1 AND rs=10 AND is_saturated=0", (vid,))
    changed = preview.read_curve_preview(con, vid, "curve")
    assert changed.snapshot.catalog.sha256 == p.snapshot.catalog.sha256  # same topology
    assert changed.snapshot.run.identity.sha256 != p.snapshot.run.identity.sha256
    assert changed.evidence_sha256 != p.evidence_sha256
    with pytest.raises(qc.PolicyError, match="stale"):
        findings(changed, (a,))
    assert read_fluid_qc_dataset(con, vid)["engineering_eligibility"] == "not_evaluated"
    live(con, vid, 2, 30, 300)
    expanded = preview.read_curve_preview(con, vid, "curve")
    assert expanded.snapshot.catalog.sha256 != p.snapshot.catalog.sha256
    assert instance(expanded, "fluid.curve.pvto.undersaturated_mu", 1, 10).rule_id == first.rule_id


def test_curve_mandatory_failure_and_insufficient_comparisons(connection):
    vid = version(connection)
    live(connection, vid, 1, 10, 100, bad_bo=True)
    p = preview.read_curve_preview(connection, vid, "incomplete")
    bo = instance(p, "fluid.curve.pvto.undersaturated_bo", 1, 10)
    line = instance(p, "fluid.curve.pvto.saturated_pressure", 1)
    by_id = {f.rule_id: f for f in findings(p).findings}
    assert by_id[bo.rule_id].blocker == "mandatory_failed"
    assert by_id[line.rule_id].blocker == "mandatory_not_evaluated"
    assert line.reason == "insufficient_pairs"
    with pytest.raises(qc.PolicyError, match="not refer"):
        findings(p, (qc.WarningAcknowledgment(bo.sha256, "engineer", "cannot waive", True),))


def test_empty_tables_require_presence_proof_and_invalid_grouping_is_not_na(connection):
    vid = version(connection)
    connection.execute("UPDATE fluid_model_versions SET has_disgas=1,has_vapoil=0 WHERE id=?", (vid,))
    p = preview.read_curve_preview(connection, vid, "empty")
    required = instance(p, "fluid.curve.pvto.saturated_count")
    alternate = instance(p, "fluid.curve.pvdo.minimum_rows")
    assert required.result == "not_evaluated" and required.applicability == "unknown"
    assert alternate.applicability == "not_applicable" and len(alternate.evidence) == 2
    connection.execute("UPDATE fluid_model_versions SET has_disgas=2 WHERE id=?", (vid,))
    p = preview.read_curve_preview(connection, vid, "unknown")
    assert instance(p, "fluid.curve.pvdo.minimum_rows").applicability == "unknown"
    insert(connection, vid, "pvto", pvtnum=1, rs="bad", pressure=100, bo=1, mu_o=1, is_saturated=1)
    p = preview.read_curve_preview(connection, vid, "invalid")
    obs = instance(p, "fluid.curve.pvto.saturated_count")
    assert obs.applicability == "unknown" and obs.reason == "invalid_grouping_or_saturation_evidence"


@pytest.mark.parametrize("unit", ["METRIC", "FIELD"])
def test_populated_simple_curve_even_when_alternate(connection, unit):
    vid = version(connection, unit=unit)
    connection.execute("UPDATE fluid_model_versions SET has_disgas=1 WHERE id=?", (vid,))
    for reg in (1, 2):
        for pressure, bo in ((100, 1.1), (200, 1.2 if reg == 1 else 1.0)):
            insert(connection, vid, "pvdo", pvtnum=reg, pressure=pressure, bo=bo, mu_o=1)
    p = preview.read_curve_preview(connection, vid, "simple")
    assert instance(p, "fluid.curve.pvdo.fvf_decreasing", 1).result == "fail"
    assert instance(p, "fluid.curve.pvdo.fvf_decreasing", 2).result == "pass"
    first = json.loads(p.evidence_bytes)["instances"]
    o = next(e["source_outcome"] for e in first if e["source_outcome"]["rule_id"] == "fluid.curve.pvdo.fvf_decreasing"
             and e["source_outcome"]["scope"]["pvtnum"] == 1)
    assert o["evidence"]["axis_unit"] == ("bar" if unit == "METRIC" else "psia")
    assert len(o["evidence"]["violating_pairs"]) == 1


@pytest.mark.parametrize("alteration", ["omitted", "duplicate", "version"])
def test_incomplete_or_invalid_projected_instance_refused(connection, alteration):
    vid = version(connection)
    live(connection, vid, 1, 10, 100)
    live(connection, vid, 1, 20, 200)
    d = read_fluid_qc_dataset(connection, vid)
    o = next(o for o in d["outcomes"] if o["rule_id"] == "fluid.curve.pvto.undersaturated_mu")
    if alteration == "omitted":
        d["outcomes"].remove(o)
    elif alteration == "duplicate":
        d["outcomes"].append(o)
    else:
        o["rule_version"] = 2
    with pytest.raises(qc.PolicyError):
        preview._project(d, "invalid")
