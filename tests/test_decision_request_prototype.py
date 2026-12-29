"""Tests for the offline prototype canonical engineer decision request contract (#655)."""
from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
import sys

import pytest

from arsnt.core.decision_request_prototype import (
    MAX_COMMENT_LEN,
    MAX_INT_VALUE,
    MAX_JSON_DEPTH,
    MAX_OPAQUE_ID_LEN,
    MAX_PROTOTYPE_TTL_SECONDS,
    MAX_REQUEST_BYTES,
    PROTOTYPE_DOMAIN,
    PROTOTYPE_SCHEMA_VERSION,
    DecisionContext,
    DecisionRequestError,
    DecisionSelection,
    EvidenceReference,
    PrototypeDecisionRequest,
    ScopeEvaluationBinding,
    WarningAcknowledgment,
    decision_request_digest,
    parse_canonical_decision_request,
    serialize_canonical_request,
)
from arsnt.fluid.acceptance_preflight import FluidAcceptancePreflight


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "prototype-decision-request-vectors-v1.json"
REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_fixture_bundle() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def _vector_dict(vector_id: str) -> dict:
    bundle = _load_fixture_bundle()
    for vec in bundle["vectors"]:
        if vec["vector_id"] == vector_id:
            return json.loads(vec["canonical_json"])
    raise AssertionError(f"missing vector {vector_id}")


def _canonical_bytes_from_dict(payload: dict) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


# ---------------------------------------------------------------------------
# 1. Deterministic fixture digest, round-trip, and cross-version vectors
# ---------------------------------------------------------------------------

def test_fixture_vectors_round_trip_and_pinned_digests():
    bundle = _load_fixture_bundle()
    assert bundle["prototype_only"] is True
    assert bundle["non_authorizing"] is True
    assert bundle["domain"] == PROTOTYPE_DOMAIN
    assert bundle["schema_version"] == PROTOTYPE_SCHEMA_VERSION
    assert len(bundle["vectors"]) >= 3

    seen_digests = set()
    for vec in bundle["vectors"]:
        raw = vec["canonical_json"].encode("utf-8")
        req = parse_canonical_decision_request(raw)
        assert req.purpose == vec["expected_purpose"]
        assert len(req.selections) == vec["expected_selection_count"]
        assert sum(len(s.warning_acknowledgments) for s in req.selections) == vec["expected_warning_count"]

        reserialized = serialize_canonical_request(req)
        assert reserialized == raw
        digest = decision_request_digest(req)
        assert digest == vec["canonical_sha256"]
        assert digest not in seen_digests
        seen_digests.add(digest)


def test_unicode_nfc_text_round_trips_deterministically():
    payload = _vector_dict("accept_single_fluid_with_warning")
    raw = _canonical_bytes_from_dict(payload)
    req = parse_canonical_decision_request(raw)
    ack = req.selections[0].warning_acknowledgments[0]
    assert "82 °C (12.4 µP) — café" in ack.justification
    assert serialize_canonical_request(req) == raw


# ---------------------------------------------------------------------------
# 2. Canonical byte ordering, whitespace, and Unicode strictness
# ---------------------------------------------------------------------------

def test_rejects_non_canonical_key_order_and_whitespace():
    payload = _vector_dict("accept_single_fluid_with_warning")
    # Pretty-printed JSON with spaces/newlines
    pretty = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
    with pytest.raises(DecisionRequestError, match="canonical UTF-8 JSON"):
        parse_canonical_decision_request(pretty)

    # Unsorted top-level key order
    reordered = {k: payload[k] for k in reversed(list(payload.keys()))}
    unsorted_bytes = json.dumps(
        reordered, ensure_ascii=False, sort_keys=False, separators=(",", ":")
    ).encode("utf-8")
    with pytest.raises(DecisionRequestError, match="canonical UTF-8 JSON"):
        parse_canonical_decision_request(unsorted_bytes)


def test_rejects_ascii_unicode_escape_and_non_nfc_unicode():
    payload = _vector_dict("accept_single_fluid_with_warning")
    # ASCII \u00e9 escape instead of canonical UTF-8 'é'
    escaped = json.dumps(
        payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    assert b"\\u00e9" in escaped
    with pytest.raises(DecisionRequestError, match="canonical UTF-8 JSON"):
        parse_canonical_decision_request(escaped)

    # NFD decomposed 'e\u0301' instead of NFC 'é'
    nfd_payload = copy.deepcopy(payload)
    nfd_payload["comment"] = "Re\u0301vision check"
    with pytest.raises(DecisionRequestError, match="NFC-normalized"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(nfd_payload))


@pytest.mark.parametrize(
    "bad_text,expected_err",
    [
        (" leading space", "leading or trailing whitespace"),
        ("trailing space ", "leading or trailing whitespace"),
        ("", "1.."),
        ("   ", "leading or trailing whitespace"),
        ("null\x00byte", "control characters"),
        ("bell\x07char", "control characters"),
        ("cr\rchar", "control characters"),
        ("bidi\u202espoof", "forbidden Unicode"),
        ("isolate\u2066spoof", "forbidden Unicode"),
        ("lrm\u200espoof", "forbidden Unicode"),
        ("linesep\u2028spoof", "forbidden Unicode"),
        ("bom\ufeffspoof", "forbidden Unicode"),
        ("a" * (MAX_COMMENT_LEN + 1), f"1..{MAX_COMMENT_LEN}"),
    ],
)
def test_rejects_invalid_unicode_and_control_characters_in_text(bad_text, expected_err):
    payload = _vector_dict("accept_single_fluid_with_warning")
    payload["comment"] = bad_text
    with pytest.raises(DecisionRequestError, match=expected_err):
        parse_canonical_decision_request(_canonical_bytes_from_dict(payload))


def test_rejects_utf8_bom_invalid_utf8_and_surrogates():
    raw = _canonical_bytes_from_dict(_vector_dict("accept_single_fluid_with_warning"))
    with pytest.raises(DecisionRequestError, match="UTF-8 BOM"):
        parse_canonical_decision_request(b"\xef\xbb\xbf" + raw)

    with pytest.raises(DecisionRequestError, match="valid UTF-8"):
        parse_canonical_decision_request(b"\xff\xfe" + raw)

    # Lone surrogate encoded as JSON escape \uD800
    surrogate_raw = raw.replace(b"non-authorizing", b"bad\\ud800text")
    with pytest.raises(DecisionRequestError, match="surrogate"):
        parse_canonical_decision_request(surrogate_raw)


def test_rejects_unsorted_arrays_at_every_level():
    # Unsorted selections
    consolidated = _vector_dict("accept_consolidated_multi_component")
    consolidated["selections"] = list(reversed(consolidated["selections"]))
    with pytest.raises(DecisionRequestError, match="strict canonical sorted order"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(consolidated))

    # Unsorted scopes
    single = _vector_dict("accept_single_fluid_with_warning")
    single["selections"][0]["scopes"] = list(reversed(single["selections"][0]["scopes"]))
    with pytest.raises(DecisionRequestError, match="strict canonical sorted order"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(single))

    # Unsorted evidence
    consolidated2 = _vector_dict("accept_consolidated_multi_component")
    consolidated2["selections"][0]["warning_acknowledgments"][0]["evidence"] = list(
        reversed(consolidated2["selections"][0]["warning_acknowledgments"][0]["evidence"])
    )
    with pytest.raises(DecisionRequestError, match="strict canonical sorted order"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(consolidated2))

    # Unsorted warnings
    two_warnings = _vector_dict("accept_single_fluid_with_warning")
    w1 = two_warnings["selections"][0]["warning_acknowledgments"][0]
    w2 = copy.deepcopy(w1)
    w2["rule_id"] = "fluid.curve.pvto.aaa_earlier"
    w2["finding_sha256"] = "0" * 64
    two_warnings["selections"][0]["warning_acknowledgments"] = [w1, w2]
    with pytest.raises(DecisionRequestError, match="strict canonical sorted order"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(two_warnings))


# ---------------------------------------------------------------------------
# 3. Tampering changes digest
# ---------------------------------------------------------------------------

def test_tampering_any_field_changes_digest():
    base_payload = _vector_dict("accept_single_fluid_with_warning")
    base_req = parse_canonical_decision_request(_canonical_bytes_from_dict(base_payload))
    base_digest = decision_request_digest(base_req)

    mutations = [
        ("context.workspace_id", lambda d: d["context"].__setitem__("workspace_id", "ws-proto-spe1-99")),
        ("context.audience", lambda d: d["context"].__setitem__("audience", "other-audience")),
        ("context.issuer", lambda d: d["context"].__setitem__("issuer", "other-issuer")),
        ("context.request_id", lambda d: d["context"].__setitem__("request_id", "req-proto-other")),
        ("context.expires_at", lambda d: d["context"].__setitem__("expires_at", "2026-12-29T10:16:00Z")),
        ("context.authority_registry_epoch", lambda d: d["context"].__setitem__("authority_registry_epoch", 8)),
        ("comment", lambda d: d.__setitem__("comment", "Modified comment.")),
        ("selection.version_id", lambda d: d["selections"][0].__setitem__("version_id", 4)),
        ("selection.revision_sha256", lambda d: d["selections"][0].__setitem__("revision_sha256", "0" * 64)),
        ("selection.dependency_manifest_sha256", lambda d: d["selections"][0].__setitem__("dependency_manifest_sha256", "0" * 64)),
        ("scope.policy_catalog_version", lambda d: d["selections"][0]["scopes"][0].__setitem__("policy_catalog_version", 3)),
        ("warning.justification", lambda d: d["selections"][0]["warning_acknowledgments"][0].__setitem__("justification", "Changed justification.")),
        ("evidence.sha256", lambda d: d["selections"][0]["warning_acknowledgments"][0]["evidence"][0].__setitem__("sha256", "0" * 64)),
    ]

    for label, mutate in mutations:
        mutated = copy.deepcopy(base_payload)
        mutate(mutated)
        req = parse_canonical_decision_request(_canonical_bytes_from_dict(mutated))
        assert decision_request_digest(req) != base_digest, f"tampering {label} did not change digest"


# ---------------------------------------------------------------------------
# 4. Missing, unknown, duplicate keys and wrong scalar types
# ---------------------------------------------------------------------------

def test_rejects_missing_and_unknown_keys_including_actor_and_credentials():
    base = _vector_dict("accept_single_fluid_with_warning")

    # Missing key at top level
    for key in list(base.keys()):
        d = copy.deepcopy(base)
        del d[key]
        with pytest.raises(DecisionRequestError, match="missing required keys"):
            parse_canonical_decision_request(_canonical_bytes_from_dict(d))

    # Unknown / forbidden actor, credential, proof, and authority keys
    for forbidden in (
        "actor",
        "reviewer",
        "principal_id",
        "credential_id",
        "token",
        "bearer_token",
        "signature",
        "proof",
        "authorized",
        "acceptance_enabled",
        "os_user",
        "extra",
    ):
        d = copy.deepcopy(base)
        d[forbidden] = "spoofed"
        with pytest.raises(DecisionRequestError, match="unknown keys"):
            parse_canonical_decision_request(_canonical_bytes_from_dict(d))

    # Unknown key nested in context, selection, scope, warning, evidence
    for mutator in (
        lambda d: d["context"].__setitem__("actor", "alice"),
        lambda d: d["selections"][0].__setitem__("authorized", True),
        lambda d: d["selections"][0]["scopes"][0].__setitem__("waived", True),
        lambda d: d["selections"][0]["warning_acknowledgments"][0].__setitem__("actor", "alice"),
        lambda d: d["selections"][0]["warning_acknowledgments"][0]["evidence"][0].__setitem__("path", "/tmp/x"),
    ):
        d = copy.deepcopy(base)
        mutator(d)
        with pytest.raises(DecisionRequestError, match="unknown keys"):
            parse_canonical_decision_request(_canonical_bytes_from_dict(d))


def test_rejects_duplicate_json_keys():
    raw = _canonical_bytes_from_dict(_vector_dict("accept_single_fluid_with_warning"))
    dup_top = raw.replace(b'"purpose":"accept"', b'"purpose":"accept","purpose":"accept"', 1)
    with pytest.raises(DecisionRequestError, match="duplicate JSON object key"):
        parse_canonical_decision_request(dup_top)

    dup_ctx = raw.replace(b'"issuer":"arsnt-core-prototype-issuer"',
                          b'"issuer":"arsnt-core-prototype-issuer","issuer":"evil"', 1)
    with pytest.raises(DecisionRequestError, match="duplicate JSON object key"):
        parse_canonical_decision_request(dup_ctx)


def test_rejects_wrong_scalar_types_and_invalid_values():
    base = _vector_dict("accept_single_fluid_with_warning")

    bad_cases = [
        # Wrong domain / schema_version / purpose / component_kind
        (lambda d: d.__setitem__("domain", "arsnt.production.decision.v1"), "prototype domain"),
        (lambda d: d.__setitem__("schema_version", 2), "schema_version"),
        (lambda d: d.__setitem__("schema_version", True), "schema_version"),
        (lambda d: d.__setitem__("purpose", "approve"), "invalid purpose"),
        (lambda d: d["selections"][0].__setitem__("component_kind", "deck"), "invalid component_kind"),
        # Bool where int expected, int where bool expected
        (lambda d: d["selections"][0].__setitem__("version_id", True), "integer between 1"),
        (lambda d: d["selections"][0].__setitem__("version_id", 0), "integer between 1"),
        (lambda d: d["selections"][0].__setitem__("version_id", -1), "integer between 1"),
        (lambda d: d["selections"][0].__setitem__("version_id", MAX_INT_VALUE + 1), "prototype bounds"),
        (lambda d: d["selections"][0].__setitem__("version_id", "latest"), "integer between 1"),
        (lambda d: d["selections"][0]["warning_acknowledgments"][0].__setitem__("acknowledged", 1), "acknowledged=True"),
        (lambda d: d["selections"][0]["warning_acknowledgments"][0].__setitem__("acknowledged", False), "acknowledged=True"),
        # Invalid SHA-256 (uppercase, short, non-hex)
        (lambda d: d["selections"][0].__setitem__("revision_sha256", "A" * 64), "lowercase hex SHA-256"),
        (lambda d: d["selections"][0].__setitem__("revision_sha256", "a" * 63), "lowercase hex SHA-256"),
        (lambda d: d["selections"][0].__setitem__("revision_sha256", "g" * 64), "lowercase hex SHA-256"),
        # Invalid opaque IDs (path traversal, space, non-ASCII, oversized)
        (lambda d: d["context"].__setitem__("workspace_id", "../escape"), "opaque ASCII identifier"),
        (lambda d: d["context"].__setitem__("workspace_id", "ws..bad"), "must not contain '\\.\\.'"),
        (lambda d: d["context"].__setitem__("workspace_id", "ws bad"), "opaque ASCII identifier"),
        (lambda d: d["context"].__setitem__("workspace_id", "ws-café"), "opaque ASCII identifier"),
        (lambda d: d["context"].__setitem__("workspace_id", "a" * (MAX_OPAQUE_ID_LEN + 1)), "opaque ASCII identifier"),
        # Invalid timestamps & TTL bounds
        (lambda d: d["context"].__setitem__("issued_at", "2026-02-30T10:00:00Z"), "valid calendar UTC"),
        (lambda d: d["context"].__setitem__("issued_at", "2026-12-29T10:00:00+00:00"), "UTC ISO-8601"),
        (lambda d: d["context"].__setitem__("expires_at", "2026-12-29T10:00:00Z"), "strictly later"),
        (lambda d: d["context"].__setitem__("expires_at", "2026-12-29T09:59:59Z"), "strictly later"),
        (lambda d: d["context"].__setitem__("expires_at", "2026-12-30T10:00:01Z"), f"{MAX_PROTOTYPE_TTL_SECONDS}s"),
    ]

    for mutate, expected in bad_cases:
        d = copy.deepcopy(base)
        mutate(d)
        with pytest.raises(DecisionRequestError, match=expected):
            parse_canonical_decision_request(_canonical_bytes_from_dict(d))

    # Float and non-finite JSON constants
    raw = _canonical_bytes_from_dict(base)
    with pytest.raises(DecisionRequestError, match="floating-point"):
        parse_canonical_decision_request(raw.replace(b'"authority_registry_epoch":7', b'"authority_registry_epoch":7.0', 1))
    with pytest.raises(DecisionRequestError, match="non-finite"):
        parse_canonical_decision_request(raw.replace(b'"authority_registry_epoch":7', b'"authority_registry_epoch":NaN', 1))
    with pytest.raises(DecisionRequestError, match="non-finite"):
        parse_canonical_decision_request(raw.replace(b'"authority_registry_epoch":7', b'"authority_registry_epoch":Infinity', 1))


# ---------------------------------------------------------------------------
# 5. Distinct purpose, cross-binding, duplicate and conflicting references
# ---------------------------------------------------------------------------

def test_reject_purpose_is_distinct_from_accept():
    # Reject requires nonblank comment
    rej = _vector_dict("reject_single_fluid")
    rej["comment"] = None
    with pytest.raises(DecisionRequestError, match="reject purpose requires a nonblank comment"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(rej))

    # Reject forbids warning acknowledgments
    acc = _vector_dict("accept_single_fluid_with_warning")
    acc["purpose"] = "reject"
    with pytest.raises(DecisionRequestError, match="reject purpose must not carry warning_acknowledgments"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(acc))


def test_cross_binds_warning_scope_run_and_snapshot():
    base = _vector_dict("accept_single_fluid_with_warning")

    # Warning references an unbound scope
    d1 = copy.deepcopy(base)
    d1["selections"][0]["warning_acknowledgments"][0]["scope"] = "fluid.unbound.scope"
    with pytest.raises(DecisionRequestError, match="not bound in selection scopes"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(d1))

    # Warning evaluation_run_sha256 mismatches bound scope
    d2 = copy.deepcopy(base)
    d2["selections"][0]["warning_acknowledgments"][0]["evaluation_run_sha256"] = "0" * 64
    with pytest.raises(DecisionRequestError, match="evaluation_run_sha256 does not match bound scope"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(d2))

    # Warning snapshot_sha256 mismatches bound scope
    d3 = copy.deepcopy(base)
    d3["selections"][0]["warning_acknowledgments"][0]["snapshot_sha256"] = "0" * 64
    with pytest.raises(DecisionRequestError, match="snapshot_sha256 does not match bound scope"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(d3))


def test_rejects_duplicate_and_conflicting_targets_scopes_findings_and_evidence():
    # Duplicate selection
    single = _vector_dict("accept_single_fluid_with_warning")
    dup_sel = copy.deepcopy(single)
    dup_sel["selections"].append(copy.deepcopy(single["selections"][0]))
    with pytest.raises(DecisionRequestError, match="duplicate selection"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(dup_sel))

    # Conflicting revisions for the same (component_kind, model_id)
    conflict_model = copy.deepcopy(single)
    s2 = copy.deepcopy(single["selections"][0])
    s2["version_id"] = 4
    s2["review_id"] = "auto-fluid-v4-f501-02"
    s2["receipt_file_id"] = 699
    s2["report_file_id"] = 599
    conflict_model["selections"].append(s2)
    with pytest.raises(DecisionRequestError, match="conflicting selections"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(conflict_model))

    # Duplicate review_id / receipt_file_id / report_file_id across different models
    consolidated = _vector_dict("accept_consolidated_multi_component")
    for field, msg in (
        ("review_id", "duplicate review_id"),
        ("receipt_file_id", "duplicate receipt_file_id"),
        ("report_file_id", "duplicate report_file_id"),
    ):
        d = copy.deepcopy(consolidated)
        d["selections"][1][field] = d["selections"][0][field]
        with pytest.raises(DecisionRequestError, match=msg):
            parse_canonical_decision_request(_canonical_bytes_from_dict(d))

    # Duplicate scope within selection
    dup_scope = copy.deepcopy(single)
    dup_scope["selections"][0]["scopes"] = [
        dup_scope["selections"][0]["scopes"][0],
        copy.deepcopy(dup_scope["selections"][0]["scopes"][0]),
    ]
    with pytest.raises(DecisionRequestError, match="duplicate selection scope"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(dup_scope))

    # Duplicate finding_sha256 across different rules/scopes in same selection
    dup_finding = copy.deepcopy(single)
    w1 = dup_finding["selections"][0]["warning_acknowledgments"][0]
    w2 = copy.deepcopy(w1)
    w2["rule_id"] = "fluid.curve.pvto.zzz_other"
    dup_finding["selections"][0]["warning_acknowledgments"] = [w1, w2]
    with pytest.raises(DecisionRequestError, match="duplicate or conflicting finding_sha256"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(dup_finding))

    # Duplicate / conflicting evidence_id within a single warning
    dup_ev = copy.deepcopy(single)
    ev1 = dup_ev["selections"][0]["warning_acknowledgments"][0]["evidence"][0]
    ev2 = copy.deepcopy(ev1)
    ev2["sha256"] = "0" * 64
    dup_ev["selections"][0]["warning_acknowledgments"][0]["evidence"] = [ev2, ev1]
    with pytest.raises(DecisionRequestError, match="duplicate or conflicting evidence_id"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(dup_ev))

    # Conflicting evidence_id across two warnings in the same selection
    conflict_ev = copy.deepcopy(single)
    w1 = conflict_ev["selections"][0]["warning_acknowledgments"][0]
    w2 = copy.deepcopy(w1)
    w2["rule_id"] = "fluid.curve.pvto.zzz_other"
    w2["finding_sha256"] = "0" * 64
    w2["evidence"][0]["sha256"] = "9" * 64
    conflict_ev["selections"][0]["warning_acknowledgments"] = [w1, w2]
    with pytest.raises(DecisionRequestError, match="conflicting evidence reference"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(conflict_ev))

    # Empty selections / scopes / evidence
    empty_sel = copy.deepcopy(single)
    empty_sel["selections"] = []
    with pytest.raises(DecisionRequestError, match="selections length"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(empty_sel))

    empty_scope = copy.deepcopy(single)
    empty_scope["selections"][0]["scopes"] = []
    with pytest.raises(DecisionRequestError, match="selection scopes length"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(empty_scope))

    empty_ev = copy.deepcopy(single)
    empty_ev["selections"][0]["warning_acknowledgments"][0]["evidence"] = []
    with pytest.raises(DecisionRequestError, match="warning evidence length"):
        parse_canonical_decision_request(_canonical_bytes_from_dict(empty_ev))


# ---------------------------------------------------------------------------
# 6. Malformed, oversized, deeply nested inputs & strict boundary isolation
# ---------------------------------------------------------------------------

def test_malformed_oversized_and_deeply_nested_fail_closed():
    for bad in ("{}", None, bytearray(b"{}"), {}, 123):
        with pytest.raises(DecisionRequestError, match="must be bytes"):
            parse_canonical_decision_request(bad)  # type: ignore[arg-type]

    with pytest.raises(DecisionRequestError, match="length must be in"):
        parse_canonical_decision_request(b"")

    with pytest.raises(DecisionRequestError, match="length must be in"):
        parse_canonical_decision_request(b"{" + b" " * MAX_REQUEST_BYTES + b"}")

    with pytest.raises(DecisionRequestError, match="invalid JSON"):
        parse_canonical_decision_request(b'{"domain":')

    deep = (b"[" * (MAX_JSON_DEPTH + 2)) + (b"]" * (MAX_JSON_DEPTH + 2))
    with pytest.raises(DecisionRequestError, match="nesting depth"):
        parse_canonical_decision_request(deep)


def test_prototype_module_is_stdlib_only_and_not_imported_by_production_code():
    proto_path = REPO_ROOT / "arsnt" / "core" / "decision_request_prototype.py"
    tree = ast.parse(proto_path.read_text(encoding="utf-8"), filename=str(proto_path))

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                assert top in sys.stdlib_module_names, f"non-stdlib import {alias.name!r}"
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "relative imports forbidden in standalone prototype"
            assert node.module is not None
            top = node.module.split(".")[0]
            assert top in sys.stdlib_module_names, f"non-stdlib import from {node.module!r}"

    # Verify zero production modules under arsnt/ import or reference decision_request_prototype
    for py_file in sorted((REPO_ROOT / "arsnt").rglob("*.py")):
        if py_file == proto_path:
            continue
        source = py_file.read_text(encoding="utf-8")
        assert "decision_request_prototype" not in source, (
            f"production module {py_file.relative_to(REPO_ROOT)} must not import prototype"
        )


def test_existing_fluid_acceptance_preflight_remains_locked():
    # Confirm existing production acceptance_enabled=False and not_evaluated defaults are untouched
    assert FluidAcceptancePreflight.__dataclass_fields__["acceptance_enabled"].default is False
    assert FluidAcceptancePreflight.__dataclass_fields__["engineering_acceptance"].default == "not_evaluated"
