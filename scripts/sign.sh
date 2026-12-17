#!/usr/bin/env bash
# Signs a repository made by scripts/build.py: the lists of apt, those of dnf and zypper, the packages
# and the lists of pacman, the applications and the list of Flatpak. Then it checks every signature
# with the public key the repository gives out, as the computers that use it will.
#
#   SIGNING_KEY=... SIGNING_PASSPHRASE=... scripts/sign.sh site
#
# SIGNING_KEY is the secret signing key, armored, as scripts/make-key.sh leaves it in
# ci.secret.asc; SIGNING_PASSPHRASE its passphrase, empty when it has none. With applications for
# Flatpak, flatpak and ostree sign them: they must be there.
set -euo pipefail

site="$1"
: "${SIGNING_KEY:?the secret signing key}"

# A keyring of its own, gone at the end.
GNUPGHOME=$(mktemp -d)
export GNUPGHOME
trap 'gpgconf --kill all; rm -rf "$GNUPGHOME"' EXIT
echo allow-preset-passphrase >"$GNUPGHOME/gpg-agent.conf"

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

repo="$site/flatpak/repo"
if [ -d "$repo" ]; then
  # Folders of OSTree that are empty, which a site passed from one job to another has lost.
  mkdir -p "$repo"/{extensions,state,tmp,refs/heads,refs/mirrors,refs/remotes}
  # Flatpak signs by itself, and cannot be told the passphrase: the agent of this keyring is.
  while [ -n "${SIGNING_PASSPHRASE:-}" ] && read -r grip; do
    printf %s "$SIGNING_PASSPHRASE" | "$(gpgconf --list-dirs libexecdir)/gpg-preset-passphrase" --preset "$grip"
  done < <(gpg --batch --with-colons --list-secret-keys | awk -F: '$1 == "grp" { print $10 }')
  key=$(gpg --batch --with-colons --list-secret-keys | awk -F: '$1 == "fpr" { print $10; exit }')
  while IFS=/ read -r kind name architecture branch; do
    [ "$kind" = app ] || { echo "$kind/$name: not an application" >&2; exit 1; }
    flatpak build-sign --arch="$architecture" --gpg-sign="$key" --gpg-homedir="$GNUPGHOME" "$repo" "$name" "$branch"
  done < <(ostree --repo="$repo" refs)
  flatpak build-update-repo --gpg-sign="$key" --gpg-homedir="$GNUPGHOME" --generate-static-deltas "$repo" >/dev/null
  # Taken whole by someone who has only the public key.
  taken="$GNUPGHOME/taken"
  ostree init --mode=archive-z2 --repo="$taken"
  ostree --repo="$taken" remote add --gpg-import="${public[0]}" --set=gpg-verify-summary=true \
    check "file://$(realpath "$repo")"
  mapfile -t refs < <(ostree --repo="$repo" refs)
  ostree --repo="$taken" pull check "${refs[@]}" >/dev/null
fi
echo "$site: signed"
