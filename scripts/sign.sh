#!/usr/bin/env bash
# Signs a repository made by scripts/build.py: the lists of apt and of dnf, the packages and the
# lists of pacman. Then it checks every signature with the public key the repository gives out, as the
# computers that use it will.
#
#   SIGNING_KEY=... SIGNING_PASSPHRASE=... scripts/sign.sh site
#
# SIGNING_KEY is the secret signing key, armored, as scripts/make-key.sh leaves it in
# ci.secret.asc; SIGNING_PASSPHRASE its passphrase, empty when it has none.
set -euo pipefail

site="$1"
: "${SIGNING_KEY:?the secret signing key}"

# A keyring of its own, gone at the end.
GNUPGHOME=$(mktemp -d)
export GNUPGHOME
trap 'gpgconf --kill all; rm -rf "$GNUPGHOME"' EXIT

gpg --batch --quiet --import <<<"$SIGNING_KEY"

# Whether a signature is of the key the repository gives out; gpgv tells more only when it is not.
check() {
  local told
  told=$(gpgv --keyring "$(realpath "${public[0]}")" "$@" 2>&1) || { echo "$told" >&2; return 1; }
}

sign() {
  gpg --batch --yes --quiet --pinentry-mode loopback --passphrase-fd 3 --digest-algo SHA512 "$@" \
    3<<<"${SIGNING_PASSPHRASE:-}"
}

shopt -s nullglob
public=("$site"/*.gpg)
[ "${#public[@]}" -eq 1 ] || { echo "no public key in $site" >&2; exit 1; }

for release in "$site"/apt/dists/*/Release; do
  dir=$(dirname "$release")
  sign --clearsign --output "$dir/InRelease" "$release"
  sign --armor --detach-sign --output "$release.gpg" "$release"
  check "$dir/InRelease"
  check "$release.gpg" "$release"
done

for repomd in "$site"/rpm/*/*/*/repodata/repomd.xml; do
  sign --armor --detach-sign --output "$repomd.asc" "$repomd"
  check "$repomd.asc" "$repomd"
done

for file in "$site"/arch/*/*.pkg.tar.zst "$site"/arch/*/*.db "$site"/arch/*/*.files; do
  # pacman reads a signature as it is, not armored.
  sign --detach-sign --output "$file.sig" "$file"
  check "$file.sig" "$file"
done
echo "$site: signed"
