#!/usr/bin/env bash
# OPM Flow from the OPM PPA on Launchpad: CI's fallback when OPM's Docker image can't be had (#85), and how
# tools/install.sh installs it for users. Retries downloads; exits non-zero if Launchpad can't be reached.
set -euo pipefail
retry="-o Acquire::Retries=3"
sudo dpkg --configure -a || true
sudo apt-get update -q $retry
sudo apt-get install -yq $retry software-properties-common
sudo apt-add-repository -y ppa:opm/ppa
sudo apt-get update -q $retry
sudo apt-get install -yq $retry mpi-default-bin libopm-simulators-bin
command -v flow >/dev/null
