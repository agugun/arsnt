"""SATNUM/ROCKNUM region arrays and SATNUM table coverage for the rock QC dataset (#471).

Reproduces the region rules of ``validators.res.validate`` for SATNUM and ROCKNUM (sites res.003-005,
res.007-010 in Studio #100's inventory) over the validator's population: every grid cell of the registered
array. The array is read only from its registered path, and only after the bytes read match the registry's
SHA-256 and size; the same bytes are parsed (``_util.parse_array``, the validator's parser). Where the
validator would fall back to one region because an array cannot be read, these outcomes are not evaluated:
nothing is inferred. ``validators.res`` is unchanged.
"""
from __future__ import annotations

import hashlib
import math
import os
import stat
from collections import Counter
from dataclasses import dataclass

from ._util import contiguous_regions, parse_array

SAT_TABLES = ("swof", "sgof", "swfn", "sgfn", "sof3")
KEYWORDS = ("SATNUM", "ROCKNUM")
_HEX = frozenset("0123456789abcdef")


@dataclass(frozen=True)
class ArrayRead:
    state: str                       # verified | unavailable | refused | not_read | not_applicable
    reason: str
    values: tuple[float, ...] | None = None
    read_size_bytes: int | None = None


def read_registered_array(path, sha256, size_bytes, kind) -> ArrayRead:
    """Read a region array from its registry record; the bytes parsed are the bytes verified."""
    if kind != "property" or not isinstance(path, str) or not os.path.isabs(path) \
            or not isinstance(sha256, str) or len(sha256) != 64 or not set(sha256) <= _HEX \
            or (size_bytes is not None and (type(size_bytes) is not int or size_bytes < 0)):
        return ArrayRead("refused", "invalid_registration")
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return ArrayRead("unavailable", "file_missing")
    except OSError:
        return ArrayRead("refused", "file_unreadable")
    if stat.S_ISLNK(st.st_mode):
        return ArrayRead("refused", "symlink")
    if not stat.S_ISREG(st.st_mode):
        return ArrayRead("refused", "not_regular_file")
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as f:
            data = f.read()
    except OSError:
        return ArrayRead("refused", "file_unreadable")
    if size_bytes is not None and len(data) != size_bytes:
        return ArrayRead("refused", "size_mismatch", read_size_bytes=len(data))
    if hashlib.sha256(data).hexdigest() != sha256:
        return ArrayRead("refused", "hash_mismatch", read_size_bytes=len(data))
    try:
        values = tuple(parse_array(data.decode("utf-8")))
    except (UnicodeDecodeError, ValueError):
        # validators.res reports a file it cannot parse as "cannot read" (an error)
        return ArrayRead("unavailable", "unparseable", read_size_bytes=len(data))
    return ArrayRead("verified", "registered_bytes_match", values, len(data))


def _typed_number(x):
    return {"kind": "real", "value": repr(float(x))}


def distinct(values, ncell=None):
    """Distinct values with cell counts; a constant covers every cell."""
    if values is None:
        return None
    counts = Counter(values)
    if ncell is not None and len(values) == 1:
        counts = Counter({values[0]: ncell})
    finite = sorted(v for v in counts if math.isfinite(v))
    other = sorted((v for v in counts if not math.isfinite(v)), key=repr)
    return [{"value": _typed_number(v), "cells": counts[v]} for v in (*finite, *other)]


@dataclass(frozen=True)
class RegionRule:
    rule_id: str
    keyword: str
    check: str
    criterion: str
    legacy_key: str
    legacy_severity: str
    table: str | None = None
    version: int = 1
    family: str = "region"


def _rules():
    out = []
    for kw in KEYWORDS:
        out += [
            RegionRule(f"rock.region.{kw.lower()}.array_read", kw, "array_read",
                       "a registered array file can be read", "array_read", "error"),
            RegionRule(f"rock.region.{kw.lower()}.array_length", kw, "array_length",
                       "an array file holds one value per geo grid cell", "array_length", "error"),
            RegionRule(f"rock.region.{kw.lower()}.integer_values", kw, "integer_values",
                       "every value is an integer >= 1", "range", "error"),
            RegionRule(f"rock.region.{kw.lower()}.contiguous", kw, "contiguous",
                       "the values run 1..N without gaps", "regions", "error"),
        ]
    for t in SAT_TABLES:
        out += [
            RegionRule(f"rock.region.satnum.tables_cover.{t}", "SATNUM", "tables_cover",
                       f"{t.upper()} has a table for every SATNUM 1..max(SATNUM) when it has rows",
                       "regions", "error", t),
            RegionRule(f"rock.region.satnum.tables_used.{t}", "SATNUM", "tables_used",
                       f"{t.upper()} has no table above max(SATNUM) (evaluated when every SATNUM has a table)",
                       "regions", "warning", t),
        ]
    return tuple(out)


RULES = _rules()


def _region_state(kw, source, read, ncell):
    """The values the validator would hold for kw, or why there are none."""
    if source["source"] == "absent":
        return None, "absent_source_default_1"
    if source["source"] == "constant":
        v = source["const_raw"]
        if type(v) not in (int, float):
            return None, "constant_not_numeric"
        return (float(v),), None
    if read is None or read.state != "verified":
        return None, "array_not_verified" if read is None or read.state == "refused" else "array_unavailable"
    return read.values, None


def evaluate(sources: dict, reads: dict, ncell: int, tables: dict) -> list[tuple]:
    """(rule, scope, applicability, result, reason, evidence, legacy_message) per evaluated scope."""
    out = []
    rules = {r.rule_id: r for r in RULES}
    sat_values, sat_basis = None, None
    for kw in KEYWORDS:
        src, read = sources[kw], reads.get(kw)
        k = kw.lower()
        values, why = _region_state(kw, src, read, ncell)
        is_file = src["source"] == "file"
        # array_read
        r = rules[f"rock.region.{k}.array_read"]
        if not is_file:
            out.append((r, {}, "not_applicable", "not_applicable", f"{src['source']}_source", {}, None))
        elif read is None:
            out.append((r, {}, "applicable", "not_evaluated", "not_read", {}, None))
        elif read.state == "verified":
            out.append((r, {}, "applicable", "pass", read.reason, {"read_size_bytes": read.read_size_bytes}, None))
        elif read.state == "unavailable":
            out.append((r, {}, "applicable", "fail", read.reason, {"read_size_bytes": read.read_size_bytes},
                        f"cannot read {kw}"))
        else:  # refused: stricter than the validator, which reads the path without checking it
            out.append((r, {}, "applicable", "not_evaluated", read.reason,
                        {"read_size_bytes": read.read_size_bytes}, None))
        # array_length
        r = rules[f"rock.region.{k}.array_length"]
        length_ok = values is not None
        if not is_file:
            out.append((r, {}, "not_applicable", "not_applicable", f"{src['source']}_source", {}, None))
        elif values is None:
            out.append((r, {}, "applicable", "not_evaluated", why, {}, None))
        else:
            length_ok = len(values) == ncell
            out.append((r, {}, "applicable", "pass" if length_ok else "fail",
                        "condition_met" if length_ok else "length_mismatch",
                        {"value_count": len(values), "grid_cells": ncell},
                        None if length_ok else f"{kw} has {len(values)} values, the geo grid has {ncell} cells"))
        usable = values is not None and length_ok
        # integer_values (the validator checks it only once the length is right)
        r = rules[f"rock.region.{k}.integer_values"]
        range_ok = False
        if src["source"] == "absent":
            out.append((r, {}, "not_applicable", "not_applicable", "absent_source_default_1", {}, None))
        elif not usable:
            out.append((r, {}, "applicable", "not_evaluated", why or "array_length_failed", {}, None))
        else:
            bad = [v for v in set(values) if not math.isfinite(v) or v < 1 or v != int(v)]
            range_ok = not bad
            out.append((r, {}, "applicable", "pass" if range_ok else "fail",
                        "condition_met" if range_ok else "invalid_values",
                        {"distinct_values": distinct(values, ncell if not is_file else None),
                         "invalid_values": [_typed_number(v) for v in sorted(bad, key=repr)]},
                        None if range_ok else f"{kw} must be integers >= 1"))
        # contiguous (the validator checks it for every array it holds)
        r = rules[f"rock.region.{k}.contiguous"]
        if src["source"] == "absent":
            out.append((r, {}, "not_applicable", "not_applicable", "absent_source_default_1", {}, None))
        elif not usable:
            out.append((r, {}, "applicable", "not_evaluated", why or "array_length_failed", {}, None))
        elif not all(math.isfinite(v) for v in values):
            out.append((r, {}, "applicable", "not_evaluated", "nonfinite_values", {}, None))
        else:
            ints = sorted({int(v) for v in values})
            ok = contiguous_regions(int(v) for v in values)
            out.append((r, {}, "applicable", "pass" if ok else "fail", "condition_met" if ok else "gaps",
                        {"distinct_integers": ints},
                        None if ok else f"{kw} values must run 1..N without gaps"))
        if kw == "SATNUM":
            if src["source"] == "absent":
                sat_values, sat_basis = 1, "absent_source_default_1"
            elif usable and range_ok:
                sat_values, sat_basis = int(max(values)), f"{src['source']}_source"
            else:
                sat_basis = why or ("array_length_failed" if not usable else "invalid_satnum_values")
    # SATNUM table coverage (res.009 error, else res.010 warning)
    for t in SAT_TABLES:
        cover, used = rules[f"rock.region.satnum.tables_cover.{t}"], rules[f"rock.region.satnum.tables_used.{t}"]
        rows = tables[t]
        keys = {r["satnum"] for r in rows}
        scope = {"table": t}
        if not rows:
            for r in (cover, used):
                out.append((r, scope, "not_applicable", "not_applicable", "table_empty", {}, None))
            continue
        if any(type(s) is not int or s < 1 for s in keys):
            for r in (cover, used):
                out.append((r, scope, "unknown", "not_evaluated", "invalid_region_key", {}, None))
            continue
        if sat_values is None:
            for r in (cover, used):
                out.append((r, scope, "unknown", "not_evaluated", sat_basis, {}, None))
            continue
        nsat = sat_values
        missing = sorted(set(range(1, nsat + 1)) - keys)
        extra = sorted(keys - set(range(1, nsat + 1)))
        evidence = {"max_satnum": nsat, "satnum_basis": sat_basis, "tables": sorted(keys),
                    "missing_tables": missing, "tables_above_max_satnum": extra}
        out.append((cover, scope, "applicable", "fail" if missing else "pass",
                    "missing_tables" if missing else "condition_met", evidence,
                    f"{t.upper()} has no table for SATNUM {missing}, grid uses 1..{nsat}" if missing else None))
        if missing:
            out.append((used, scope, "unknown", "not_evaluated", "superseded_by_missing_tables", evidence, None))
        else:
            out.append((used, scope, "applicable", "fail" if extra else "pass",
                        "tables_above_max_satnum" if extra else "condition_met", evidence,
                        f"{t.upper()} tables {extra} are not used by SATNUM (1..{nsat}); fine if IMBNUM or another "
                        f"region array selects them" if extra else None))
    return out
