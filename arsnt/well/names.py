"""Deck names for wells (#209): a deck's well names take at most 8 characters, and Norwegian wellbore names
(15/9-F-12, 15/9-F-15 D) take more. A longer name gets a deck name: without its block prefix ("15/9-") and its
spaces (F-12, F-15D); still too long, or taken, it is cut and numbered. The study keeps its names; the well model
records the map, and the history match reads the study's history under the deck names."""
from __future__ import annotations

import re

MAX = 8


def deck_names(names) -> dict[str, str]:
    """{name: deck name} for the names longer than 8 characters; the others keep theirs, and none is given twice."""
    names = [str(n) for n in dict.fromkeys(names)]
    taken = {n for n in names if len(n) <= MAX}
    out = {}
    for n in sorted(x for x in names if len(x) > MAX):
        d = re.sub(r"\s+", "", re.sub(r"^\d+/\d+-", "", n.strip()))
        if len(d) > MAX or d in taken:
            base, k = d[:MAX - 1], 1
            while (cand := f"{base[:MAX - len(str(k))]}{k}") in taken:
                k += 1
            d = cand
        taken.add(d)
        out[n] = d
    return out
