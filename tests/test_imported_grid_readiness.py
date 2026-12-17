"""A Study that brings its own grid (#391): tops, logs and a geo spec aren't needed for geo, so its data task can
complete and `study build geo --import` follows; what other modelers take from the geo spec stays required."""
import json
from pathlib import Path

import pytest

from arsnt.core import db, studies
from arsnt.data.load import load

pytest.importorskip("lasio")
from tests import grid_samples as gs  # noqa: E402
from tests.study_data import write_raw  # noqa: E402
from tests.test_geo_modeler import SPEC  # noqa: E402

GRID_NOTE = "not needed for geo: its model can be imported from"


def _study(cfg, name: str, grid: str | None) -> tuple:
    """A Study with every modeler's raw data but geo's own: no tops, no logs, a geo spec with the contacts only; and
    the grid it brings (grid: grdecl, a Petrel-style corner-point export; egrid, SPE1's from a Remaster)."""
    con = db.connect(cfg.database)
    studies.init_study(con, cfg.studies_dir, name, "our own grid", actor="engineer")
    inbox = Path(studies.status(con, name)["study"]["folder"]) / "inbox"
    write_raw(inbox, with_logs=False, with_spec=False)
    (inbox / "picks.csv").unlink()
    (inbox / "contacts.json").write_text(json.dumps({"contacts": SPEC["contacts"]}))
    if grid == "grdecl":
        gs.write_grdecl(inbox / "petrel")
    elif grid == "egrid":
        pytest.importorskip("opm.simulators")
        import shutil

        from arsnt import remaster
        from tests.spe1_template import DECK
        r = remaster.run(cfg, DECK, "SPE1")
        shutil.copytree(next(d for d in r["outputs"]["datasets"] if d["kind"] == "grid")["path"], inbox / "grid")
    return con, inbox


@pytest.mark.parametrize("grid", ["grdecl", "egrid"])
def test_a_study_with_its_own_grid_completes_its_data_and_imports_the_grid(cfg, grid):
    from arsnt.cli import _study_build
    con, inbox = _study(cfg, "OWN", grid)
    m = load(con, "OWN")
    assert m["ready"]["geo"] and m["all_ready"], [i for i in m["issues"] if i["severity"] != "warning"]
    relaxed = {i["item"] for i in m["issues"] if i["modeler"] == "geo" and GRID_NOTE in i["message"]}
    assert {"tops", "logs", "grid spec"} <= relaxed and all(
        i["severity"] == "warning" for i in m["issues"] if GRID_NOTE in i["message"])
    assert any(i["item"] == "grid" and "arsnt study build geo OWN --import" in i["message"] for i in m["issues"])
    assert con.execute("SELECT COUNT(*) FROM data_contacts").fetchone()[0] == 1     # res's, from the spec
    studies.start_task(con, "OWN", "data", actor="engineer", cfg=cfg)
    studies.complete_task(con, "OWN", "data", {}, actor="engineer", cfg=cfg)
    studies.start_task(con, "OWN", "geo", actor="engineer", cfg=cfg)
    g = _study_build(cfg, con, "geo", "OWN", grid_import={"files": [], "units": None, "grid_title": None})
    assert g["ok"] and g["version_id"], g
    con.close()


def test_without_an_importable_grid_geo_still_needs_tops_logs_and_a_spec(cfg):
    con, inbox = _study(cfg, "NONE", None)
    (inbox / "cartesian.grdecl").write_text("SPECGRID\n 2 2 1 1 F /\nDX\n 4*100 /\nDY\n 4*100 /\nDZ\n 4*10 /\n"
                                            "TOPS\n 4*2000 /\n")        # DX/DY/DZ/TOPS: geo build makes that grid
    m = load(con, "NONE")
    req = {i["item"] for i in m["issues"] if i["modeler"] == "geo" and i["severity"] == "required"}
    assert {"tops", "logs", "grid spec"} <= req and not m["ready"]["geo"]
    assert not any(GRID_NOTE in i["message"] for i in m["issues"])
    con.close()


def test_contacts_stay_required_with_an_imported_grid(cfg):
    con, inbox = _study(cfg, "NOCONTACTS", "grdecl")
    (inbox / "contacts.json").unlink()
    m = load(con, "NOCONTACTS")
    assert m["ready"]["geo"] and not m["ready"]["res"]
    assert ("res", "required", "contacts") in {(i["modeler"], i["severity"], i["item"]) for i in m["issues"]}
    con.close()
