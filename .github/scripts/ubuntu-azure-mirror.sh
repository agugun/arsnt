#!/usr/bin/env bash
# Ubuntu's archive from Azure's mirror, for CI (#276): a container's or WSL's own Ubuntu downloads from
# archive.ubuntu.com over the internet, slow at times (2 to 7 min for the same apt-in-ubuntu run; 1 MB/s in WSL);
# GitHub's runners are on Azure, and the runner's own Ubuntu uses azure.archive.ubuntu.com. Security updates come
# from it too (#286): a security.ubuntu.com server that's behind the others answers 404. Run as root,
# before apt-get update; fails if there is no Ubuntu source to change.
#
#   .github/scripts/ubuntu-azure-mirror.sh
#
# Used by tools/deb/check_apt.sh (in GitHub Actions) and the windows-wsl job (in WSL, before install-arsnt.ps1).
# pipx-in-a-container has the same lines in its workflow step, which runs before the checkout.
set -euo pipefail

mirrored=""
for f in /etc/apt/sources.list.d/ubuntu.sources /etc/apt/sources.list; do
  [ -f "$f" ] || continue
  sed -i -E 's#http://(archive|security)\.ubuntu\.com/#http://azure.archive.ubuntu.com/#g' "$f"
  if grep -q "azure.archive.ubuntu.com" "$f"; then mirrored="$f"; fi
done
if [ -z "$mirrored" ]; then
  echo "found no archive.ubuntu.com source to point at Azure's mirror" >&2
  exit 1
fi
echo "Ubuntu's archive: azure.archive.ubuntu.com, in $mirrored"
