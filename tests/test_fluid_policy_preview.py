"""Scoped engineering-policy preview tests using actual stored source rows."""
import hashlib
import json

import pytest

from arsnt.core import qc_policy as qc
from arsnt.validators import fluid_numeric, fluid_presence
from arsnt.validators.fluid_policy_preview import SCOPE, catalog, read_preview
from arsnt.validators.fluid_qc_dataset import read_fluid_qc_dataset
from tests.test_fluid_qc_dataset import connection, insert, populate, version, key, references  # noqa: F401


def findings(preview):
    s = preview.snapshot
    return {f.rule_id: f for f in qc.evaluate(s.catalog, s.profile, s.run.identity, s.run).findings}


def test_catalog_has_exact_existing_rules_not_warning_promotions():
    c = catalog()
    expected = {r.rule_id for r in (*fluid_presence.RULES, *fluid_numeric.RULES)}
    assert c.scope == SCOPE and len(c.rules) == len(expected) == 32
    assert {r.rule_id for r in c.rules} == expected
    assert all(r.severity == "mandatory" and not r.materiality_configurable for r in c.rules)
    assert c.sha256 == catalog().sha256


def test_exact_actual_source_preview_and_no_writes(connection):
    vid = version(connection)
    populate(connection, vid)
    changes = connection.total_changes
    p = read_preview(connection, vid, "preview-1")
    assert p == read_preview(connection, vid, "preview-1")
    assert connection.total_changes == changes and not connection.in_transaction
    assert hashlib.sha256(p.evidence_bytes).hexdigest() == p.evidence_sha256
    document = json.loads(p.evidence_bytes)
    identity = p.snapshot.run.identity
    assert identity.scope == SCOPE and identity.subject_id == f"fluid:{vid}"
    assert identity.revision_sha256 == document["stored_source_fingerprint"]["sha256"]
    assert identity.dependencies_sha256 == hashlib.sha256(json.dumps(
        document["dependencies"], sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()
    assert document["dependencies"]["external_dependencies_evaluated"] == []
    assert len(p.snapshot.run.observations) == 32
    rows = {key(r["ref"]) for t in document["tables"] for r in t["rows"]}
    for observation in p.snapshot.run.observations:
        for ref in observation.evidence:
            assert ref.sha256 == p.evidence_sha256
            number = int(ref.anchor.split("/")[-1])
            outcome = document["outcomes"][number]
            assert outcome["rule_id"] == observation.rule_id
            assert set(references(outcome)) <= rows
    # The fixture has trend, depth-consistency and plausibility failures,
    # intentionally outside this scope. No public engineering eligibility.
    assert read_fluid_qc_dataset(connection, vid)["engineering_eligibility"] == "not_evaluated"
    assert not hasattr(p, "eligible")
    assert all(f.blocker is None for f in findings(p).values())


def test_empty_required_alternate_optional_and_unknown(connection):
    vid = version(connection)
    # Explicit live oil and dry gas; defaults are not used as assumptions.
    connection.execute("UPDATE fluid_model_versions SET has_disgas=1,has_vapoil=0 WHERE id=?", (vid,))
    p = read_preview(connection, vid, "empty")
    f = findings(p)
    assert f["fluid.table_presence.pvto"].blocker == "mandatory_failed"
    assert f["fluid.numeric.pvto.bo"].blocker == "mandatory_not_evaluated"
    assert f["fluid.numeric.pvdo.bo"].outcome == "not_applicable"
    assert f["fluid.numeric.rsvd.rs"].outcome == "not_applicable"
    assert len(next(o for o in p.snapshot.run.observations if o.rule_id == "fluid.numeric.pvdo.bo").evidence) == 2
    connection.execute("UPDATE fluid_model_versions SET phases='UNKNOWN' WHERE id=?", (vid,))
    f = findings(read_preview(connection, vid, "unknown"))
    assert f["fluid.table_presence.pvdo"].blocker == "mandatory_not_evaluated"
    assert f["fluid.numeric.pvdo.bo"].blocker == "mandatory_not_evaluated"
    assert f["fluid.numeric.density.oil"].blocker == "mandatory_not_evaluated"


@pytest.mark.parametrize("unit", ["METRIC", "FIELD"])
def test_invalid_cell_in_populated_alternate_table_blocks_and_changes_identity(connection, unit):
    vid = version(connection, unit=unit)
    connection.execute("UPDATE fluid_model_versions SET has_disgas=1 WHERE id=?", (vid,))
    insert(connection, vid, "pvdo", pvtnum=1, pressure=100, bo=1.1, mu_o=1)
    before = read_preview(connection, vid, "same-id")
    assert findings(before)["fluid.numeric.pvdo.bo"].outcome == "pass"
    connection.execute("UPDATE pvdo SET bo='bad' WHERE version_id=?", (vid,))
    after = read_preview(connection, vid, "same-id")
    assert after.snapshot.catalog.sha256 == before.snapshot.catalog.sha256 == catalog().sha256
    assert after.snapshot.run.identity.sha256 != before.snapshot.run.identity.sha256
    assert after.evidence_sha256 != before.evidence_sha256
    assert findings(after)["fluid.table_presence.pvdo"].outcome == "not_applicable"
    assert findings(after)["fluid.numeric.pvdo.bo"].blocker == "mandatory_failed"
    observation = next(o for o in after.snapshot.run.observations if o.rule_id == "fluid.numeric.pvdo.bo")
    raw = json.loads(after.evidence_bytes)["outcomes"][int(observation.evidence[0].anchor.split("/")[-1])]
    assert raw["evidence"]["issues"][0]["observed"] == {"kind": "text", "value": "bad"}
    with pytest.raises(qc.PolicyError, match="stale"):
        s = after.snapshot
        qc.evaluate(s.catalog, s.profile, before.snapshot.run.identity, s.run)


def test_caller_transaction_remains_open(connection):
    vid = version(connection)
    connection.execute("BEGIN")
    insert(connection, vid, "pvtw", pvtnum=1, p_ref=100, bw=1, mu_w=1, cw=0)
    assert findings(read_preview(connection, vid, "uncommitted"))["fluid.numeric.pvtw.bw"].outcome == "pass"
    assert connection.in_transaction
    connection.execute("ROLLBACK")
    assert findings(read_preview(connection, vid, "rolled-back"))["fluid.numeric.pvtw.bw"].blocker == "mandatory_not_evaluated"


def test_empty_alternate_table_needs_known_switch(connection):
    vid = version(connection)
    connection.execute("UPDATE fluid_model_versions SET has_disgas=2 WHERE id=?", (vid,))
    f = findings(read_preview(connection, vid, "invalid-switch"))
    assert f["fluid.table_presence.pvto"].blocker == "mandatory_not_evaluated"
    assert f["fluid.numeric.pvto.bo"].blocker == "mandatory_not_evaluated"
    assert f["fluid.numeric.pvdo.bo"].blocker == "mandatory_not_evaluated"
