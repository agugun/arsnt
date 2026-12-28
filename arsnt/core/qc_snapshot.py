"""Immutable, internal QC policy snapshot storage (#548).

Publication is not engineering acceptance. The file store must be Core-controlled;
callers must independently verify original evidence and retain the returned digest
in an authoritative record. Neither a file's existence nor its contents authorize
approval. No production validator or approval endpoint uses this module yet.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from . import qc_policy as qc


SCHEMA = "arsnt.qc_policy_snapshot"
VERSION = 1


@dataclass(frozen=True)
class PolicySnapshot:
    catalog: qc.RuleCatalog
    profile: qc.RuleProfile
    run: qc.QCRun


def _validate(snapshot: PolicySnapshot, expected: qc.RunIdentity) -> None:
    result = qc.evaluate(snapshot.catalog, snapshot.profile, expected, snapshot.run)
    if snapshot.run.execution != "complete":
        raise qc.PolicyError("only complete QC runs can be published")
    if any(f.blocker == "missing_rule_record" for f in result.findings):
        raise qc.PolicyError("snapshot needs every expected rule record")
    # A complete record may still contain failures or unavailable evidence.


def _encode(snapshot: PolicySnapshot) -> bytes:
    return json.dumps({"schema": SCHEMA, "version": VERSION, **asdict(snapshot)},
                      ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("ascii")


def _decode(raw: bytes) -> PolicySnapshot:
    try:
        data = json.loads(raw)
        if (not isinstance(data, dict) or data.get("schema") != SCHEMA
                or type(data.get("version")) is not int or data["version"] != VERSION):
            raise qc.PolicyError("unsupported QC snapshot schema/version")
        catalog = data["catalog"]
        profile = data["profile"]
        run = data["run"]
        snapshot = PolicySnapshot(
            qc.RuleCatalog(**{**catalog, "rules": tuple(
                qc.RuleSpec(**{**rule, "na_reasons": tuple(rule["na_reasons"])}) for rule in catalog["rules"])}),
            qc.RuleProfile(**{**profile, "overrides": tuple(
                qc.MaterialityOverride(**override) for override in profile["overrides"])}),
            qc.QCRun(**{**run, "identity": qc.RunIdentity(**run["identity"]), "observations": tuple(
                qc.RuleObservation(**{**obs, "evidence": tuple(qc.EvidenceRef(**ref) for ref in obs["evidence"])})
                for obs in run["observations"])}),
        )
        # Exact canonical bytes also reject duplicate keys, omitted default fields,
        # unknown envelope fields, noncanonical ordering and coercible wrong types.
        if _encode(snapshot) != raw:
            raise qc.PolicyError("noncanonical QC snapshot")
        return snapshot
    except qc.PolicyError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        raise qc.PolicyError("malformed QC snapshot") from exc


def _path(file_store: Path, expected: qc.RunIdentity) -> Path:
    return Path(file_store) / "qc-policy-v1" / f"{expected.sha256}.json"


def _read(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise qc.PolicyError("QC snapshot missing or not a regular file")
    return path.read_bytes()


def publish(file_store: Path, expected: qc.RunIdentity, snapshot: PolicySnapshot) -> str:
    """Atomically publish one finalized snapshot per exact identity; return file SHA-256.

    An identical retry succeeds; a changed result needs a new run identity.
    Errors are propagated, never interpreted as acceptance. The filesystem must
    support same-directory hard links (no fallback to overwriting the target).
    """
    _validate(snapshot, expected)
    raw = _encode(snapshot)
    path = _path(file_store, expected)
    return _publish_bytes(path, raw)


def _publish_bytes(path: Path, raw: bytes) -> str:
    """Shared atomic create-if-absent primitive for internal QC records."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".qc-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, path)  # atomic create-if-absent; never replace
        except FileExistsError:
            if _read(path) != raw:
                raise qc.PolicyError("different QC snapshot already published for this identity")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return hashlib.sha256(raw).hexdigest()


def load(file_store: Path, expected: qc.RunIdentity, expected_file_sha256: str) -> PolicySnapshot:
    """Verify exact file bytes and identity against independent caller expectations."""
    qc._sha(expected_file_sha256, "expected QC snapshot file digest")
    raw = _read(_path(file_store, expected))
    if hashlib.sha256(raw).hexdigest() != expected_file_sha256:
        raise qc.PolicyError("QC snapshot file digest mismatch")
    snapshot = _decode(raw)
    _validate(snapshot, expected)
    return snapshot
