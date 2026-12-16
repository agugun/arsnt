"""Layer depths wherever a geo model holds them (#369): the header's tops and dz, the geo modeler's layer depths
file, or the TOPS and DZ arrays a deck gives (SPE1's DZ: 20, 30 and 50 ft from 8325 ft). The deck renderer, the well
QC notebook and the well workbench place perforations given in measured depth with them."""
import json

import numpy as np
import pytest

from arsnt.deck.render import resolve_completions
from arsnt.geo.layers import layer_depths
from tests.qc_paths import qc as qc_path  # noqa: E402

SPE1_TOPS = [8325, 8345, 8375, 8425]          # the surfaces of SPE1's three layers, ft


def header(**k):
    return {"grid_type": "cartesian", "nx": 10, "ny": 10, "nz": 3, "dx": 1000.0, "dy": 1000.0, "dz": None,
            "tops": 8325.0, "spec_json": None, **k}


def dz_file(tmp_path, text="DZ\n 100*20 100*30 100*50 /\n"):
    p = tmp_path / "DZ.INC"
    p.write_text(text)
    return {"keyword": "DZ", "const_value": None, "file_id": 7, "path": str(p)}


def test_each_source_in_order(tmp_path):
    by_path = lambda p: p.get("path")                                    # noqa: E731
    z = layer_depths(header(), [dz_file(tmp_path)], by_path)             # the header's tops, the DZ array
    assert z.shape == (4, 10, 10) and list(z[:, 4, 6]) == SPE1_TOPS
    z = layer_depths(header(dz=10.0), [dz_file(tmp_path)], by_path)      # a header dz first, as before
    assert list(z[:, 0, 0]) == [8325, 8335, 8345, 8355]
    np.save(tmp_path / "z.npy", np.full((4, 10, 10), 1.0) * np.arange(4)[:, None, None])
    spec = json.dumps({"layer_depths_file": str(tmp_path / "z.npy")})  # the geo modeler's surfaces next
    assert list(layer_depths(header(spec_json=spec), [dz_file(tmp_path)], by_path)[:, 0, 0]) == [0, 1, 2, 3]
    tops = {"keyword": "TOPS", "const_value": 8000.0, "file_id": None}  # a TOPS constant replaces the header's
    assert list(layer_depths(header(), [dz_file(tmp_path), tops], by_path)[:, 0, 0]) == [8000, 8020, 8050, 8100]
    dz = {"keyword": "DZ", "const_value": 25.0, "file_id": None}
    assert list(layer_depths(header(), [dz], by_path)[:, 0, 0]) == [8325, 8350, 8375, 8400]


def test_a_tops_array_for_every_cell_gives_each_layer_s_top(tmp_path):
    p = tmp_path / "TOPS.INC"
    p.write_text("TOPS\n 100*8325 100*8345 100*8400 /\n")              # a 25 ft gap above layer 3
    tops = {"keyword": "TOPS", "const_value": None, "file_id": 8, "path": str(p)}
    z = layer_depths(header(tops=None), [dz_file(tmp_path), tops], lambda r: r.get("path"))
    assert list(z[:, 0, 0]) == [8325, 8345, 8400, 8450]


def test_no_depths_no_layers(tmp_path):
    by_path = lambda p: p.get("path")                                    # noqa: E731
    assert layer_depths(header(), [], by_path) is None                   # no dz anywhere
    assert layer_depths(header(tops=None), [dz_file(tmp_path)], by_path) is None
    assert layer_depths(header(), [dz_file(tmp_path, "DZ\n 30*20 /\n")], by_path) is None   # the wrong size
    assert layer_depths(header(grid_type="corner_point"), [dz_file(tmp_path)], by_path) is None


@pytest.mark.parametrize("md, k", [((8330, 8340), (1, 1)), ((8350, 8370), (2, 2)), ((8380, 8420), (3, 3)),
                                   ((8340, 8400), (1, 3))])
def test_md_perforations_land_in_spe1_s_layers(tmp_path, md, k):
    """A vertical well in column (5, 5): SPE1's layers are 8325-8345, 8345-8375 and 8375-8425 ft."""
    p = dz_file(tmp_path)
    geo = {"header": header(), "tables": {"geo_properties": [{**p, "path": None}]}}
    well = {"tables": {"well_trajectory": [{"well_name": "P", "md": d, "x": 4500.0, "y": 4500.0, "tvd": d}
                                           for d in (0.0, 9000.0)],
                       "well_completions": [{"well_name": "P", "event_date": "2015-01-01", "i": None, "j": None,
                                             "k1": None, "k2": None, "top_md": md[0], "bottom_md": md[1]}]}}
    (c,) = resolve_completions(geo, well, None, {7: p["path"]})            # the path by its file id, as decks do
    assert (c["i"], c["j"], c["k1"], c["k2"]) == (5, 5, *k)


@pytest.mark.qc
def test_the_well_qc_and_workbench_place_wells_in_spe1_s_geo(cfg, spe1, tmp_path):
    """SPE1's own geo model, read from its deck: DZ an array, no header dz. A well's MD perforations are placed
    (not n/a) in the QC, and the workbench offers the perforated cells view."""
    import pandas as pd
    from arsnt.geo.review_app import ReviewApp
    from arsnt.well.pipeline import build_well_model
    from tests.test_review_res_well import get
    d = tmp_path / "w"
    d.mkdir()
    pd.DataFrame([{"well_name": "P2", "type": "PRODUCER", "phase": "OIL", "x": 4500, "y": 4500, "ref_depth": 8400}]
                 ).to_csv(d / "wells.csv", index=False)
    pd.DataFrame([{"well_name": "P2", "md": m, "inc": 0, "azi": 0, "x0": 4500.0, "y0": 4500.0} for m in (0, 9000)]
                 ).to_csv(d / "surveys.csv", index=False)
    pd.DataFrame([{"well_name": "P2", "date": "2015-01-01", "top_md": 8350, "bottom_md": 8370}]
                 ).to_csv(d / "perfs.csv", index=False)
    pd.DataFrame([{"well_name": "P2", "date": "2015-01-01", "control": "ORAT", "rate": 1000, "bhp": 1000}]
                 ).to_csv(d / "controls.csv", index=False)
    files = {"wells": d / "wells.csv", "surveys": d / "surveys.csv", "perforations": d / "perfs.csv",
             "controls": d / "controls.csv"}
    r = build_well_model(cfg, {k: str(v) for k, v in files.items()}, "P2_Wells", geo_version_id=spe1["models"]["geo"])
    assert r["ok"], r
    s = json.loads((qc_path(cfg, "well_P2_Wells_v1") / "qc_summary.json").read_text())
    st = {f["check"]: f for f in s["findings"]}
    assert st["Perforations inside the grid's layers"]["status"] == "pass", st
    app = ReviewApp(cfg, r["version_id"], token="T", kind="well")
    _, m = get(app, f"/api/meta?version_id={r['version_id']}")
    assert "perforated_cells" in m["views"], m
