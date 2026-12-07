#!/usr/bin/env python3
"""Study input from a deck and from another study, on real decks (TC-02, #63; testing/data-management.md): the case's
code is arsnt/verify/tc02_decks.py, where its docstring says what it checks. `arsnt verify TC-02` runs SPE1, SPE9 and
Norne with a report.

A deck whose initial state has warnings (Volve) waits for a person: the script stops, says what to look at and accept,
and `--after-accept` in the same --ws completes the deck tasks and runs the compare checks.

  testing/deck_study_check.py [--ws DIR] [--decks spe1,spe9,norne,volve] [--keep]      (VOLVE_DECK=.../VOLVE_2016.DATA)
  testing/deck_study_check.py --ws DIR --decks volve --after-accept

Prints PASS or FAIL per check; ends with "PASS deck and study input", exits 1, or 3 while a deck waits for you.
"""
import os
import sys

from _case import finish, parser, start


def main() -> int:
    ap = parser(__doc__, "deck-study")
    ap.add_argument("--decks", default="spe9,norne")
    ap.add_argument("--after-accept", action="store_true",
                    help="phase 2, in the --ws of phase 1, once you've accepted the decks' initial states")
    a = ap.parse_args()
    from arsnt.verify import core, tc02_decks as T
    ws = a.ws.expanduser()
    toml = ws / "arsnt.toml"
    keys = [k.strip() for k in a.decks.split(",")]
    start("TC-02")
    if a.after_accept:
        if not toml.is_file():
            sys.exit(f"{toml} is missing: give phase 1's --ws")
        os.environ["ARSNT_CONFIG"] = str(toml)
        T.after_accept(T._con(), keys)
        return finish("deck and study input", ws, keep=True)
    for key in keys:
        if not T.DECKS[key].is_file():
            sys.exit(f"{T.DECKS[key]} is missing: arsnt samples fetch "
                     f"{'volve --from <its zip or folder>' if key == 'volve' else 'opm-tests'}")
    cfg, con = core.workspace(ws)
    for key in keys:
        T.one_deck(con, key, T.DECKS[key], ws)
    waiting = ""
    if T.WAITING:
        decks = [f"deck {d} ({n})" for n, d in T.WAITING]
        waiting = ("\nWAITING for you: the initial state" + (f"s of {', '.join(decks[:-1])} and {decks[-1]} have"
                                                             if len(decks) > 1 else f" of {decks[0]} has") +
                   f" warnings to look at.\n  export ARSNT_CONFIG={toml}\n" +
                   "".join(f"  arsnt results open --deck {d} --init      # look at it\n"
                           f"  arsnt review accept-init {d}              # accept it (or reject it with a comment)\n"
                           for _, d in T.WAITING) +
                   f"  testing/deck_study_check.py --ws {ws} --decks "
                   f"{','.join(sorted({n.split('_')[0].lower() for n, _ in T.WAITING}))} --after-accept")
    return finish("deck and study input", ws, a.keep, waiting)


if __name__ == "__main__":
    sys.exit(main())
