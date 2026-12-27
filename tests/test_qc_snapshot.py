"""Synthetic snapshots: no production acceptance or source verification."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json

import pytest

from arsnt.core import qc_policy as qc, qc_snapshot as store
from tests.test_qc_policy import context, obs, run  # noqa: F401 (fixture)


def snapshot(context, **kwargs):
    catalog, profile, identity = context
    return store.PolicySnapshot(catalog, profile, run(identity, **kwargs))


def path_for(tmp_path, context):
    return tmp_path / "qc-policy-v1" / f"{context[2].sha256}.json"


def test_round_trip_preserves_blocked_findings(tmp_path, context):
    catalog, profile, identity = context
    s = snapshot(context, required=obs(identity, "required", "fail"),
                 comparison=obs(identity, "comparison", "fail"),
                 diagnostic=obs(identity, "diagnostic", "not_evaluated",
                                reason="unavailable", evidence=()))
    digest = store.publish(tmp_path, identity, s)
    assert digest == hashlib.sha256(path_for(tmp_path, context).read_bytes()).hexdigest()
    loaded = store.load(tmp_path, identity, digest)
    assert loaded == s
    assert loaded.run.sha256 == s.run.sha256
    result = qc.evaluate(catalog, profile, identity, loaded.run)
    assert not result.eligible
    assert {f.blocker for f in result.findings} == {
        "mandatory_failed", "material_warning_unacknowledged", None}


def test_canonical_identical_retry_and_no_replacement(tmp_path, context):
    identity = context[2]
    s = snapshot(context)
    digest = store.publish(tmp_path, identity, s)
    reversed_s = replace(s, catalog=replace(s.catalog, rules=s.catalog.rules[::-1]),
                         run=replace(s.run, observations=s.run.observations[::-1]))
    assert store.publish(tmp_path, identity, reversed_s) == digest
    different = snapshot(context, required=obs(identity, "required", "fail"))
    with pytest.raises(qc.PolicyError, match="already published"):
        store.publish(tmp_path, identity, different)
    assert store.load(tmp_path, identity, digest) == s
    assert list(path_for(tmp_path, context).parent.iterdir()) == [path_for(tmp_path, context)]


def test_requires_explicit_complete_records(tmp_path, context):
    identity = context[2]
    s = snapshot(context)
    for invalid in (
        replace(s, run=replace(s.run, execution="running")),
        replace(s, run=replace(s.run, observations=s.run.observations[:-1])),
        replace(s, run=replace(s.run, identity=replace(identity, revision_sha256="d" * 64))),
    ):
        with pytest.raises(qc.PolicyError):
            store.publish(tmp_path, identity, invalid)
    assert not path_for(tmp_path, context).exists()


def test_valid_na_and_profile_override_round_trip(tmp_path, context):
    catalog, profile, identity = context
    profile = replace(profile, overrides=(qc.MaterialityOverride("comparison", "advisory", "fixture"),))
    identity = replace(identity, profile_sha256=profile.sha256)
    s = store.PolicySnapshot(catalog, profile, run(identity, required=obs(
        identity, "required", "not_evaluated", applicability="not_applicable", reason="phase_absent")))
    digest = store.publish(tmp_path, identity, s)
    assert store.load(tmp_path, identity, digest) == s


@pytest.mark.parametrize("alteration", ["schema", "version", "extra", "nested_extra", "missing", "duplicate", "noncanonical", "garbage", "stale", "wrong_type"])
def test_strict_read_even_with_matching_file_digest(tmp_path, context, alteration):
    identity = context[2]
    store.publish(tmp_path, identity, snapshot(context))
    path = path_for(tmp_path, context)
    document = json.loads(path.read_bytes())
    if alteration == "schema":
        document["schema"] = "other"
    elif alteration == "version":
        document["version"] = 2
    elif alteration == "extra":
        document["verdict"] = "approved"
    elif alteration == "nested_extra":
        document["run"]["observations"][0]["accepted"] = True
    elif alteration == "missing":
        document["run"]["observations"][0].pop("reason")
    elif alteration == "stale":
        document["run"]["identity"]["subject_id"] = "different"
    elif alteration == "wrong_type":
        document["catalog"]["rules"][0]["na_reasons"] = {}
    raw = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("ascii")
    if alteration == "duplicate":
        raw = b'{"version":1,' + raw[1:]
    elif alteration == "noncanonical":
        raw += b"\n"
    elif alteration == "garbage":
        raw = b"{"
    path.write_bytes(raw)
    with pytest.raises(qc.PolicyError):
        store.load(tmp_path, identity, hashlib.sha256(raw).hexdigest())


def test_digest_mismatch_and_no_silent_repair(tmp_path, context):
    identity = context[2]
    s = snapshot(context)
    digest = store.publish(tmp_path, identity, s)
    path = path_for(tmp_path, context)
    path.write_bytes(b"corrupt")
    with pytest.raises(qc.PolicyError, match="digest mismatch"):
        store.load(tmp_path, identity, digest)
    with pytest.raises(qc.PolicyError, match="already published"):
        store.publish(tmp_path, identity, s)
    assert path.read_bytes() == b"corrupt"


def test_wrong_identity_and_missing_file(tmp_path, context):
    identity = context[2]
    digest = store.publish(tmp_path, identity, snapshot(context))
    other = replace(identity, dependencies_sha256="e" * 64)
    with pytest.raises(qc.PolicyError, match="missing"):
        store.load(tmp_path, other, digest)
    # Even copying exact trusted bytes to the other identity's name cannot pass.
    (path_for(tmp_path, context).parent / f"{other.sha256}.json").write_bytes(
        path_for(tmp_path, context).read_bytes())
    with pytest.raises(qc.PolicyError, match="identity"):
        store.load(tmp_path, other, digest)


def test_concurrent_publishers(tmp_path, context):
    identity = context[2]
    s = snapshot(context)
    with ThreadPoolExecutor(max_workers=8) as pool:
        digests = list(pool.map(lambda _: store.publish(tmp_path, identity, s), range(16)))
    assert len(set(digests)) == 1
    assert store.load(tmp_path, identity, digests[0]) == s
    assert list(path_for(tmp_path, context).parent.iterdir()) == [path_for(tmp_path, context)]


def test_publication_failure_leaves_no_partial_file(tmp_path, context, monkeypatch):
    def fail(*args):
        raise OSError("simulated link failure")
    monkeypatch.setattr(store.os, "link", fail)
    with pytest.raises(OSError, match="link failure"):
        store.publish(tmp_path, context[2], snapshot(context))
    assert not list(path_for(tmp_path, context).parent.iterdir())


def test_symlink_target_refused(tmp_path, context):
    path = path_for(tmp_path, context)
    path.parent.mkdir()
    target = tmp_path / "unrelated"
    target.write_bytes(b"unchanged")
    path.symlink_to(target)
    with pytest.raises(qc.PolicyError, match="regular file"):
        store.publish(tmp_path, context[2], snapshot(context))
    assert target.read_bytes() == b"unchanged"


def test_concurrent_different_snapshots_one_wins(tmp_path, context):
    identity = context[2]
    candidates = (snapshot(context), snapshot(context, required=obs(identity, "required", "fail")))

    def publish_candidate(candidate):
        try:
            return store.publish(tmp_path, identity, candidate)
        except qc.PolicyError as exc:
            assert "already published" in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(publish_candidate, candidates))
    assert sum(digest is not None for digest in result) == 1
    winner = next(i for i, digest in enumerate(result) if digest is not None)
    assert store.load(tmp_path, identity, result[winner]) == candidates[winner]
