"""Core-side M5.15 source provenance and SPE1/SPE9 sample-fixture contract gates (#595 / #445).

Runs with pure Python stdlib (no optional numpy/pandas/opm required).
"""
from __future__ import annotations

import json
from pathlib import Path

from arsnt import contract

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_m5_core_sample_fixtures_spe1_spe9_and_retired_asset_hygiene():
    samples = REPO_ROOT / "arsnt" / "samples"
    verify = REPO_ROOT / "arsnt" / "verify"

    cases_text = (samples / "cases.json").read_text(encoding="utf-8")
    sources_text = (samples / "case_sources.json").read_text(encoding="utf-8")
    ref_text = (samples / "reference.json").read_text(encoding="utf-8")
    verify_text = (verify / "references.json").read_text(encoding="utf-8")

    # Strict JSON (no NaN/Infinity) and no retired Troll West asset leaks
    for label, text in (
        ("samples/cases.json", cases_text),
        ("samples/case_sources.json", sources_text),
        ("samples/reference.json", ref_text),
        ("verify/references.json", verify_text),
    ):
        data = json.loads(text)
        json.dumps(data, allow_nan=False)
        lowered = text.lower()
        assert "troll_west" not in lowered and "troll west" not in lowered, f"Retired Troll West reference in {label}"

    cases = json.loads(cases_text)
    sources = json.loads(sources_text)
    for case_key in ("spe1", "spe9", "norne"):
        assert case_key in cases, f"Missing {case_key} in samples/cases.json"
        assert case_key in sources, f"Missing {case_key} in samples/case_sources.json"
        assert isinstance(sources[case_key], list) and len(sources[case_key]) > 0

    verify_refs = json.loads(verify_text)
    assert "NORNE-ECL" in verify_refs


def test_m5_core_contract_declares_source_provenance_and_digest_fields():
    cmds = contract.describe()["commands"]

    # Stored source fingerprint provenance on component QC datasets
    for cmd_name in ("fluid qc-data", "res qc-data", "well qc-data"):
        assert "stored_source_fingerprint" in cmds[cmd_name]["json"], f"{cmd_name} missing stored_source_fingerprint"

    # Rock table origin provenance
    assert "rock_table_origin" in cmds["res qc-data"]["json"]

    # Digest-bound fluid review provenance
    assert "inventory_sha256" in cmds["fluid review-data"]["json"]
    assert {"revision_sha256", "inventory_sha256"} <= set(cmds["fluid review-evidence"]["json"])
