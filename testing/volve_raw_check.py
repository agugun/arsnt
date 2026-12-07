#!/usr/bin/env python3
"""Volve's raw data through the data manager: one real field with every type together, stored, read back and
consumed (TC-09, #95; testing/data-management.md): the case's code is arsnt/verify/tc09_volve.py, where its docstring
says what it checks. Needs $VOLVE_RAW (the Volve data village extract) and Volve's deck ($VOLVE_DECK, or arsnt samples
fetch volve --from ...).

  testing/volve_raw_check.py [--ws DIR] [--keep]            # phase 1: up to the whole study's initial state
  arsnt review accept-init <deck>                          # you, at a terminal (ARSNT_CONFIG=<ws>/arsnt.toml)
  testing/volve_raw_check.py --ws DIR --after-accept       # phase 2: Flow runs the whole study's deck

(`arsnt verify TC-09` accepts the initial state in its own workspace when it matches the reference.)
Prints PASS or FAIL per check; ends with "PASS volve raw", exits 1, or 3 while the deck waits for you.
"""
import os
import sys

from _case import finish, parser, start


def main() -> int:
    ap = parser(__doc__, "volve-raw")
    ap.add_argument("--after-accept", action="store_true",
                    help="phase 2, in the --ws of phase 1, once you've accepted the whole study's initial state")
    a = ap.parse_args()
    from arsnt.verify import core, tc09_volve as T
    ws = a.ws.expanduser()
    toml = ws / "arsnt.toml"
    start("TC-09")
    if a.after_accept:
        if not toml.is_file():
            sys.exit(f"{ws}: no workspace of phase 1 there")
        os.environ["ARSNT_CONFIG"] = str(toml)
        from arsnt.core import config
        T.after_accept(config.load())
        return finish("volve raw", ws, keep=True)
    missing = [r for r in (T.PRODUCTION, T.PICKS, T.PERFS, T.EDM, T.HUGIN_TOP, T.SEABED, *T.LOGS_WITH_PHI)
               if not (T.RAW / r).is_file()]
    if not str(T.RAW) or str(T.RAW) == "." or missing:
        sys.exit(f"VOLVE_RAW={T.RAW}: missing {', '.join(missing) or 'the folder'} (the Volve data village "
                 "extract; testing/data-management.md says which files)")
    cfg, con = core.workspace(ws)
    T._run(cfg, con)
    waiting = ""
    if T.WAITING:
        d = T.WAITING["deck_id"]
        waiting = (f"\nWAITING for you: the initial state of deck {d} "
                   f"({'; '.join(T.WAITING['warnings']) or 'no warnings'}).\n  export ARSNT_CONFIG={toml}\n"
                   f"  arsnt results open --deck {d} --init      # look at it\n"
                   f"  arsnt review accept-init {d}              # accept it (or reject it with a comment)\n"
                   f"  testing/volve_raw_check.py --ws {ws} --after-accept")
    return finish("volve raw", ws, a.keep, waiting)


if __name__ == "__main__":
    sys.exit(main())
