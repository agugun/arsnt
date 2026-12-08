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


def test_from_deck_complete_finishes_the_data_task(cfg, tmp_path, capsys):
    """#265: `data from-deck --complete`, as `data load --complete` (#156), completes the data task once every
    modeler is ready; --check never does."""
    from arsnt.cli import main
    from tests.hello_template import clone
    deck = clone(cfg)["path"]
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, "D3", "from-deck --complete")
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    sid = studies._study(con, "D3")["id"]
    with pytest.raises(SystemExit):
        main(["--config", str(toml), "data", "from-deck", "D3", deck, "--check", "--complete"])
    assert studies._task(con, sid, "data")["status"] == "ready"
    with pytest.raises(SystemExit) as e:
        main(["--config", str(toml), "data", "from-deck", "D3", deck, "--complete"])
    assert e.value.code == 0 and "data task done" in capsys.readouterr().out
    assert studies._task(con, sid, "data")["status"] == "done"


def test_hm_json_options_take_inline_json_or_a_file(tmp_path):
    """#265: --objective and --params, whose help says JSON, take the JSON itself or a file holding it."""
    from arsnt.cli import _json_arg
    f = tmp_path / "obj.json"
    f.write_text('{"sigma": {"bhp": {"abs": 10}}}')
    assert _json_arg('{"sigma": {"bhp": {"abs": 10}}}') == _json_arg(str(f)) == {"sigma": {"bhp": {"abs": 10}}}
    assert _json_arg(' [{"name": "kx"}]') == [{"name": "kx"}]
