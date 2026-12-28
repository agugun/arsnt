"""#584: a restart state slice reads only its own cells from the UNRST, value for value as opm.io's whole-array read.

A synthetic run written with opm.io's EclOutput: a 23 x 17 x 9 grid (3,519 cells) with every seventh cell inactive,
so each step's arrays (3,016 values) span four data records of 1,000 and slices start and end inside records; three
report steps (0, 4, 9) with PRESSURE as REAL and RS as DOUB, and a non-finite value in each. No OPM Flow.
"""
from __future__ import annotations

import struct

import numpy as np
import pytest

from arsnt.sim import eclbin
from arsnt.sim import state as ST

NX, NY, NZ = 23, 17, 9
N = NX * NY * NZ
ACT = np.array([g % 7 != 3 for g in range(N)])
NACT = int(ACT.sum())
STEPS = (0, 4, 9)


def _values(step, kw):
    v = np.arange(NACT, dtype=float) * (0.5 if kw == "RS" else 1.0) + 10000.0 * step + (7 if kw == "RS" else 0)
    v[(step * 31 + (kw == "RS")) % NACT] = np.nan if kw == "PRESSURE" else np.inf
    return v.astype(np.float32 if kw == "PRESSURE" else np.float64)


def write_big_run(folder):
    from opm.io.ecl import EclOutput
    folder.mkdir(parents=True, exist_ok=True)
    g = EclOutput(str(folder / "CASE.EGRID"))
    g.write("FILEHEAD", np.array([3, 2007] + [0] * 98, dtype=np.int32))
    g.write("GRIDHEAD", np.array([1, NX, NY, NZ] + [0] * 96, dtype=np.int32))
    g.write("COORD", np.array([v for j in range(NY + 1) for i in range(NX + 1)
                               for v in (i * 10., j * 10., 0., i * 10., j * 10., 20.)], dtype=np.float32))
    g.write("ZCORN", np.array([(k + t) * 10. for k in range(NZ) for t in (0, 1) for _ in range(4 * NX * NY)],
                              dtype=np.float32))
    g.write("ACTNUM", ACT.astype(np.int32))
    g.write("ENDGRID", np.array([], dtype=np.int32))
    r = EclOutput(str(folder / "CASE.UNRST"))
    for step in STEPS:
        ih = np.zeros(411, dtype=np.int32)
        ih[ST.IH_UNITS], ih[ST.IH_NX], ih[ST.IH_NY], ih[ST.IH_NZ], ih[ST.IH_NACTIVE] = 1, NX, NY, NZ, NACT
        ih[ST.IH_DAY], ih[ST.IH_MONTH], ih[ST.IH_YEAR] = 1, 1, 2027
        r.write("SEQNUM", np.array([step], dtype=np.int32))
        r.write("INTEHEAD", ih)
        r.write("DOUBHEAD", np.array([float(step)] + [0.0] * 228))
        r.write("ZWEL", ["NONE"])                       # a character array between them, skipped by size
        r.write("PRESSURE", _values(step, "PRESSURE"))
        r.write("RS", _values(step, "RS"))
    del r
    return ST.run_files(str(folder))


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    return write_big_run(tmp_path_factory.mktemp("big"))


def _whole(files, step, kw, axis, index):
    """The slice as #546 read it: opm.io's whole array, spread over the grid."""
    from opm.io.ecl import ERst
    full = np.full(N, np.nan)
    full[ACT] = np.asarray(ERst(str(files[0]))[kw, step], dtype=float)
    g = full.reshape(NZ, NY, NX)
    if axis == "layer":
        return g[index - 1]
    return g[:, index - 1, :] if axis == "row" else g[:, :, index - 1]


def _same(got, want):
    got = np.array([[np.nan if v is None else v for v in row] for row in got], dtype=float)
    return got.shape == want.shape and np.array_equal(got[np.isfinite(want)], want[np.isfinite(want)]) \
        and np.array_equal(np.isfinite(got), np.isfinite(want))


@pytest.mark.parametrize("kw", ["PRESSURE", "RS"])
@pytest.mark.parametrize("step", STEPS)
def test_every_slice_is_opm_io_s_values(big, step, kw):
    for axis, n in (("layer", NZ), ("row", NY), ("column", NX)):
        for index in range(1, n + 1):
            sl = ST.state_slice(*big, step, kw, axis, index)
            want = _whole(big, step, kw, axis, index)
            assert _same(sl["values"], want), (axis, index)
            finite = want[np.isfinite(want)]
            assert sl["stats"]["count"] == finite.size
            assert sl["stats"]["min"] == (float(finite.min()) if finite.size else None)
            assert sl["stats"]["max"] == (float(finite.max()) if finite.size else None)


def test_the_non_finite_and_inactive_cells_are_counted_as_before(big):
    step, kw = 4, "PRESSURE"
    gone = (step * 31) % NACT                              # the active index written NaN
    g = int(np.flatnonzero(ACT)[gone])
    k, j = g // (NX * NY) + 1, (g // NX) % NY + 1
    sl = ST.state_slice(*big, step, kw, "layer", k)
    assert sl["stats"]["non_finite"] == 1 and sl["values"][j - 1][g % NX] is None
    assert sl["stats"]["inactive"] == int((~ACT.reshape(NZ, NY, NX)[k - 1]).sum())


def test_only_the_slice_s_values_are_read(big, monkeypatch):
    asked = []
    real = eclbin.read_values

    def counting(path, arr, indices):
        asked.append(len(indices))
        return real(path, arr, indices)
    monkeypatch.setattr(ST.eclbin, "read_values", counting)
    ST.state_slice(*big, 9, "RS", "layer", 5)
    assert asked == [int(ACT.reshape(NZ, NY, NX)[4].sum())]


def _arrays(path):
    """(name, count, type, header byte offset, data byte offset) of every array, walking the file."""
    out, at, data = [], 0, path.read_bytes()
    while at < len(data):
        _, name, count, kind, _ = struct.unpack(">i8si4si", data[at:at + 24])
        kind = kind.decode()
        out.append((name.decode().rstrip(), count, kind, at, at + 24))
        at += 24 + eclbin._data_bytes(count, kind)
    return out


def _copy(big, tmp_path):
    import shutil
    for p in big:
        shutil.copy(p, tmp_path / p.name)
    return tmp_path / big[0].name, tmp_path / big[1].name


def test_a_damaged_data_record_is_refused(big, tmp_path):
    unrst, egrid = _copy(big, tmp_path)
    *_, data_at = [a for a in _arrays(unrst) if a[0] == "PRESSURE"][1]           # step 4's PRESSURE
    raw = bytearray(unrst.read_bytes())
    raw[data_at + 4008:data_at + 4012] = struct.pack(">i", 12)                   # record 2's leading count
    unrst.write_bytes(bytes(raw))
    with pytest.raises(ST.StateError, match=r"data record 2 of PRESSURE at byte \d+ is not 4000 bytes"):
        ST.state_slice(unrst, egrid, 4, "PRESSURE", "layer", 4)                  # active values 1,005-1,340
    assert ST.state_slice(unrst, egrid, 4, "PRESSURE", "layer", 1)["stats"]["count"]  # record 1 alone: read


def test_a_damaged_header_is_refused(big, tmp_path, monkeypatch):
    unrst, egrid = _copy(big, tmp_path)
    at = [a for a in _arrays(unrst) if a[0] == "ZWEL"][0][3]
    raw = bytearray(unrst.read_bytes())
    raw[at:at + 4] = struct.pack(">i", 15)
    unrst.write_bytes(bytes(raw))
    monkeypatch.setattr(ST, "_restart", lambda p: __import__("opm.io.ecl", fromlist=["ERst"]).ERst(str(big[0])))
    with pytest.raises(ST.StateError, match="no array header at byte .* not a big-endian Eclipse binary file"):
        ST.state_slice(unrst, egrid, 4, "PRESSURE", "layer", 1)


def test_a_truncated_file_is_refused(big, tmp_path, monkeypatch):
    unrst, egrid = _copy(big, tmp_path)
    *_, data_at = [a for a in _arrays(unrst) if a[0] == "RS"][-1]
    unrst.write_bytes(unrst.read_bytes()[:data_at + 100])
    monkeypatch.setattr(ST, "_restart", lambda p: __import__("opm.io.ecl", fromlist=["ERst"]).ERst(str(big[0])))
    with pytest.raises(ST.StateError, match="the file ends inside RS of report step 9"):
        ST.state_slice(unrst, egrid, 9, "RS", "layer", 1)


class _Listing:
    """opm.io's index of the run, with one array listed otherwise."""

    def __init__(self, path, kind=None, count=None):
        from opm.io.ecl import ERst
        self.inner, self.kind, self.count = ERst(str(path)), kind, count
        self.report_steps = self.inner.report_steps

    def arrays(self, step):
        out = []
        for name, kind, count in self.inner.arrays(step):
            if name == "PRESSURE":
                kind = type("K", (), {"name": self.kind})() if self.kind else kind
                count = self.count if self.count is not None else count
            out.append((name, kind, count))
        return out

    def __getitem__(self, key):
        return self.inner[key]


@pytest.mark.parametrize("kind, count, says", [
    ("DOUB", None, rf"PRESSURE in report step 4 is REAL with {NACT} values where opm.io's index lists PRESSURE, "
                   rf"DOUB, {NACT} values"),
    (None, NACT + 1, rf"is REAL with {NACT} values where opm.io's index lists PRESSURE, REAL, {NACT + 1} values"),
])
def test_an_array_that_isn_t_the_one_opm_io_lists_is_refused(big, monkeypatch, kind, count, says):
    monkeypatch.setattr(ST, "_restart", lambda p: _Listing(p, kind, count))
    monkeypatch.setattr(ST, "_cell_keywords", lambda rst, step, n: ["PRESSURE", "RS"])
    with pytest.raises(ST.StateError, match=says):
        ST.state_slice(*big, 4, "PRESSURE", "layer", 1)


def test_a_keyword_missing_at_the_step_is_refused_before_any_read(big, monkeypatch):
    real = ST.eclbin.locate
    monkeypatch.setattr(ST.eclbin, "locate", lambda *a: pytest.fail("nothing is located"))
    with pytest.raises(ST.StateError, match="report step 4 of CASE.UNRST has no cell keyword SWAT"):
        ST.state_slice(*big, 4, "SWAT", "layer", 1)
    monkeypatch.setattr(ST.eclbin, "locate", real)
    with pytest.raises(eclbin.ReadError, match="no SWAT in report step 4"):
        eclbin.locate(big[0], 4, "SWAT")


def test_the_reader_refuses_what_it_doesn_t_read(tmp_path):
    p = tmp_path / "X.UNRST"
    p.write_bytes(struct.pack("<i8si4si", 16, b"SEQNUM  ", 1, b"INTE", 16))          # little-endian markers
    with pytest.raises(eclbin.ReadError, match="not a big-endian Eclipse binary file"):
        eclbin.locate(p, 0, "PRESSURE")
    p.write_bytes(struct.pack(">i8si4si", 16, b"X231    ", -2, b"INTE", 16))
    with pytest.raises(eclbin.ReadError, match="2\\^31 values or more"):
        eclbin.locate(p, 0, "PRESSURE")
    with pytest.raises(eclbin.ReadError, match="not a numeric array"):
        eclbin.read_values(p, eclbin.Located("ZWEL", 1, "CHAR", 24), np.array([0]))


# ---- #594: the grid dimensions from GRIDHEAD, ACTNUM read once

def test_the_dimensions_are_egrid_s_and_actnum_is_read_once(big, tmp_path, monkeypatch):
    import opm.io.ecl as ecl
    from tests.test_results_state import write_run
    small = ST.run_files(str(write_run(tmp_path / "small")))
    for files in (big, small):
        dims, actnum = ST._grid(files[1])
        assert list(dims) == [int(n) for n in ecl.EGrid(str(files[1])).dimension]
        assert actnum.dtype == bool
    reads = []
    real = ecl.EclFile

    class Counting:
        def __init__(self, path):
            self.inner, self.path = real(path), path

        @property
        def arrays(self):
            return self.inner.arrays

        def __getitem__(self, key):
            if key == "ACTNUM" and self.path.endswith(".EGRID"):
                reads.append(key)
            return self.inner[key]
    monkeypatch.setattr(ecl, "EclFile", Counting)
    monkeypatch.setattr(ecl, "EGrid", lambda *a: pytest.fail("EGrid reads ACTNUM again"))
    ST.state_slice(*big, 4, "PRESSURE", "column", 3)
    assert reads == ["ACTNUM"]
    reads.clear()
    ST.listing(*big)
    assert reads == ["ACTNUM"]


def _egrid(path, gridhead=True, dims=(2, 1, 1)):
    from opm.io.ecl import EclOutput
    g = EclOutput(str(path))
    g.write("FILEHEAD", np.array([3, 2007] + [0] * 98, dtype=np.int32))
    if gridhead:
        g.write("GRIDHEAD", np.array([1, *dims] + [0] * 96, dtype=np.int32))
    g.write("ACTNUM", np.ones(2, dtype=np.int32))
    g.write("ENDGRID", np.array([], dtype=np.int32))
    del g
    return path


def test_an_egrid_without_dimensions_is_refused(tmp_path):
    with pytest.raises(ST.StateError, match="A.EGRID has no GRIDHEAD, so no grid dimensions"):
        ST._grid(_egrid(tmp_path / "A.EGRID", gridhead=False))
    with pytest.raises(ST.StateError, match=r"B.EGRID: GRIDHEAD gives no grid dimensions \(2, 0, 1\)"):
        ST._grid(_egrid(tmp_path / "B.EGRID", dims=(2, 0, 1)))
    assert ST._grid(_egrid(tmp_path / "C.EGRID"))[0] == (2, 1, 1)
