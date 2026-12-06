#!/usr/bin/env bash
# A signed flat apt repository from the .deb files in a folder (#140): Packages (and .gz), Release, InRelease and
# Release.gpg beside the packages, plus the public key, arsnt-archive-keyring.gpg. The release workflow attaches
# them all to the GitHub release, and apt reads them from
#
#   deb [signed-by=/usr/share/keyrings/arsnt-archive-keyring.gpg] https://github.com/agugun/arsnt/releases/latest/download/ ./
#
# which always redirects to the newest release (releases/download/vX.Y.Z/ pins one). Release assets have no
# folders, so Packages names each file without a path.
#
#   ARSNT_APT_KEY="$(cat private-key.asc)" tools/deb/make_repo.sh <folder>
#
# ARSNT_APT_KEY is the ASCII-armoured private signing key, without a passphrase (the release workflow has it as the
# repository secret ARSNT_APT_KEY; the tests make a throwaway one). Needs apt-ftparchive (apt-utils) and gpg.
set -euo pipefail

DIR="${1:?usage: tools/deb/make_repo.sh <folder with the .deb files>}"
ok()  { printf '\033[32mok\033[0m   %s\n' "$*"; }
die() { printf '\033[31mFAIL\033[0m %s\n' "$*" >&2; exit 1; }

[ -n "${ARSNT_APT_KEY:-}" ] || die "ARSNT_APT_KEY (the armoured private signing key) is not set"
command -v apt-ftparchive >/dev/null || die "apt-ftparchive is needed (sudo apt install apt-utils)"
ls "$DIR"/*.deb >/dev/null 2>&1 || die "no .deb files in $DIR"

export GNUPGHOME
GNUPGHOME="$(mktemp -d)"
trap 'rm -rf "$GNUPGHOME"' EXIT
printf '%s\n' "$ARSNT_APT_KEY" | gpg --batch --quiet --import
fpr="$(gpg --batch --with-colons --list-secret-keys | awk -F: '/^fpr:/ {print $10; exit}')"
[ -n "$fpr" ] || die "ARSNT_APT_KEY holds no secret key"

cd "$DIR"
rm -f Release InRelease Release.gpg Packages Packages.gz
apt-ftparchive packages . | sed 's#^Filename: \./#Filename: #' > Packages
gzip -9kf Packages
apt-ftparchive \
  -o APT::FTPArchive::Release::Origin=ARSNT -o APT::FTPArchive::Release::Label=ARSNT \
  -o APT::FTPArchive::Release::Suite=stable -o APT::FTPArchive::Release::Codename=stable \
  -o APT::FTPArchive::Release::Architectures=amd64 \
  -o "APT::FTPArchive::Release::Description=ARSNT, from its GitHub releases" \
  release . > "$GNUPGHOME/Release"          # written outside the folder, so it doesn't list itself
mv "$GNUPGHOME/Release" Release
rm -f InRelease Release.gpg
gpg --batch --yes --local-user "$fpr" --clearsign -o InRelease Release
gpg --batch --yes --local-user "$fpr" --armor --detach-sign -o Release.gpg Release
gpg --batch --export "$fpr" > arsnt-archive-keyring.gpg
ok "signed apt repository in $DIR ($(grep -c '^Package:' Packages) package(s), key ${fpr: -16})"
