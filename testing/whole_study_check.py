#!/usr/bin/env python3
"""A whole study from raw data, Volve's, taken to a deck that OPM Flow runs (TC-08, #64, #267;
testing/data-management.md): the case's code is arsnt/verify/tc08_whole.py, where its docstring says what it checks.
Needs Volve's raw data and deck (arsnt samples fetch volve-raw volve --from ...).

Here the deck's initial state waits for you, as it does for an engineer: phase 1 stops there and says what to look at
and accept; `--after-accept` in the same --ws completes the deck task and runs Flow to the end. (`arsnt verify TC-08`
accepts it in its own workspace when it matches the reference.)

  testing/whole_study_check.py [--ws DIR] [--keep]
  testing/whole_study_check.py --ws DIR --after-accept

Prints PASS or FAIL per check; ends with "PASS whole study", exits 1, or 3 while the deck waits for you.
"""
import os
import sys

from _case import finish, parser, start


def main() -> int:
    ap = parser(__doc__, "whole")
    ap.add_argument("--after-accept", action="store_true",
                    help="phase 2, in the --ws of phase 1, once you've accepted the deck's initial state")
    a = ap.parse_args()
    from arsnt.verify import core, tc08_whole as T
    ws = a.ws.expanduser()
    toml = ws / "arsnt.toml"
    start("TC-08")
    if a.after_accept:
        if not toml.is_file():
            sys.exit(f"{toml} is missing: give phase 1's --ws")
        os.environ["ARSNT_CONFIG"] = str(toml)
        from arsnt.core import config
        T.after_accept(config.load())
        return finish("whole study", ws, keep=True)     # phase 2 keeps the workspace: the run is there to look at
    T.volve.need_raw()
    cfg, con = core.workspace(ws)
    T._run(cfg, con)
    waiting = ""
    if T.WAITING:
        d = T.WAITING["deck_id"]
        waiting = (f"\nWAITING for you: the initial state of deck {d} "
                   f"({'; '.join(T.WAITING['warnings']) or 'no warnings'}).\n  export ARSNT_CONFIG={toml}\n"
                   f"  arsnt results open --deck {d} --init      # look at it\n"
                   f"  arsnt review accept-init {d}              # accept it (or reject it with a comment)\n"
                   f"  testing/whole_study_check.py --ws {ws} --after-accept")
    return finish("whole study", ws, a.keep, waiting)


if __name__ == "__main__":
    sys.exit(main())
