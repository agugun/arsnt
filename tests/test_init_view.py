"""Initialisation view of a deck: the dynamic model at time zero (initial state, fluids in place) for ResInsight."""
import shutil

import pytest

from arsnt.core import db
from arsnt.deck.init_view import build_init_view, init_case, init_deck_text

pytestmark = pytest.mark.skipif(not shutil.which("flow"), reason="needs the OPM Flow binary")


def spe1(cfg):
    """SPE1's four models approved and its deck built and initialised, its initial state waiting: a copy of the
    run's SPE1 template (tests/spe1_template.py)."""
    from tests.spe1_template import clone
    return clone(cfg)


def test_init_deck_replaces_summary_and_schedule():
    text = "RUNSPEC\nDIMENS\n 1 1 1 /\nSUMMARY\nFOPR\nSCHEDULE\nWELSPECS\n 'P' 'G' 1 1 1* OIL /\n/\nTSTEP\n 100 /\nEND\n"
    out = init_deck_text(text)
    assert "WELSPECS" not in out and "FOPR" not in out and "TSTEP\n 0.0001 /" in out
    assert out.index("DIMENS") < out.index("\nSUMMARY\n") < out.index("FOIP") < out.index("\nSCHEDULE\n")
    assert "Not for simulation" in out


def test_the_spe1_deck_initialises(cfg):
    d = spe1(cfg)
    iv = d["init_view"]                                  # made by the deck build
    assert iv["in_place"]["FOIP"] > 0 and iv["units"]["FOIP"] == "STB"          # SPE1 is a FIELD deck
    assert iv["hydrocarbon_pv_fraction"] == pytest.approx(0.88, abs=1e-3)  # Swc 0.12, OWC (8450 ft) below the grid
    assert [c["status"] for c in iv["checks"]] == ["pass", "pass"]           # water below the OWC, no gas below the GOC
    con = db.connect(cfg.database)
    assert init_case(cfg, con, d["deck_id"]) is not None
    assert "results open --deck" in d["spoken_summary"]
    # the run table is untouched: the view is not a run
    assert con.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0
    v = build_init_view(cfg, con, d["deck_id"])          # made again on demand, same numbers
    assert v["in_place"]["FOIP"] == pytest.approx(iv["in_place"]["FOIP"], rel=1e-9)


def test_results_open_and_mcp(cfg):
    from arsnt.servers.data_server import TOOLS, DataService, wrap
    from arsnt.viewer import find_case
    d = spe1(cfg)
    egrid, where = find_case(cfg, deck=d["deck_id"])
    assert egrid is not None and egrid.suffix == ".EGRID" and "time zero" in where
    assert {"init_view"} <= set(TOOLS["deck"]) & set(TOOLS["run"]) & set(TOOLS["view"]) & set(TOOLS["reviewer"])
    r = wrap(DataService("run", cfg), "init_view")(deck_id=d["deck_id"])
    assert r["ok"] and r["in_place"]["FOIP"] > 0, r


def _files(root):
    return {p: p.stat().st_mtime_ns for p in root.rglob("*")}


def test_dry_run_builds_no_init_view(cfg, tmp_path, monkeypatch, capsys):
    """results open --dry-run looks, never builds: a deck without its view says so, and nothing is written (#332)."""
    import json
    from dataclasses import replace

    from arsnt.cli import main
    from arsnt.deck.init_view import folder_of
    from arsnt.viewer import open_in_resinsight
    viewer = tmp_path / "resinsight"
    viewer.write_text("#!/bin/sh\n")
    viewer.chmod(0o755)
    monkeypatch.setenv("DISPLAY", ":0")
    d = spe1(cfg)
    c = replace(cfg, resinsight_bin=str(viewer))
    con = db.connect(c.database)
    folder = folder_of(c, con, d["deck_id"])
    shutil.rmtree(folder)
    before = _files(c.file_store)
    r = open_in_resinsight(c, deck=d["deck_id"], dry_run=True)
    assert (r["ok"], r["built"]) == (False, False) and "isn't made yet" in r["spoken_summary"], r
    assert "without --dry-run" in r["spoken_summary"]
    toml = tmp_path / "arsnt.toml"
    toml.write_text(f'[paths]\ndatabase = "{c.database}"\nfile_store = "{c.file_store}"\n'
                    f'[viewer]\nresinsight_bin = "{viewer}"\n')
    capsys.readouterr()
    with pytest.raises(SystemExit) as exit_:
        main(["--config", str(toml), "results", "open", "--deck", str(d["deck_id"]), "--init", "--dry-run", "--json"])
    assert exit_.value.code == 2 and json.loads(capsys.readouterr().out)["built"] is False
    assert _files(c.file_store) == before and not folder.exists()           # nothing built, nothing written
    build_init_view(c, con, d["deck_id"])
    r = open_in_resinsight(c, deck=d["deck_id"], dry_run=True)
    assert r["ok"] and r["built"] is True and r["case"] == str(init_case(c, con, d["deck_id"])) and "pid" not in r
    assert open_in_resinsight(c, deck=999, dry_run=True)["spoken_summary"].startswith("Nothing to open: deck 999")
