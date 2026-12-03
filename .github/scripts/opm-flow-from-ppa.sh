#!/usr/bin/env bash
# OPM Flow from the OPM PPA on Launchpad, keeping the downloaded .debs in ~/opm-debs for the CI cache (#85).
# Exits non-zero if Launchpad can't be reached; the workflow then falls back to opm-flow-from-docker.sh.
# (A script of its own, not a block in the workflow: inside the workflow's `if`, bash would ignore `set -e`.)
set -euo pipefail
retry="-o Acquire::Retries=3"
sudo dpkg --configure -a || true
sudo rm -rf ~/opm-debs && mkdir -p ~/opm-debs/partial
sudo apt-get update -q $retry
sudo apt-get install -yq $retry software-properties-common
sudo apt-add-repository -y ppa:opm/ppa
sudo apt-get update -q $retry
sudo apt-get install -yq $retry -o Dir::Cache::archives="$HOME/opm-debs" \
  -o APT::Keep-Downloaded-Packages=true mpi-default-bin libopm-simulators-bin
sudo rm -rf ~/opm-debs/partial ~/opm-debs/lock && sudo chown -R "$USER" ~/opm-debs
command -v flow >/dev/null
echo "saved for the cache: $(ls ~/opm-debs/*.deb | wc -l) packages"
