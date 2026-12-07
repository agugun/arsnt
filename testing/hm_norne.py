#!/usr/bin/env python3
"""History matching on Norne (testing/history-match-norne.md): the code is arsnt/verify/norne_hm.py, where its
docstring says what it does. `arsnt verify NORNE-HM` runs it with a report.

    python testing/hm_norne.py --out <dir> [--norne <NORNE_ATW2013.DATA>] [--parallel 3] [--skip-sensitivity]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if __name__ == "__main__":
    from arsnt.verify.norne_hm import main
    main()
