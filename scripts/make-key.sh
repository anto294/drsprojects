#!/usr/bin/env bash
# Makes the key that signs the repository. To be run once, by its owner, on their own computer.
#
#   scripts/make-key.sh ~/drsprojects-key
#
# It asks for a passphrase, twice, and leaves in that folder, which must not be there yet:
#
#   main.secret.asc   the whole key. To keep off line, on two supports: it makes a new signing key
#                     if that of the CI is ever lost or stolen. It never goes to GitHub.
#   revoke.rev        what declares the key no longer good, to keep with it.
#   ci.secret.asc     the signing key alone, for the secret SIGNING_KEY on GitHub. It signs, and
#                     cannot make other keys.
#
# and the public key in keys/, for the repository.
set -euo pipefail

out="${1:?the folder to make}"
public="${2:-$(dirname "$0")/../keys/drsprojects.asc}"
[ ! -e "$out" ] || { echo "$out is there already" >&2; exit 1; }
[ ! -e "$public" ] || { echo "$public is there already: the repository has its key" >&2; exit 1; }

umask 077
mkdir -p "$out" "$(dirname "$public")"
GNUPGHOME=$(mktemp -d)
export GNUPGHOME
trap 'gpgconf --kill all; rm -rf "$GNUPGHOME"' EXIT

# The trials give a passphrase in TRIAL_PASSPHRASE; a person is asked by gpg.
ask=()
if [ -n "${TRIAL_PASSPHRASE+set}" ]; then
  ask=(--batch --pinentry-mode loopback --passphrase "$TRIAL_PASSPHRASE")
fi

# It does not expire: a key that does would stop every computer that uses the repository on that
# day, with no way to give them another.
gpg --quiet "${ask[@]}" --quick-generate-key "drsprojects packages" ed25519 cert never
fingerprint=$(gpg --batch --with-colons --list-keys | awk -F: '$1 == "fpr" { print $10; exit }')
gpg --quiet "${ask[@]}" --quick-add-key "$fingerprint" ed25519 sign never

gpg --quiet "${ask[@]}" --armor --output "$out/main.secret.asc" --export-secret-keys "$fingerprint"
gpg --quiet "${ask[@]}" --armor --output "$out/ci.secret.asc" --export-secret-subkeys "$fingerprint"
cp "$GNUPGHOME/openpgp-revocs.d/$fingerprint.rev" "$out/revoke.rev"
umask 022
gpg --quiet --armor --export "$fingerprint" > "$public"

echo "Fingerprint: $fingerprint"
echo "Secret files in $out, public key in $public"
