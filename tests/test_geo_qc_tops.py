"""The geo QC compares each top with the model surface at the pick's own x, y (#110), not at its well's cell centre:
on a plane dipping 0.1 m/m, a pick on the plane 128 m from its cell's centre passes, and a pick 15 m off it fails."""
import numpy as np
import pandas as pd
import pytest

from arsnt.notebooks import geo_qc_lib as qc

NX, NY, D = 10, 8, 250.0


def plane(x, y):
    return 1800.0 + 0.1 * x + 0.05 * y


def data(tops, nodes=True):
    xn, yn = np.meshgrid(D * np.arange(NX + 1), D * np.arange(NY + 1))
    xc, yc = np.meshgrid(D * (np.arange(NX) + 0.5), D * (np.arange(NY) + 0.5))
    d = {"areal": {"x0": 0.0, "y0": 0.0, "dx": D, "dy": D}, "nx": NX, "ny": NY,
         "spec": {"surfaces": ["Top", "Base"], "layers": [1]},
         "layer_depths": np.stack([plane(xc, yc), plane(xc, yc) + 50]),
         "layer_nodes": np.stack([plane(xn, yn), plane(xn, yn) + 50]) if nodes else None,
         "tops": pd.DataFrame(tops, columns=["well_name", "surface", "x", "y", "tvd"])}
    return d


@pytest.mark.parametrize("nodes", [True, False])
def test_a_pick_on_a_dipping_surface_passes(nodes):
    x, y = 1058.0, 1011.0                     # 58 m east, 114 m south of its cell's centre (1125, 1125)
    d = data([("W1", "Top", x, y, plane(x, y)), ("W1", "Base", x, y, plane(x, y) + 50)], nodes)
    mf = qc.tops_misfit(d)
    assert mf["misfit"].abs().max() < 1e-6, mf
    assert qc.surface_checks(d)[0]["status"] == "pass"


def test_a_pick_off_the_surface_still_fails():
    x, y = 1058.0, 1011.0
    d = data([("W1", "Top", x, y, plane(x, y) - 15.0)])
    f = qc.surface_checks(d)[0]
    assert f["status"] == "fail" and "+15.00 m (W1, Top)" in f["detail"], f


def test_a_pick_beyond_the_grid_takes_the_edge():
    x, y = -300.0, 500.0                      # within the build's margin, west of the grid
    d = data([("W2", "Top", x, y, plane(0.0, y))])
    assert abs(qc.tops_misfit(d)["misfit"].iloc[0]) < 1e-6
