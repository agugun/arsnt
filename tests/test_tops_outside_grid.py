"""Tops outside the grid's area don't shape its surfaces (#113): with picks from a well in another field, the build
gives the same surfaces as without them, and names the well; the data manager warns about it before the build."""
import json
import shutil

import numpy as np
import pandas as pd
import pytest

from arsnt.geo.build import build_grid, read_logs
from tests.test_geo_modeler import SPEC, write_inputs
from tests.study_start import start_study

FAR = [{"well_name": "FAR-1", "surface": s, "x": 60000.0, "y": 90000.0, "tvd": z}
       for s, z in zip(SPEC["surfaces"], (3200.0, 3300.0, 3400.0))]


def test_the_build_leaves_out_tops_outside_the_grid(tmp_path):
    tops_csv, logs = write_inputs(tmp_path)
    tops = pd.read_csv(tops_csv)
    lg = read_logs(logs)
    alone = build_grid(tops, lg, SPEC, tmp_path / "alone")
    both = build_grid(pd.concat([tops, pd.DataFrame(FAR)]), lg, SPEC, tmp_path / "both")
    assert np.allclose(np.load(alone["layer_depths_file"]), np.load(both["layer_depths_file"]))
    assert both["tops_left_out"] == {"picks": 3, "wells": ["FAR-1"]} and alone["tops_left_out"]["picks"] == 0
    assert "FAR-1" not in set(both["tops"]["well_name"])


def test_a_surface_with_no_pick_inside_is_refused(tmp_path):
    tops_csv, logs = write_inputs(tmp_path)
    tops = pd.read_csv(tops_csv)
    tops = pd.concat([tops[tops["surface"] != "BaseRes"], pd.DataFrame(FAR[2:])])
    with pytest.raises(ValueError, match=r"no tops inside the grid's area for surfaces \['BaseRes'\]"):
        build_grid(tops, read_logs(logs), SPEC, tmp_path / "g")


def test_the_data_manager_names_the_wells_outside(cfg, tmp_path):
    pytest.importorskip("lasio")
    from arsnt.servers.data_server import DataService, wrap
    from tests.study_data import write_raw
    call = lambda prof, tool, **k: wrap(DataService(prof, cfg), tool)(**k)  # noqa: E731
    folder = start_study(cfg, name="FarTops", requirement="tops outside the grid")["study"]["folder"]
    write_raw(tmp_path / "raw")
    picks = pd.read_csv(tmp_path / "raw" / "picks.csv")
    far = pd.DataFrame(FAR).rename(columns={"well_name": "WELL", "x": "EASTING", "y": "NORTHING", "tvd": "TVDSS",
                                            "surface": "HORIZON"})
    pd.concat([picks, far]).to_csv(tmp_path / "raw" / "picks.csv", index=False)
    assert json.loads((tmp_path / "raw" / "grid.json").read_text())["areal"]["nx"]
    shutil.copytree(tmp_path / "raw", f"{folder}/inbox", dirs_exist_ok=True)
    call("data", "start_task", name="FarTops")
    m = call("data", "load_study_data", name="FarTops")
    said = [i for i in m["issues"] if "outside the grid's area" in i["message"]]
    assert len(said) == 1 and said[0]["severity"] == "warning" and "FAR-1" in said[0]["message"], m["issues"]
    assert m["ready"]["geo"]
