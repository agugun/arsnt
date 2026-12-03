"""`--json` prints the JSON alone, so it parses (#91): data from-deck (check and load), data from-study, data check
and deck compare. Before, they printed their text summary first."""
import json

import pytest

from arsnt.core import db, studies


def run(cfg, tmp_path, capsys, *argv):
    from arsnt.cli import main
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    capsys.readouterr()
    with pytest.raises(SystemExit):
        main(["--config", str(toml), *argv])
    out = capsys.readouterr().out
    return json.loads(out)                  # the whole of stdout: nothing before or after the JSON


def test_the_data_commands_print_only_json(cfg, tmp_path, capsys):
    pytest.importorskip("opm.io")
    from tests.hello_template import clone
    deck = clone(cfg)["path"]
    con = db.connect(cfg.database)
    for name in ("D1", "D2"):
        studies.init_study(con, cfg.studies_dir, name, "--json output")
    r = run(cfg, tmp_path, capsys, "data", "from-deck", "D1", deck, "--check", "--json")
    assert r["loaded"] is False and r["deck"]["grid"]["nx"] == 10
    r = run(cfg, tmp_path, capsys, "data", "from-deck", "D1", deck, "--json")
    assert r["datasets"]["deck"]["rows"] > 0
    r = run(cfg, tmp_path, capsys, "data", "from-study", "D2", "D1", "--json")
    assert "spoken_summary" in r
    r = run(cfg, tmp_path, capsys, "data", "check", "D2", "--json")
    assert "datasets" in r and "all_ready" in r
    r = run(cfg, tmp_path, capsys, "deck", "compare", deck, deck, "--json")
    assert r["passed"] is True
