"""A study's own OPM Flow options (#267): kept in its spec and study.json, given to every Flow run of its decks
(the initialisation view, the runs, history matching, the source deck's run). SPE10 Model 2 needs one: its published
saturation end-points fail Flow's consistency check by a rounding."""
import json
from pathlib import Path

import pytest

from arsnt.cli import main
from arsnt.core import db, studies
from arsnt.core.errors import ToolError
from arsnt.sim import runner

SATFUNC = "--check-satfunc-consistency=false"


def spec_and_disk(con, name):
    st = studies._study(con, name)
    return st["spec"], json.loads((Path(st["folder"]) / "study.json").read_text())


def test_set_replace_clear_and_refuse(cfg):
    con = db.connect(cfg.database)
    sid = studies.init_study(con, cfg.studies_dir, "S1", "flow options")["study"]["id"]
    studies.set_flow_options(con, sid, [SATFUNC, "--tolerance-mb=1e-6"], "tester", "test")
    spec, disk = spec_and_disk(con, "S1")
    assert spec["flow_options"] == disk["flow_options"] == [SATFUNC, "--tolerance-mb=1e-6"]
    studies.set_flow_options(con, sid, studies.flow_options(spec) + ["--tolerance-mb=1e-7"])   # same name: replaced
    assert studies.flow_options(spec_and_disk(con, "S1")[0]) == [SATFUNC, "--tolerance-mb=1e-7"]
    for bad in ("check-satfunc-consistency=false", "--output-dir=/tmp/x", "--threads-per-process=4", "--a=b c", "-x"):
        with pytest.raises(ToolError):
            studies.set_flow_options(con, sid, [bad])
    studies.set_flow_options(con, sid, [])
    spec, disk = spec_and_disk(con, "S1")
    assert "flow_options" not in spec and "flow_options" not in disk
    assert [e["event"] for e in studies.events(con, "S1", 10)].count("flow options") == 3      # each change said


def test_the_command(cfg, tmp_path, capsys):
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
    main(["--config", str(toml), "study", "init", "S2", "--requirement", "flow options"])
    main(["--config", str(toml), "study", "flow-options", "S2", SATFUNC])
    assert SATFUNC in capsys.readouterr().out
    main(["--config", str(toml), "study", "flow-options", "S2"])
    assert capsys.readouterr().out.strip() == f"S2: {SATFUNC}"
    with pytest.raises(SystemExit, match="set by ARSNT"):
        main(["--config", str(toml), "study", "flow-options", "S2", "--output-dir=/tmp/x"])
    main(["--config", str(toml), "study", "flow-options", "S2", "--clear"])
    capsys.readouterr()
    main(["--config", str(toml), "study", "flow-options", "S2"])
    assert "no Flow options" in capsys.readouterr().out


def test_the_runner_passes_them(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.shutil, "which", lambda _b: "/usr/bin/flow")
    cmd, engine = runner.command(tmp_path / "D.DATA", tmp_path, "flow", [SATFUNC])
    assert engine == "flow" and cmd[-1] == SATFUNC and f"--output-dir={tmp_path}" in cmd


def test_a_run_of_the_study_s_deck_gets_them_and_flow_takes_them(cfg, hello_deck, monkeypatch):
    """The study whose deck it is (by name) gives its options to the run; OPM Flow runs with them."""
    from arsnt.servers.sim_server import SimService
    from arsnt.servers.sim_server import wrap as swrap
    con = db.connect(cfg.database)
    name = con.execute("SELECT name FROM decks WHERE id = ?", (hello_deck,)).fetchone()[0]
    assert studies.deck_flow_options(con, hello_deck) == []
    st = studies.init_study(con, cfg.studies_dir, "S3", "flow options")["study"]
    sid = st["id"]
    con.execute("UPDATE studies SET spec_json = ? WHERE id = ?", (json.dumps({**st["spec"], "deck": name}), sid))
    studies.set_flow_options(con, sid, [SATFUNC])
    assert studies.deck_flow_options(con, hello_deck) == [SATFUNC]
    seen, popen = [], runner.subprocess.Popen

    def spy(cmd, *a, **k):
        seen.append(list(cmd))
        return popen(cmd, *a, **k)
    monkeypatch.setattr(runner.subprocess, "Popen", spy)
    sim = SimService(cfg)
    a = swrap(sim, "run_simulation")(deck_id=hello_deck)     # accepted before the options: looked at again (#341)
    assert not a["ok"] and "Flow options changed (none -> " in a["message"] and "arsnt deck init" in a["message"]
    from arsnt.deck import init_review as ir
    from arsnt.deck.init_view import build_init_view
    assert build_init_view(cfg, con, hello_deck)["made_from"]["flow_options"] == [SATFUNC]
    ir.accept(cfg, con, hello_deck, "tester")
    seen.clear()
    a = swrap(sim, "run_simulation")(deck_id=hello_deck)
    assert a["ok"], a
    done = swrap(sim, "wait")(run_id=a["run_id"], timeout_s=300)
    assert done["ok"], done
    assert seen and SATFUNC in seen[0]
