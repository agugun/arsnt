#!/usr/bin/env bash
# OPM Flow from OPM's own Docker image, for CI (#85): no Launchpad, whose outage failed CI runs on 2026-12-03.
#
# The image (openporousmedia/opmreleases) is Ubuntu 24.04 with OPM installed from that same PPA, so its binaries are
# built for the runner's system. This copies `flow` and the shared libraries it needs that the runner doesn't have
# into /opt/opm, and puts a `flow` wrapper on the PATH that finds them. OpenMPI comes from Ubuntu's own archive (not
# Launchpad): flow is built against it, and OpenMPI loads its plugins from where it is installed.
#
# About 50 s on a GitHub runner (OpenMPI 22 s, the pull 18 s, the copy 7 s).
#
#   .github/scripts/opm-flow-from-docker.sh [image]
#
# The default is pinned to an OPM release, so a new release never changes a CI run on its own: when OPM releases
# (April and October), move it to the new tag (hub.docker.com/r/openporousmedia/opmreleases/tags) in its own PR.
set -euo pipefail
IMAGE="${1:-openporousmedia/opmreleases:2026.10}"
retry="-o Acquire::Retries=3"

sudo apt-get update -q $retry
sudo apt-get install -yq $retry mpi-default-bin

docker pull -q "$IMAGE"
cid=$(docker create "$IMAGE")
trap 'docker rm -f "$cid" >/dev/null' EXIT

# where flow is in the image, and the libraries it resolves there ("soname path" per line)
info=$(docker run --rm --entrypoint sh "$IMAGE" -c \
  'f=$(readlink -f "$(command -v flow)"); echo "$f"; ldd "$f" | awk "/=> \\// {print \$1, \$3}"')
flow_path=$(echo "$info" | head -1)
echo "flow in the image: $flow_path"

sudo mkdir -p /opt/opm/bin /opt/opm/lib
docker cp -L "$cid:$flow_path" /tmp/flow && sudo mv /tmp/flow /opt/opm/bin/flow
copied=0
while read -r soname path; do
  case "$soname" in
    libc.so*|libm.so*|libpthread.so*|libdl.so*|librt.so*|libresolv.so*|ld-linux*) continue ;;   # the C library
  esac
  ldconfig -p | grep -q "^[[:space:]]*$soname " && continue          # the runner has it (OpenMPI, boost, ...)
  docker cp -L "$cid:$path" "/tmp/$soname" && sudo mv "/tmp/$soname" "/opt/opm/lib/$soname"
  copied=$((copied + 1))
done < <(echo "$info" | tail -n +2)
echo "copied $copied libraries the runner doesn't have"

sudo tee /usr/local/bin/flow >/dev/null <<'EOF'
#!/bin/sh
# OPM Flow copied from OPM's Docker image (.github/scripts/opm-flow-from-docker.sh)
LD_LIBRARY_PATH=/opt/opm/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH} exec /opt/opm/bin/flow "$@"
EOF
sudo chmod +x /usr/local/bin/flow
missing=$(LD_LIBRARY_PATH=/opt/opm/lib ldd /opt/opm/bin/flow | grep "not found" || true)
if [ -n "$missing" ]; then echo "flow still misses: $missing"; exit 1; fi
flow --version | head -1
