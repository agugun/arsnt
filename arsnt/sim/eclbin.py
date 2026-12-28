"""Reading only some values of one array in an Eclipse binary file (#584): a restart state slice's cells.

The file is a sequence of records, each framed by its byte count as a big-endian int32 before and after it. An array
is a header record (8-character name, int32 count, 4-character type) followed by its data in records of at most
1,000 values (105 for character types), so any value's byte offset follows from its index. The headers are walked by
these sizes, without reading the data, to the asked report step's array (a report step starts at its SEQNUM array);
then only the asked values are read. Big-endian files with 4-byte record markers only, as OPM Flow writes them; an
array of 2^31 values or more (an X231 header) is refused, as is anything that doesn't frame as described.
"""
from __future__ import annotations

import os
import struct
from pathlib import Path

import numpy as np

SIZES = {"INTE": 4, "REAL": 4, "DOUB": 8, "LOGI": 4, "CHAR": 8, "MESS": 0}
DTYPES = {"INTE": ">i4", "REAL": ">f4", "DOUB": ">f8"}
HEADER = 16                                   # name, count, type


class ReadError(ValueError):
    """The file doesn't frame as an Eclipse binary file should, at the place read."""


def _element(kind: str) -> tuple[int, int]:
    """(bytes per value, values per data record) of a type."""
    if kind in SIZES:
        return SIZES[kind], 105 if kind == "CHAR" else 1000
    if kind.startswith("C0") and kind[2:].isdigit():
        return int(kind[2:]), 105
    raise ReadError(f"array type {kind!r} is not an Eclipse binary type")


def _data_bytes(count: int, kind: str) -> int:
    size, per = _element(kind)
    if count == 0 or size == 0:
        return 0
    return count * size + 8 * -(-count // per)


class Located:
    """Where one array's data starts, with its header as written."""

    def __init__(self, name: str, count: int, kind: str, data_at: int):
        self.name, self.count, self.kind, self.data_at = name, count, kind, data_at


def locate(path: Path, step: int, name: str) -> Located:
    """The first array called name in report step step (the SEQNUM value), by walking the record headers."""
    with open(path, "rb", buffering=0) as f:          # unbuffered: each header read takes only its 24 bytes
        size = f.seek(0, 2)
        at, seq = 0, None
        while at < size:
            f.seek(at)
            head = f.read(4 + HEADER + 4)
            if len(head) < 4 + HEADER + 4:
                raise ReadError(f"{path.name}: the file ends inside an array header at byte {at}")
            lead, raw_name, count, raw_kind, tail = struct.unpack(">i8si4si", head)
            if lead != HEADER or tail != HEADER:
                raise ReadError(f"{path.name}: no array header at byte {at} (record marker {lead}, not {HEADER}); "
                                "the file is not a big-endian Eclipse binary file with 4-byte markers, or is damaged")
            arr, kind = raw_name.decode("ascii", "replace").rstrip(), raw_kind.decode("ascii", "replace")
            if arr == "X231":
                raise ReadError(f"{path.name}: an array of 2^31 values or more at byte {at} is not read")
            if count < 0:
                raise ReadError(f"{path.name}: array {arr} at byte {at} has a negative count ({count})")
            data_at = at + 4 + HEADER + 4
            if arr == "SEQNUM":
                f.seek(data_at)
                rec = f.read(12)
                if kind != "INTE" or count < 1 or len(rec) < 8:
                    raise ReadError(f"{path.name}: SEQNUM at byte {at} gives no report step")
                seq = struct.unpack(">ii", rec[:8])[1]
            elif seq == step and arr == name:
                if data_at + _data_bytes(count, kind) > size:
                    raise ReadError(f"{path.name}: the file ends inside {name} of report step {step}")
                return Located(arr, count, kind, data_at)
            elif seq is not None and seq > step:
                break
            at = data_at + _data_bytes(count, kind)
    raise ReadError(f"{path.name}: no {name} in report step {step}")


def read_values(path: Path, arr: Located, indices: np.ndarray) -> np.ndarray:
    """arr's values at indices (0-based, ascending, unique), as float, reading only the data records they fall in
    and, of each, only the values asked. Each record's leading byte count is checked against the array's header."""
    if arr.kind not in DTYPES:
        raise ReadError(f"{arr.name} is {arr.kind}, not a numeric array")
    size, per = _element(arr.kind)
    out = np.empty(len(indices), dtype=float)
    if not len(indices):
        return out
    if indices[0] < 0 or indices[-1] >= arr.count:
        raise ReadError(f"{arr.name} has {arr.count} values; value {int(indices[-1]) + 1} was asked")
    dtype = np.dtype(DTYPES[arr.kind])
    stride = per * size + 8
    # runs of consecutive indices within one data record: one read each
    block = indices // per
    breaks = np.flatnonzero((np.diff(indices) != 1) | (np.diff(block) != 0)) + 1
    starts = np.concatenate(([0], breaks))
    ends = np.concatenate((breaks, [len(indices)]))
    checked: set[int] = set()
    fd = os.open(path, os.O_RDONLY)                     # unbuffered: each read takes only the bytes asked
    try:
        for s, e in zip(starts.tolist(), ends.tolist()):
            b = int(block[s])
            rec_at = arr.data_at + b * stride
            if b not in checked:
                lead = os.pread(fd, 4, rec_at)
                want = min(per, arr.count - b * per) * size
                if len(lead) < 4 or struct.unpack(">i", lead)[0] != want:
                    raise ReadError(f"{path.name}: data record {b + 1} of {arr.name} at byte {rec_at} is not "
                                    f"{want} bytes as its header says")
                checked.add(b)
            first = int(indices[s]) - b * per
            n = e - s
            raw = os.pread(fd, n * size, rec_at + 4 + first * size)
            if len(raw) < n * size:
                raise ReadError(f"{path.name}: the file ends inside {arr.name}")
            out[s:e] = np.frombuffer(raw, dtype=dtype)
    finally:
        os.close(fd)
    return out
