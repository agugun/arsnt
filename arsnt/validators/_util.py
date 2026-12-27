from __future__ import annotations

import re
from pathlib import Path


class Issues(list):
    def error(self, rule: str, message: str, where: str | None = None):
        self.append({"rule": rule, "severity": "error", "message": message, **({"where": where} if where else {})})

    def warn(self, rule: str, message: str, where: str | None = None):
        self.append({"rule": rule, "severity": "warning", "message": message, **({"where": where} if where else {})})


def rows(con, sql: str, *args) -> list[dict]:
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def strictly_increasing(xs) -> bool:
    return all(b > a for a, b in zip(xs, xs[1:]))


def non_decreasing(xs, tol=0.0) -> bool:
    return all(b >= a - tol for a, b in zip(xs, xs[1:]))


def non_increasing(xs, tol=0.0) -> bool:
    return all(b <= a + tol for a, b in zip(xs, xs[1:]))


def contiguous_regions(values) -> bool:
    s = sorted(set(values))
    return bool(s) and s == list(range(1, len(s) + 1))


_REPEAT = re.compile(r"^(\d+)\*(.*)$")


def read_array(path: str | Path) -> list[float]:
    """Read a cell array from a GRDECL-style or plain whitespace file.

    Skips '--' comments, keyword lines (alphabetic first token) and the '/' terminator;
    expands Eclipse repeat syntax 'N*value'.
    """
    return parse_cells(Path(path).read_text()).tolist()


def read_cells(path: str | Path):
    """read_array's values as a float64 numpy array (#544): the same parse, without a list of floats."""
    return parse_cells(Path(path).read_text())


_NOT_PLAIN = re.compile(r"[^0-9 \t.eE+\-]")            # a line with only these is numbers alone (or text to check)


def parse_cells(text: str):
    """parse_array's values as a float64 numpy array, vectorised (#544, D3): runs of plain numeric lines go to numpy
    in one call, and only lines with a repeat, a keyword, a '/' or anything else are read token by token, by
    parse_array's own rules. Whenever numpy's count of a run differs from its tokens, or anything is not understood,
    the whole text is parsed by parse_array instead, so the values (and any error) are always parse_array's."""
    import warnings

    import numpy as np
    pieces: list = []
    plain: list[str] = []

    def flush():
        if plain:
            run = " ".join(plain)
            with warnings.catch_warnings():
                warnings.simplefilter("error")
                a = np.fromstring(run, dtype=float, sep=" ")
            b = np.frombuffer(run.encode("ascii"), dtype=np.uint8)
            ws = (b == 32) | (b == 9)                      # tokens: where a space or tab is followed by text
            if a.size != int(np.count_nonzero(ws[:-1] & ~ws[1:])) + int(not ws[0]):
                raise ValueError("not plain numbers")
            pieces.append(a)
            plain.clear()

    try:
        for line in text.splitlines():
            if "--" in line:
                line = line.split("--", 1)[0]
            if not _NOT_PLAIN.search(line):
                if line.strip():
                    plain.append(line)
                continue
            flush()
            vals: list[float] = []
            done = False
            for tok in line.split():
                if tok == "/":
                    done = True
                    break
                if tok[0].isalpha():
                    break                                  # keyword line
                m = _REPEAT.match(tok)
                if m:
                    if vals:
                        pieces.append(np.asarray(vals, dtype=float))
                        vals = []
                    pieces.append(np.full(int(m.group(1)), float(m.group(2))))
                else:
                    vals.append(float(tok))
            if vals:
                pieces.append(np.asarray(vals, dtype=float))
            if done:
                break
        flush()
    except (ValueError, DeprecationWarning):
        return np.asarray(parse_array(text), dtype=float)
    return np.concatenate(pieces) if pieces else np.zeros(0)


def parse_array(text: str) -> list[float]:
    """read_array's parser on text already read (the rock QC dataset parses the bytes it verified, #471)."""
    out: list[float] = []
    for line in text.splitlines():
        line = line.split("--", 1)[0].strip()
        if not line:
            continue
        for tok in line.split():
            if tok == "/":
                return out
            if tok[0].isalpha():
                break  # keyword line
            m = _REPEAT.match(tok)
            if m:
                out.extend([float(m.group(2))] * int(m.group(1)))
            else:
                out.append(float(tok))
    return out
