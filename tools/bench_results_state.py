"""Time Core's restart-state slices on synthetic runs of growing size (#546, D3), with their well connections (#558)
and regions (#573).

Writes a synthetic run per size with opm.io's EclOutput: an EGRID (every tenth cell inactive) and a UNRST of
--steps report steps, each with PRESSURE, SWAT and SGAS (one value per active cell) and --wells vertical wells, each
connected in up to 10 layers from the top, written as ZWEL, IWEL and ICON (#558; every slice reads them), and an INIT
file with FIPNUM (one region per column block of ten) and SATNUM (#573). Then times, through arsnt.sim.state:
  listing   the report steps and cell keywords, and the INIT file's regions with their values and cells per value
  layer     PRESSURE at the last step, layer 1 (warm repeats)
  row       SWAT at the middle step, the middle row (warm repeats)
  column    SGAS at the first step, the middle column (warm repeats)
  region    PRESSURE at the last step, layer 1, within FIPNUM 1 (#573; warm repeats)
  geo       the run's grid against a geo version's (#550): the geo version's ACTNUM as a registered GRDECL file,
            hashed and parsed (no derived copy yet; nothing is written), then compared cell by cell
  geo_copy  the same with the file's derived copy present (#544), read without hashing the source
and the process's peak resident memory, with the UNRST's size. Warm timings report median, p95 and max. It sets no
target and judges nothing: it prints numbers, with the platform. Sizes are nx x ny x nz; the default runs 10k, 100k
and 1M cells. Each size runs in its own process, so peak memory is that size's.

Usage: python tools/bench_results_state.py [--sizes 25x20x20,50x40x50,100x100x100] [--steps 10] [--repeat 10]
                                           [--wells 500] [--json out.json]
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

DEFAULT_SIZES = "25x20x20,50x40x50,100x100x100"


NIWELZ, NZWELZ, NICONZ = 155, 3, 26           # per well and connection, as OPM Flow writes them


def well_arrays(nx: int, ny: int, nz: int, wells: int) -> tuple[int, list, np.ndarray, np.ndarray]:
    """Vertical wells at distinct (i, j), connected from layer 1 down to 10 layers, all open."""
    from arsnt.sim import state as ST
    rng = np.random.default_rng(558)
    heads = rng.choice(nx * ny, size=min(wells, nx * ny), replace=False)
    ncw = min(nz, 10)
    zwel, iwel = [], np.zeros(len(heads) * NIWELZ, dtype=np.int32)
    icon = np.zeros(len(heads) * ncw * NICONZ, dtype=np.int32)
    for w, h in enumerate(heads):
        zwel += [f"W{w:05d}".ljust(8)] + [""] * (NZWELZ - 1)
        iwel[w * NIWELZ + ST.IW_NCONN] = ncw
        for c in range(ncw):
            base = (w * ncw + c) * NICONZ
            icon[base + ST.IC_I], icon[base + ST.IC_J] = h % nx + 1, h // nx + 1
            icon[base + ST.IC_K], icon[base + ST.IC_STATUS] = c + 1, 1
    return ncw, zwel, iwel, icon


def write_run(folder: Path, nx: int, ny: int, nz: int, steps: int, wells: int = 0) -> None:
    from opm.io.ecl import EclOutput
    from arsnt.sim import state as ST
    n = nx * ny * nz
    act = np.ones(n, dtype=np.int32)
    act[::10] = 0
    nact = int(act.sum())
    g = EclOutput(str(folder / "BENCH.EGRID"))
    g.write("FILEHEAD", np.array([3, 2007] + [0] * 98, dtype=np.int32))
    g.write("GRIDHEAD", np.array([1, nx, ny, nz] + [0] * 96, dtype=np.int32))
    i, j = np.meshgrid(np.arange(nx + 1) * 50.0, np.arange(ny + 1) * 50.0)
    pillars = np.stack([i, j, np.zeros_like(i), i, j, np.full_like(i, nz * 2.0)], axis=-1)
    g.write("COORD", pillars.astype(np.float32).ravel())
    z = np.repeat(np.arange(nz, dtype=np.float32) * 2.0, 8 * nx * ny).reshape(nz, 2, -1)
    z[:, 1] += 2.0
    g.write("ZCORN", z.ravel())
    g.write("ACTNUM", act)
    g.write("ENDGRID", np.array([], dtype=np.int32))
    del g
    r = EclOutput(str(folder / "BENCH.UNRST"))
    rng = np.random.default_rng(546)
    ncw, zwel, iwel, icon = well_arrays(nx, ny, nz, wells) if wells else (0, [], None, None)
    for s in range(steps):
        ih = np.zeros(411, dtype=np.int32)
        ih[ST.IH_UNITS], ih[ST.IH_NACTIVE] = 1, nact
        ih[ST.IH_NX], ih[ST.IH_NY], ih[ST.IH_NZ] = nx, ny, nz
        ih[ST.IH_DAY], ih[ST.IH_MONTH], ih[ST.IH_YEAR] = 1, 1 + s % 12, 2025 + s // 12
        dh = np.zeros(229)
        dh[0] = 30.0 * s
        if wells:
            ih[ST.IH_NWELLS], ih[ST.IH_NCWMAX] = len(zwel) // NZWELZ, ncw
            ih[ST.IH_NIWELZ], ih[ST.IH_NZWELZ], ih[ST.IH_NICONZ] = NIWELZ, NZWELZ, NICONZ
        r.write("SEQNUM", np.array([s], dtype=np.int32))
        r.write("INTEHEAD", ih)
        if wells:
            r.write("ZWEL", zwel)
            r.write("IWEL", iwel)
            r.write("ICON", icon)
        r.write("DOUBHEAD", dh)
        for kw in ("PRESSURE", "SWAT", "SGAS"):
            r.write(kw, rng.random(nact, dtype=np.float32))
    del r
    f = EclOutput(str(folder / "BENCH.INIT"))             # #573: FIPNUM by blocks of ten columns, one SATNUM
    ih = np.zeros(411, dtype=np.int32)
    ih[ST.IH_UNITS], ih[ST.IH_NACTIVE] = 1, nact
    ih[ST.IH_NX], ih[ST.IH_NY], ih[ST.IH_NZ] = nx, ny, nz
    f.write("INTEHEAD", ih)
    f.write("PORV", np.ones(n, dtype=np.float32))
    f.write("FIPNUM", (np.arange(n)[act != 0] % nx // 10 + 1).astype(np.int32))
    f.write("SATNUM", np.ones(nact, dtype=np.int32))
    del f


def _geo_compare(folder: Path, nx: int, ny: int, nz: int) -> dict:
    """Times the comparison as arsnt.sim.state reads a registered ACTNUM: hashed and parsed without a copy, then
    from the copy a geo review would have made."""
    from arsnt.core.files import sha256_of
    from arsnt.geo import array_cache
    from arsnt.sim import state as ST
    from opm.io.ecl import EclFile
    run_act = np.asarray(EclFile(str(folder / "BENCH.EGRID"))["ACTNUM"]) != 0
    src = folder / "ACTNUM.GRDECL"
    src.write_text("ACTNUM\n" + "\n".join(" ".join(map(str, row)) for row in
                                          np.ones(nx * ny * nz, dtype=int).reshape(-1, 20)) + "\n/\n")
    cache = folder / "cache"

    def once(with_copy: bool) -> float:
        t0 = time.perf_counter()
        sha = sha256_of(src) if not with_copy else SHA[0]
        a = array_cache.cells(src, sha, cache if with_copy else None)
        ST.compare_grids((nx, ny, nz), run_act, {"geo_version_id": 1, "dims": [nx, ny, nz], "actnum": a > 0})
        return time.perf_counter() - t0
    SHA = [sha256_of(src)]
    first = once(False)
    array_cache.cells(src, SHA[0], cache)                  # the copy a geo review makes
    return {"geo_s": round(first, 3), "geo_copy_s": round(once(True), 4),
            "actnum_file_bytes": src.stat().st_size}


def _warm(fn, repeat: int) -> dict:
    t = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        t.append(time.perf_counter() - t0)
    t.sort()
    return {"median_s": round(statistics.median(t), 4), "p95_s": round(t[min(len(t) - 1, int(0.95 * len(t)))], 4),
            "max_s": round(t[-1], 4)}


def run_one(size: str, steps: int, repeat: int, wells: int = 0) -> dict:
    from arsnt.sim import state as ST
    nx, ny, nz = (int(v) for v in size.split("x"))
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        t0 = time.perf_counter()
        write_run(folder, nx, ny, nz, steps, wells)
        written = time.perf_counter() - t0
        unrst, egrid = ST.run_files(str(folder))
        t0 = time.perf_counter()
        listing = ST.listing(unrst, egrid)
        first_listing = time.perf_counter() - t0
        last, mid = listing["steps"][-1]["index"], listing["steps"][len(listing["steps"]) // 2]["index"]
        layer1 = ST.state_slice(unrst, egrid, last, "PRESSURE", "layer", 1)
        out = {"size": size, "cells": nx * ny * nz, "active_cells": listing["grid"]["active_cells"], "steps": steps,
               "wells": min(wells, nx * ny), "connections_in_layer_1": len(layer1["connections"]),
               "unrst_bytes": unrst.stat().st_size, "write_s": round(written, 2),
               "listing_s": round(first_listing, 4),
               "layer": _warm(lambda: ST.state_slice(unrst, egrid, last, "PRESSURE", "layer", 1), repeat),
               "row": _warm(lambda: ST.state_slice(unrst, egrid, mid, "SWAT", "row", (ny + 1) // 2), repeat),
               "column": _warm(lambda: ST.state_slice(unrst, egrid, 0, "SGAS", "column", (nx + 1) // 2), repeat),
               "regions": len(listing["regions"][0]["values"]),
               "region": _warm(lambda: ST.state_slice(unrst, egrid, last, "PRESSURE", "layer", 1, ("FIPNUM", 1)),
                               repeat)}
        out.update(_geo_compare(folder, nx, ny, nz))
    out["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sizes", default=DEFAULT_SIZES)
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--repeat", type=int, default=10)
    ap.add_argument("--wells", type=int, default=500)
    ap.add_argument("--json")
    ap.add_argument("--one", help=argparse.SUPPRESS)          # a single size, in this process
    a = ap.parse_args(argv)
    if a.one:
        print(json.dumps(run_one(a.one, a.steps, a.repeat, a.wells)))
        return
    rows = []
    for size in a.sizes.split(","):
        p = subprocess.run([sys.executable, __file__, "--one", size, "--steps", str(a.steps),
                            "--repeat", str(a.repeat), "--wells", str(a.wells)],
                           capture_output=True, text=True, check=True)
        rows.append(json.loads(p.stdout.strip().splitlines()[-1]))
        r = rows[-1]
        print(f"{r['size']:>13} {r['cells']:>9} cells, {r['wells']} wells, UNRST {r['unrst_bytes'] / 2**20:7.1f} MiB: "
              f"listing {r['listing_s']:.3f} s, layer {r['layer']['median_s']:.3f} s, row {r['row']['median_s']:.3f} s, "
              f"column {r['column']['median_s']:.3f} s, region {r['region']['median_s']:.3f} s (medians); geo {r['geo_s']:.3f} s, with copy "
              f"{r['geo_copy_s']:.3f} s; peak {r['peak_rss_mb']} MB")
    info = {"platform": platform.platform(), "python": platform.python_version(), "runs": rows}
    print(info["platform"], "Python", info["python"])
    if a.json:
        Path(a.json).write_text(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
