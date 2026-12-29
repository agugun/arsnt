"""`arsnt study build fluid` takes the user's decisions and the EOS options, as `arsnt fluid build` does (#70): a
study's fluid model can be finished from the database after the user accepts a tolerance miss or the default
separator."""
import json

import pytest
from openpyxl import load_workbook

from arsnt.core import db, studies
from arsnt.data.load import load
from tests.test_pvt_scn import lab_workbook


def study_build(cfg, tmp_path, capsys, *flags):
    from arsnt.cli import main
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    with pytest.raises(SystemExit) as e:
        main(["--config", str(toml), "study", "build", *flags])
    return e.value.code, json.loads(capsys.readouterr().out)


@pytest.fixture
def study(cfg):
    """A study whose lab report has no separator stages and DL data the EOS can't match (synthetic numbers)."""
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "P1", "a fluid that misses tolerance")
    path = lab_workbook(cfg.studies_dir / "P1" / "inbox" / "PVT P1.xlsx")
    wb = load_workbook(path)
    wb["Separator"].delete_rows(2, wb["Separator"].max_row)
    wb.save(path)
    load(con, "P1")
    return con


def test_the_user_s_decisions_reach_the_study_build(cfg, tmp_path, capsys, study):
    code, r = study_build(cfg, tmp_path, capsys, "fluid", "P1")
    assert code == 2 and "separator stages are missing" in r["message"]   # not ready: no separator
    # the user's decisions, not the EOS regression (#84), are what this tests: the EOS stays as tuned to Psat
    code, r = study_build(cfg, tmp_path, capsys, "fluid", "P1", "--allow-default-stages", "--no-eos-regression")
    assert code == 2 and r["status"] == "needs_decision"                         # Bo/Rs miss tolerance
    code, r = study_build(cfg, tmp_path, capsys, "fluid", "P1", "--allow-default-stages", "--accept-tolerance-miss",
                          "--eos", "SRK", "--pseudo-components", "4", "--no-eos-regression")
    assert code == 0 and r["ok"], r
    said = "\n".join(r["assumptions"])
    assert "tolerance miss accepted by the user" in said and "default 2-stage separator" in said
    from arsnt.servers.data_server import DataService
    spec = DataService("fluid", cfg).get_model(kind="fluid", version_id=r["version_id"], include_tables=False)
    assert '"SRK"' in json.dumps(spec, default=str)


def test_fluid_options_on_another_build_are_refused(cfg, tmp_path, capsys, study):
    code, r = study_build(cfg, tmp_path, capsys, "geo", "P1", "--accept-tolerance-miss")
    assert code == 2 and "only apply to a fluid build" in r["message"]


@pytest.mark.parametrize("ok,status", [(True, "qc_ready"), (False, "needs_decision")])
def test_study_build_returns_complete_large_json(cfg, tmp_path, capsys, monkeypatch, ok, status):
    from arsnt import cli

    payload = {"ok": ok, "status": status, "tuning_evidence": {
        "inputs": {"dl": [{"pressure": i, "bo": 1.25, "rs": 100.0} for i in range(200)]},
        "sha256": "a" * 64,
    }, "spoken_summary": "complete result"}
    assert len(json.dumps(payload, indent=2)) > 8000
    monkeypatch.setattr(cli, "_study_build", lambda *args, **kwargs: payload)
    code, result = study_build(cfg, tmp_path, capsys, "fluid", "P1")
    assert code == (0 if ok else 2)
    assert result == payload
