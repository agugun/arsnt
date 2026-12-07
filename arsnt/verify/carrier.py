"""The small synthetic geo model TC-03 puts its SCAL and contacts on (#58): four wells' tops and LAS logs and a
10 x 10 x 5 grid spec. A carrier for the res model, not data under test; the same as the test suite's
(tests/test_geo_modeler.py, tests/study_data.py), written here so arsnt verify runs from an installed package."""
from __future__ import annotations

import json
from pathlib import Path

WELLS = {"A": (300.0, 300.0), "B": (1700.0, 400.0), "C": (500.0, 1600.0), "D": (1600.0, 1700.0)}
SPEC = {"surfaces": ["TopRes", "MidRes", "BaseRes"], "layers": [3, 2],
        "areal": {"x0": 0.0, "y0": 0.0, "dx": 200.0, "dy": 200.0, "nx": 10, "ny": 10},
        "contacts": {"datum_depth": 2000.0, "datum_pressure": 200.0, "owc_depth": 2100.0},
        "petro": {"vsh_cutoff": 0.5, "kv_kh": 0.1}}


def top(x: float, y: float, s: str) -> float:
    return {"TopRes": 2000.0, "MidRes": 2030.0, "BaseRes": 2050.0}[s] + 0.01 * x   # dips east


def write_geo(folder: Path) -> None:
    """picks.csv (the tops as an engineer's picks table), A.las to D.las and grid.json into folder."""
    import lasio
    import numpy as np
    import pandas as pd
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{"WELL": w, "HORIZON": s, "EASTING": x, "NORTHING": y, "TVDSS": top(x, y, s)}
                  for w, (x, y) in WELLS.items() for s in SPEC["surfaces"]]).to_csv(folder / "picks.csv", index=False)
    for w in WELLS:
        las = lasio.LASFile()
        las.well.WELL.value = w
        z = np.arange(1990.0, 2080.0, 0.5)
        phi = 0.18 + 0.04 * (w in "BD") + 0.01 * np.sin(z)
        las.append_curve("DEPT", z, unit="m")
        las.append_curve("PHIE", phi)
        las.append_curve("PERM", 10 ** (1 + 8 * phi))
        las.append_curve("VSH", np.where(np.sin(z / 3) > 0.8, 0.7, 0.2))
        las.write(str(folder / f"{w}.las"), version=2)
    (folder / "grid.json").write_text(json.dumps(SPEC))
