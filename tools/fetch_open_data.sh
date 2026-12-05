#!/usr/bin/env bash
# The open test decks (SPE1, SPE9, Norne from OPM's opm-tests, ODbL) are sample data now: `arsnt samples fetch
# opm-tests` (#144). This script stays for the commands that still call it; the folder argument is ignored.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
ARSNT="$(command -v arsnt || echo "$REPO/.venv/bin/arsnt")"
"$ARSNT" samples fetch opm-tests
D="$("$ARSNT" samples where opm-tests)"
echo "Decks:"
echo "  $D/spe1/SPE1CASE1.DATA"
echo "  $D/spe9/SPE9.DATA"
echo "  $D/norne/NORNE_ATW2013.DATA"
echo "Volve can't be downloaded automatically: arsnt samples list -v (Equinor Open Data Licence)."
