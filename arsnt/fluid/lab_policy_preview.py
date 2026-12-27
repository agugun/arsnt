"""Scoped lab fit *diagnostic* policy preview (#568), not an acceptance gate.

Reuse the read-only workspace transport's exact registry-byte verification.
Pairing coverage/statistics are descriptive, not fit approval. No approved
fit criteria exist in this scope. The registry selection is not freshness,
raw workbook provenance or a verified full engineering dependency binding.
"""
from __future__ import annotations

from dataclasses import asdict

from ..core import qc_policy as qc
from ..core.qc_snapshot import PolicySnapshot
from ..validators import fluid_lab_match as lab
from ..validators.fluid_policy_preview import FluidPolicyPreview, _bytes, _sha
from ..validators.fluid_qc_dataset import FINGERPRINT_HEADER, SCHEMA_NAME, SCHEMA_VERSION
from .qc_data import read_workspace_fluid_qc_data

SCOPE = "fluid.captured_lab_fit_diagnostic.preview"
SCHEMA = "arsnt.fluid_lab_policy_preview.v1"
_REASON = {
    "complete": "fit_criterion_not_approved",
    "partial": "partial_pairing_fit_criterion_not_approved",
    "no_matches": "no_unique_lab_model_matches",
    "no_lab_rows": "lab_series_unavailable",
    "model_unavailable": "model_experiment_series_unavailable",
}


def _catalog():
    return qc.RuleCatalog(SCOPE, 1, SCOPE, tuple(
        qc.RuleSpec(
            r.rule_id, r.version, "diagnostic", "advisory",
            f"Descriptive lab {r.lab_series}.{r.lab_column} vs EOS "
            f"{r.model_series}.{r.model_column}; {r.unit}; {r.basis}",
            "fluid_lab_match.evaluate_lab_matches; fluid.qc_data.read_workspace_fluid_qc_data",
            "Captured experiment only; engineering fit criterion and applicability not approved",
        ) for r in lab.RULES
    ))


def _project(data, version_id, run_id):
    if (data["schema"] != {"name": SCHEMA_NAME, "version": SCHEMA_VERSION}
            or data["revision"]["id"] != version_id):
        raise qc.PolicyError("unexpected stored fluid QC source revision/schema")
    match = data["laboratory_matching"]
    selection = match["artifact_selection"]
    state = selection["state"]
    if state == "verified":
        if (selection["reason"] != "registered_bytes_match"
                or match["artifact_trust"] != "registry_bytes_verified"
                or match["source_state"] != "captured_payload"
                or match["payload_sha256"] != selection["registered_sha256"]
                or match["payload_sha256"] is None or match["payload_schema"] != 1):
            raise qc.PolicyError("inconsistent lab artifact verification evidence")
        qc._sha(match["payload_sha256"], "registered lab payload digest")
    elif (state not in ("unavailable", "refused") or match["artifact_trust"] != "unavailable"
          or match["source_state"] != "payload_unavailable" or match["payload_sha256"] is not None):
        raise qc.PolicyError("unverified lab payload cannot be projected as verified evidence")
    if (match["version_id"] != version_id or match["unit_system"] != "METRIC"
            or match["pressure_unit"] != "bar absolute" or match["pressure_round_decimals"] != 3):
        raise qc.PolicyError("unexpected captured experiment basis/revision")

    series = match["series"]
    by_id = {s["rule"]["rule_id"]: (i, s) for i, s in enumerate(series)}
    if len(by_id) != len(series) or set(by_id) != {r.rule_id for r in lab.RULES}:
        raise qc.PolicyError("missing or duplicate lab series evidence")
    for r in lab.RULES:
        _, s = by_id[r.rule_id]
        if s["rule"] != asdict(r):
            raise qc.PolicyError(f"stale laboratory source definition: {r.rule_id}")
        if (state == "verified" and s["state"] not in _REASON
                or state != "verified" and s["state"] != "payload_unavailable"):
            raise qc.PolicyError("inconsistent laboratory series availability")

    catalog = _catalog()
    profile = qc.RuleProfile(SCOPE, 1, catalog.sha256, "ARSNT draft mapping",
                             "Descriptive advisory diagnostics only; no lab fit acceptance criterion")
    # The exact selected artifact registration/digest/state is a dependency
    # of this projection. A changed lab payload alone changes identity.
    manifest = {
        "scope": SCOPE, "artifact_selection": selection,
        "payload_sha256": match["payload_sha256"], "artifact_trust": match["artifact_trust"],
        "external_dependencies_evaluated": [],
        "excluded": ["raw_workbook_and_sample_compatibility", "fit_tolerances",
                     "separator_summary", "deck_table_equivalence", "artifact_freshness", "case_dependencies"],
    }
    evidence = _bytes({
        "schema": SCHEMA, "revision": {k: data["revision"][k] for k in FINGERPRINT_HEADER},
        "stored_source_fingerprint": data["stored_source_fingerprint"],
        "dependencies": manifest, "tables": data["tables"],
        "laboratory_matching": match,
    })
    digest = _sha(evidence)
    identity = qc.RunIdentity(run_id, SCOPE, f"fluid:{version_id}", data["stored_source_fingerprint"]["sha256"],
                              _sha(_bytes(manifest)), profile.sha256)
    source = f"fluid-lab-preview:{version_id}"
    observations = []
    for rule in catalog.rules:
        i, s = by_id[rule.rule_id]
        reason = _REASON[s["state"]] if state == "verified" else f"lab_artifact_{state}"
        refs = (qc.EvidenceRef(source, digest, f"/laboratory_matching/series/{i}"),)
        # A complete projection is not a completed fit test. Even zero
        # error cannot imply acceptance in the absence of a criterion.
        observations.append(qc.RuleObservation(identity.sha256, rule.rule_id, rule.version,
                                               "unknown", "complete", "not_evaluated", reason, refs))
    run = qc.QCRun(identity, "complete", tuple(observations))
    qc.evaluate(catalog, profile, identity, run)
    return FluidPolicyPreview(PolicySnapshot(catalog, profile, run), evidence, digest)


def read_lab_preview(cfg, version_id: int, run_id: str) -> FluidPolicyPreview:
    """Capture once via verified workspace transport; no writes or fit verdict."""
    return _project(read_workspace_fluid_qc_data(cfg, version_id), version_id, run_id)
