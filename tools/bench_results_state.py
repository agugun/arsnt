"""Time Core's restart-state slices on synthetic runs of growing size (#546, D3), with their well connections (#558)
and regions (#573), each slice read two ways (#584): as Core reads it, only the slice's cells from the UNRST, and as
#546 read it, the step's whole keyword array through opm.io, spread over the grid.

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
with the UNRST's size. Warm timings report median, p95 and max. For each way of reading, the reading process's peak
resident memory and, per slice, the bytes one slice reads (the process's rchar from /proc/self/io: every byte read
from a file, the EGRID's and INIT's included, whether the page cache held it or not).

Each size is written in a process of its own, then read in one process per way, so each peak is that reading's
alone. It sets no target and judges nothing: it prints numbers, with the platform. Sizes are nx x ny x nz; the
default runs 10k, 100k and 1M cells; 10M is opt-in (#584, maintainer's decision), e.g. --sizes 200x250x200 (a UNRST
of about 0.5 GB per 10 steps, and minutes to write).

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


def _rchar() -> int | None:
    try:
        return int(next(line.split()[1] for line in open("/proc/self/io") if line.startswith("rchar:")))
    except (OSError, StopIteration):
        return None


def _whole_array_read(ST) -> None:
    """#546's read, for comparison: the step's whole array through opm.io, spread over the grid, and the plane's
    global indices from a full-grid range. Only the value read changes; the rest of state_slice is Core's."""
    def plane(dims, axis, index):
        nx, ny, nz = dims
        n = {"layer": nz, "row": ny, "column": nx}[axis]
        if not 1 <= index <= n:
            raise ST.StateError(f"{ST.AXES[axis]} {index} is outside the grid")
        g = np.arange(nx * ny * nz).reshape(nz, ny, nx)
        if axis == "layer":
            return g[index - 1], ["J", "I"]
        return (g[:, index - 1, :], ["K", "I"]) if axis == "row" else (g[:, :, index - 1], ["K", "J"])

    def values(unrst, rst, step, keyword, aidx):
        active = np.asarray(rst[keyword, step], dtype=float)
        padded = np.append(active, np.nan)                   # aidx -1 (inactive) reads the NaN at the end
        return padded[aidx]
    ST._plane, ST._slice_values = plane, values


def read_one(folder: Path, size: str, way: str, repeat: int) -> dict:
    """The slices read one way, in this process: timings, bytes read per slice, and the reading's peak memory."""
    from arsnt.sim import state as ST
    nx, ny, _ = (int(v) for v in size.split("x"))
    if way == "whole":
        _whole_array_read(ST)
    unrst, egrid = ST.run_files(str(folder))
    t0 = time.perf_counter()
    listing = ST.listing(unrst, egrid)
    first_listing = time.perf_counter() - t0
    last, mid = listing["steps"][-1]["index"], listing["steps"][len(listing["steps"]) // 2]["index"]
    asks = {"layer": (last, "PRESSURE", "layer", 1, None), "row": (mid, "SWAT", "row", (ny + 1) // 2, None),
            "column": (0, "SGAS", "column", (nx + 1) // 2, None),
            "region": (last, "PRESSURE", "layer", 1, ("FIPNUM", 1))}
    out = {"way": way, "listing_s": round(first_listing, 4)}
    for name, (step, kw, axis, index, region) in asks.items():
        before = _rchar()
        answer = ST.state_slice(unrst, egrid, step, kw, axis, index, region)
        after = _rchar()
        out[name] = _warm(lambda: ST.state_slice(unrst, egrid, step, kw, axis, index, region), repeat)
        out[name]["bytes_read"] = after - before if before is not None and after is not None else None
        out[name]["values"] = answer["values"]               # compared between the ways, then dropped
        if name == "layer":
            out["connections_in_layer_1"] = len(answer["connections"])
    out["regions"] = len(listing["regions"][0]["values"])
    out["active_cells"] = listing["grid"]["active_cells"]
    if way == "slice":
        out.update(_geo_compare(folder, *(int(v) for v in size.split("x"))))
    out["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    return out


def _child(*args) -> dict:
    p = subprocess.run([sys.executable, __file__, *map(str, args)], capture_output=True, text=True, check=True)
    return json.loads(p.stdout.strip().splitlines()[-1])


def run_one(size: str, steps: int, repeat: int, wells: int = 0) -> dict:
    """One size: written in a process of its own, then read in one process per way."""
    nx, ny, nz = (int(v) for v in size.split("x"))
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        wrote = _child("--write", folder, "--one", size, "--steps", steps, "--wells", wells)
        ways = {w: _child("--read", w, folder, "--one", size, "--repeat", repeat) for w in ("slice", "whole")}
        unrst_bytes = next(folder.glob("*.UNRST")).stat().st_size
    for kind in ("layer", "row", "column", "region"):
        if ways["slice"][kind].pop("values") != ways["whole"][kind].pop("values"):
            raise SystemExit(f"{size}: the two ways' {kind} slices differ")
    s = ways["slice"]
    return {"size": size, "cells": nx * ny * nz, "active_cells": s.pop("active_cells"), "steps": steps,
            "wells": min(wells, nx * ny), "connections_in_layer_1": s.pop("connections_in_layer_1"),
            "regions": s.pop("regions"), "unrst_bytes": unrst_bytes, "write_s": wrote["write_s"],
            "slice": s, "whole": {k: v for k, v in ways["whole"].items()
                                  if k not in ("active_cells", "connections_in_layer_1", "regions")}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sizes", default=DEFAULT_SIZES)
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--repeat", type=int, default=10)
    ap.add_argument("--wells", type=int, default=500)
    ap.add_argument("--json")
    ap.add_argument("--one", help=argparse.SUPPRESS)          # a single size, in this process
    ap.add_argument("--write", type=Path, help=argparse.SUPPRESS)
    ap.add_argument("--read", nargs=2, metavar=("WAY", "FOLDER"), help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.write:
        nx, ny, nz = (int(v) for v in a.one.split("x"))
        t0 = time.perf_counter()
        write_run(a.write, nx, ny, nz, a.steps, a.wells)
        print(json.dumps({"write_s": round(time.perf_counter() - t0, 2)}))
        return
    if a.read:
        print(json.dumps(read_one(Path(a.read[1]), a.one, a.read[0], a.repeat)))
        return
    rows = []
    for size in a.sizes.split(","):
        rows.append(run_one(size, a.steps, a.repeat, a.wells))
        r = rows[-1]
        print(f"{r['size']:>13} {r['cells']:>9} cells, {r['wells']} wells, UNRST {r['unrst_bytes'] / 2**20:7.1f} MiB; "
              f"listing {r['slice']['listing_s']:.3f} s; geo {r['slice']['geo_s']:.3f} s, with copy "
              f"{r['slice']['geo_copy_s']:.3f} s")
        for way in ("slice", "whole"):
            w = r[way]
            print(f"{'':>15}{way:>6}: " + ", ".join(
                f"{k} {w[k]['median_s']:.4f} s {w[k]['bytes_read'] / 2**20:.2f} MiB"
                if w[k]['bytes_read'] is not None else f"{k} {w[k]['median_s']:.4f} s"
                for k in ("layer", "row", "column", "region"))
                + f" (medians, read per slice); peak {w['peak_rss_mb']} MB")
    info = {"platform": platform.platform(), "python": platform.python_version(), "runs": rows}
    print(info["platform"], "Python", info["python"])
    if a.json:
        Path(a.json).write_text(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
