"""Declared summary-first fluid review with exact on-demand evidence."""
from contextlib import closing
import hashlib
import json

import pytest

from arsnt import contract
from arsnt.core import db
from arsnt.fluid import review_inventory
from arsnt.validators.fluid_policy_preview import _bytes
from arsnt.validators.fluid_review_inventory import SCOPES
from tests.test_fluid_qc_contract import _run, _toml, _notebook
from tests.test_fluid_qc_dataset import populate, version
from tests.test_fluid_lab_policy_preview import raw_for


@pytest.fixture
def captured(cfg):
    with closing(db.connect(cfg.database)) as con:
        vid = version(con)
        populate(con, vid)
        _, _, path, _ = _notebook(con, cfg, vid, raw_for(vid))
    return vid, path


def command(cfg, tmp_path, capsys, cmd, vid, review_id="test-review", *extra):
    return _run(capsys, "--config", str(_toml(cfg, tmp_path)), "fluid", cmd, str(vid),
                "--review-id", review_id, *extra, "--json")


def summary(cfg, tmp_path, capsys, vid):
    code, out, err = command(cfg, tmp_path, capsys, "review-data", vid)
    assert code == 0 and not err
    return json.loads(out)


def evidence(cfg, tmp_path, capsys, vid, digest, scope, review_id="test-review"):
    return command(cfg, tmp_path, capsys, "review-evidence", vid, review_id,
                   "--scope", scope, "--inventory-sha256", digest)


def test_live_contract_summary_and_each_scope(cfg, tmp_path, capsys, captured, monkeypatch):
    vid, _ = captured
    before_db = cfg.database.read_bytes()
    before_files = {str(p): p.read_bytes() for p in cfg.file_store.rglob("*") if p.is_file()}
    direct = review_inventory.read_workspace_fluid_review(cfg, vid, "test-review")
    monkeypatch.setattr(db, "connect", lambda *a, **k: pytest.fail("writeable connection"))
    s = summary(cfg, tmp_path, capsys, vid)
    assert s == summary(cfg, tmp_path, capsys, vid)
    assert set(s) == set(contract.COMMANDS["fluid review-data"]["json"])
    assert s["schema"] == contract.COMMANDS["fluid review-data"]["dataset_schema"]
    assert s["inventory_sha256"] == direct.inventory.sha256 == hashlib.sha256(_bytes(s["inventory"])).hexdigest()
    assert s["inventory"]["engineering_acceptance"] == "not_evaluated"
    assert "canonical_json" not in json.dumps(s) and "evidence_documents" not in s
    assert [x["scope"] for x in s["inventory"]["scopes"]] == [x.scope for x in SCOPES]
    for spec, scoped, preview in zip(SCOPES, s["inventory"]["scopes"], direct.previews):
        code, out, err = evidence(cfg, tmp_path, capsys, vid, s["inventory_sha256"], spec.scope)
        assert code == 0 and not err
        d = json.loads(out)
        assert set(d) == set(contract.COMMANDS["fluid review-evidence"]["json"])
        assert d["schema"] == contract.COMMANDS["fluid review-evidence"]["dataset_schema"]
        assert d["inventory_sha256"] == s["inventory_sha256"]
        assert d["version_id"] == vid and d["review_id"] == "test-review"
        assert d["revision_sha256"] == s["inventory"]["revision_sha256"]
        assert d["engineering_acceptance"] == "not_evaluated"
        e = d["evidence"]
        assert e["canonical_json"].encode("ascii") == preview.evidence_bytes
        assert e["sha256"] == hashlib.sha256(e["canonical_json"].encode("ascii")).hexdigest()
        assert e["sha256"] == scoped["evidence_sha256"]
        for f in scoped["findings"]:
            for ref in f["evidence"]:
                assert (ref["source"], ref["sha256"]) == (e["source"], e["sha256"])
    assert cfg.database.read_bytes() == before_db
    assert {str(p): p.read_bytes() for p in cfg.file_store.rglob("*") if p.is_file()} == before_files


@pytest.mark.parametrize("change", ["stored", "lab_bytes", "lab_selection", "review_id"])
def test_refuse_changed_inventory(cfg, tmp_path, capsys, captured, change):
    vid, path = captured
    original = summary(cfg, tmp_path, capsys, vid)
    review_id = "test-review"
    if change == "stored":
        with closing(db.connect(cfg.database)) as con:
            con.execute("UPDATE pvtw SET bw=2 WHERE version_id=?", (vid,))
    elif change == "lab_bytes":
        path.write_bytes(path.read_bytes().replace(b"synthetic", b"different"))
    elif change == "lab_selection":
        with closing(db.connect(cfg.database)) as con:
            _notebook(con, cfg, vid, raw_for(vid), folder=cfg.file_store / "qc" / "new-selection")
    else:
        review_id = "different-review"
    code, out, err = evidence(cfg, tmp_path, capsys, vid, original["inventory_sha256"],
                              SCOPES[0].scope, review_id)
    assert code == 1 and not out and "inventory changed" in err
    updated = command(cfg, tmp_path, capsys, "review-data", vid, review_id)
    assert updated[0] == 0
    assert json.loads(updated[1])["inventory_sha256"] != original["inventory_sha256"]


def test_unavailable_lab_and_bad_arguments(cfg, tmp_path, capsys, captured):
    vid, path = captured
    path.unlink()
    s = summary(cfg, tmp_path, capsys, vid)
    lab = s["inventory"]["scopes"][-1]
    assert lab["capture_state"] == "recorded"
    assert all(f["assessment"]["outcome"] == "not_evaluated" for f in lab["findings"])
    code, out, err = evidence(cfg, tmp_path, capsys, vid, s["inventory_sha256"], SCOPES[-1].scope)
    assert code == 0 and not err
    assert json.loads(json.loads(out)["evidence"]["canonical_json"])["laboratory_matching"]["artifact_selection"]["state"] == "unavailable"
    for digest, scope in (("bad", SCOPES[0].scope), (s["inventory_sha256"], "bad-scope")):
        code, out, err = evidence(cfg, tmp_path, capsys, vid, digest, scope)
        assert code == 1 and not out and err
    for version_id, review_id in ((0, "valid"), (99999, "valid"), (vid, " ")):
        code, out, err = command(cfg, tmp_path, capsys, "review-data", version_id, review_id)
        assert code == 1 and not out and err


def test_missing_workspace_refused(tmp_path, capsys):
    conf = tmp_path / "missing.toml"
    database = tmp_path / "missing.db"
    conf.write_text(f'[paths]\ndatabase = "{database}"\nfile_store = "{tmp_path / "files"}"\n')
    code, out, err = _run(capsys, "--config", str(conf), "fluid", "review-data", "1",
                          "--review-id", "review", "--json")
    assert code == 1 and not out and err and not database.exists()
