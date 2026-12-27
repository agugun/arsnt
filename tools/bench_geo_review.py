"""Time Core's geo review on imported corner-point grids of growing size (#544, D1).

Builds a synthetic imported grid per size (a tilted, slightly rotated corner-point grid with eight cell keywords:
PORO, PERMX, PERMY, PERMZ, NTG, SATNUM, FIPNUM, FACIES), imports it through Core's grid import into a scratch
workspace, and times, through ReviewApp's own HTTP handler:
  open         ReviewApp created and /api/meta answered, in a fresh process state (cold: no review cache)
  layer_map    the first layer map of PORO, layer 1
  reopen       a new ReviewApp on the same version and /api/meta (what a later session pays), and its first layer map
  next_layer   PORO, layer 2 (20 warm repeats)
  section      a section of PORO along x through the middle column (20 warm repeats)
  distributions  PORO by cell (20 warm repeats)
and the process's peak resident memory after the run. Warm timings report median, p95 and max. It sets no target
and judges nothing: it prints numbers, with the platform. Sizes are nx x ny x nz; the default runs 10k, 100k and 1M
cells. Each size runs in its own process, so open is cold and peak memory is that size's.

Usage: python tools/bench_geo_review.py [--sizes 25x20x20,50x40x50,100x100x100] [--repeat 20] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

KEYWORDS = ("PORO", "PERMX", "PERMY", "PERMZ", "NTG", "SATNUM", "FIPNUM", "FACIES")
DEFAULT_SIZES = "25x20x20,50x40x50,100x100x100"


def _kw(f, name, toks):
    f.write(f"{name}\n")
    for i in range(0, len(toks), 8):
        f.write(" " + " ".join(toks[i:i + 8]) + "\n")
    f.write("/\n\n")


def write_grid(folder: Path, nx: int, ny: int, nz: int) -> list[Path]:
    """A synthetic Petrel-style export: rotated 10 degrees, dipping 1 % along i, 4 m layers, random properties."""
    rng = np.random.default_rng(544)
    dx, dy, dz, top, rot = 50.0, 50.0, 4.0, 2000.0, np.radians(10.0)
    jj, ii = np.meshgrid(np.arange(ny + 1), np.arange(nx + 1), indexing="ij")
    u, v = ii * dx, jj * dy
    x = 450000.0 + u * np.cos(rot) - v * np.sin(rot)
    y = 6780000.0 + u * np.sin(rot) + v * np.cos(rot)
    coord = np.stack([x, y, np.full_like(x, top - 10), x, y, np.full_like(x, top + nz * dz + 100)], axis=-1)
    i_node = np.arange(nx)[None, :, None] + np.array([0, 1])[None, None, :]          # [1, nx, 2]
    k_node = np.arange(nz)[:, None] + np.array([0, 1])[None, :]                      # [nz, 2]
    z = top + 0.01 * i_node[None, None] * dx + k_node[:, :, None, None, None] * dz    # [nz, 2, 1, nx, 2]
    z = np.broadcast_to(z, (nz, 2, ny, nx, 2))
    zcorn = np.broadcast_to(z[:, :, :, None, :, :], (nz, 2, ny, 2, nx, 2)).reshape(-1)
    folder.mkdir(parents=True, exist_ok=True)
    g = folder / "BENCH_GRID.GRDECL"
    with open(g, "w") as f:
        f.write(f"GRIDUNIT\n 'METRES' '' /\n\nSPECGRID\n {nx} {ny} {nz} 1 F /\n\n")
        _kw(f, "COORD", [f"{t:.3f}" for t in coord.reshape(-1)])
        _kw(f, "ZCORN", [f"{t:.3f}" for t in zcorn])
        _kw(f, "ACTNUM", ["1"] * (nx * ny * nz))
    p = folder / "BENCH_PROPS.GRDECL"
    n = nx * ny * nz
    ii = np.broadcast_to(np.arange(nx), (nz, ny, nx)).reshape(-1)
    with open(p, "w") as f:
        poro = 0.1 + 0.2 * rng.random(n)
        _kw(f, "PORO", [f"{t:.4f}" for t in poro])
        for k in ("PERMX", "PERMY", "PERMZ"):
            _kw(f, k, [f"{t:.2f}" for t in 10 ** (1 + 2 * rng.random(n))])
        _kw(f, "NTG", [f"{t:.3f}" for t in 0.5 + 0.5 * rng.random(n)])
        _kw(f, "SATNUM", [str(1 + int(t >= nx // 2)) for t in ii])
        _kw(f, "FIPNUM", [str(1 + int(t * 3 // nx)) for t in ii])
        _kw(f, "FACIES", [str(1 + int(t)) for t in rng.integers(0, 4, n)])
    return [g, p]


def _call(app, method, path, body=None):
    t = time.perf_counter()
    st, _, raw = app.handle(method, path, {"host": ""}, json.dumps(body).encode() if body is not None else b"")
    dt = time.perf_counter() - t
    if st != 200:
        raise SystemExit(f"{path} {body}: {st} {raw[:300]!r}")
    return dt


def run_one(size: str, repeat: int) -> dict:
    """One size, in this process: import, then time the review calls."""
    from arsnt.core.config import Config
    from arsnt.core import db
    from arsnt.geo import grid_import as gi
    from arsnt.geo.review_app import ReviewApp
    nx, ny, nz = (int(s) for s in size.split("x"))
    with tempfile.TemporaryDirectory() as tmp:
        cfg = Config(database=Path(tmp) / "opm.db", file_store=Path(tmp) / "files")
        db.init_db(cfg.database)
        files = write_grid(cfg.file_store / "inbox" / "bench", nx, ny, nz)
        t = time.perf_counter()
        r = gi.import_geo_model(cfg, files, name="Bench")
        t_import = time.perf_counter() - t
        if not r.get("ok"):
            raise SystemExit(f"import failed: {r}")
        vid = r["version_id"]
        t = time.perf_counter()
        app = ReviewApp(cfg, vid, token="T")
        _call(app, "GET", f"/api/meta?version_id={vid}")
        t_open = time.perf_counter() - t
        view = {"fig": "layer_map", "kw": "PORO", "layer": 1, "version_id": vid}
        t_first = _call(app, "POST", "/api/view", {"spec": view})
        app.con.close()
        t = time.perf_counter()                        # a later open: a new workbench on the same version
        app = ReviewApp(cfg, vid, token="T")
        _call(app, "GET", f"/api/meta?version_id={vid}")
        t_reopen = time.perf_counter() - t
        t = time.perf_counter()
        _call(app, "POST", "/api/view", {"spec": view})
        t_reopen_map = time.perf_counter() - t
        warm = {
            "next_layer": [{"fig": "layer_map", "kw": "PORO", "layer": 2 if nz > 1 else 1, "version_id": vid}],
            "section": [{"fig": "section", "kw": "PORO", "cell": [nx // 2 + 1, ny // 2 + 1], "along": "x",
                         "version_id": vid}],
            "distributions": [{"fig": "distributions", "kw": "PORO", "version_id": vid}],
        }
        out = {"size": size, "cells": nx * ny * nz, "import_s": round(t_import, 3), "open_s": round(t_open, 3),
               "layer_map_s": round(t_first, 4), "reopen_s": round(t_reopen, 3), "reopen_layer_map_s": round(t_reopen_map, 4)}
        for name, (spec,) in warm.items():
            ts = sorted(_call(app, "POST", "/api/view", {"spec": spec}) for _ in range(repeat))
            out[name] = {"median_s": round(statistics.median(ts), 4),
                         "p95_s": round(ts[min(len(ts) - 1, int(np.ceil(0.95 * len(ts))) - 1)], 4),
                         "max_s": round(ts[-1], 4)}
        app.con.close()
    out["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sizes", default=DEFAULT_SIZES)
    ap.add_argument("--repeat", type=int, default=20)
    ap.add_argument("--json")
    ap.add_argument("--one", help=argparse.SUPPRESS)          # a single size, in this process
    a = ap.parse_args(argv)
    if a.one:
        print(json.dumps(run_one(a.one, a.repeat)))
        return
    import os
    results = []
    for size in a.sizes.split(","):
        p = subprocess.run([sys.executable, __file__, "--one", size, "--repeat", str(a.repeat)], capture_output=True,
                           text=True, check=False)
        if p.returncode:
            raise SystemExit(f"{size}: {p.stderr[-2000:]}")
        results.append(json.loads(p.stdout.strip().splitlines()[-1]))
        print(json.dumps(results[-1]), flush=True)
    import arsnt
    env = {"python": platform.python_version(), "numpy": np.__version__, "platform": platform.platform(),
           "cpus": os.cpu_count(), "arsnt": getattr(arsnt, "__version__", "?"), "repeat": a.repeat}
    print(json.dumps(env))
    if a.json:
        Path(a.json).write_text(json.dumps({"env": env, "results": results}, indent=1))


if __name__ == "__main__":
    main()
