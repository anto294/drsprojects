#!/usr/bin/env bash
# Tries the whole of it, with a key made for the occasion: makes the repository, signs it, serves
# it on this computer, and uses it from clean containers of each distribution.
#
#   ci/trial.sh                           with small packages made here: install, update, and what
#                                         must be refused
#   ci/trial.sh <folder> <package>...     with the packages scripts/collect.py put in a folder:
#                                         installs those named
#
# IMAGES="fedora:45 debian:trixie" ci/trial.sh tries only those. "flatpak" is Flatpak, on Debian: with
# the packages of a folder it is tried only when asked for, and wants the names Flatpak has for them.
#
# Needs podman or docker, and python3. What it makes is in trial/, which it empties first.
set -euo pipefail
cd "$(dirname "$0")/.."

engine=$(command -v podman || command -v docker)
port=8099
url="http://localhost:$port"
images="debian:trixie ubuntu:24.04 ubuntu:26.04 fedora:44 fedora:45 archlinux:latest opensuse/leap:16.0 opensuse/leap:16.1 opensuse/tumbleweed:latest"
[ $# -gt 0 ] || images+=" flatpak"
read -ra images <<<"${IMAGES:-$images}"

rm -rf trial
mkdir trial
"$engine" build --quiet --tag drsprojects-tools --file ci/Containerfile ci >/dev/null

# Runs a script of this repository where the repository is made.
tool() { "$engine" run --rm --network none --env SIGNING_KEY --env SIGNING_PASSPHRASE --env TRIAL_PASSPHRASE \
  --volume "$PWD:/src" --workdir /src drsprojects-tools "$@"; }

# Makes and signs trial/<name> from a folder of packages, with one of the keys.
make_site() { # name, packages, key
  tool scripts/build.py "$2" "trial/$1" --url "$url" --key trial/key.asc
  # As they are lost on the way from the job that builds to the one that signs.
  tool find "trial/$1" -type d -empty -delete
  SIGNING_KEY=$(cat "trial/$3/ci.secret.asc") tool scripts/sign.sh "trial/$1"
  tool scripts/list.py "trial/$1"
}

# A passphrase, as the true key is to have.
export SIGNING_PASSPHRASE="a trial" TRIAL_PASSPHRASE="a trial"
tool scripts/make-key.sh trial/key trial/key.asc
tool scripts/make-key.sh trial/stranger trial/stranger.asc

if [ $# -gt 0 ]; then
  make_site old "$1" key
  shift
else
  for version in 1.0 2.0 3.0; do tool ci/make-packages.sh "trial/packages-$version" "$version"; done
  make_site old trial/packages-1.0 key
  make_site new trial/packages-2.0 key
  make_site last trial/packages-3.0 key

  # Version 3.0 signed by someone else, who gives out their own key in place of ours.
  tool scripts/build.py trial/packages-3.0 trial/other-key --url "$url" --key trial/stranger.asc
  SIGNING_KEY=$(cat trial/stranger/ci.secret.asc) tool scripts/sign.sh trial/other-key
  cp trial/last/index.html trial/other-key/
  # With no signature at all.
  tool scripts/build.py trial/packages-3.0 trial/no-signature --url "$url" --key trial/key.asc
  tool flatpak build-update-repo trial/no-signature/flatpak/repo >/dev/null
  # Signed 2.0, with the lists of 3.0 put in.
  # shellcheck disable=SC2016  # Expanded in there.
  tool sh -c '
    cp -r trial/new trial/changed-list
    for list in $(cd trial/last && find apt/dists -path "*binary*" -type f) ; do
      mkdir -p "trial/changed-list/$(dirname "$list")"; cp "trial/last/$list" "trial/changed-list/$list"
    done
    # Where apt looks first too: under the sum of the list of 2.0, or it would find the right one.
    for list in $(cd trial/new && find apt/dists -name "Packages*" -type f); do
      for kind in 256 512; do
        sum=$("sha${kind}sum" "trial/new/$list" | cut -d" " -f1)
        cp "trial/last/$list" "trial/changed-list/$(dirname "$list")/by-hash/SHA$kind/$sum"
      done
    done
    cp trial/last/apt/pool/* trial/changed-list/apt/pool/
    for dir in x86_64 aarch64; do
      cp trial/last/arch/$dir/*.pkg.tar.zst* trial/last/arch/$dir/drsprojects.db trial/last/arch/$dir/drsprojects.files \
        trial/changed-list/arch/$dir/
    done
    # Those of dnf and zypper have their own sum in the name: what is in them changes, and the name stays.
    for list in $(cd trial/new && find rpm -path "*/repodata/*-*"); do
      cp "trial/last/$(dirname "$list")"/*-"${list##*-}" "trial/changed-list/$list"
    done
    cp trial/last/rpm/pool/* trial/changed-list/rpm/pool/
    # The signature of the list of Flatpak stays that of 2.0.
    for file in $(cd trial/last/flatpak/repo && find . -type f ! -name "*.sig"); do
      mkdir -p "trial/changed-list/flatpak/repo/$(dirname "$file")"
      cp "trial/last/flatpak/repo/$file" "trial/changed-list/flatpak/repo/$file"
    done
    cp -r trial/last trial/changed-package
    for file in trial/changed-package/apt/pool/*.deb trial/changed-package/arch/*/*.pkg.tar.zst \
      trial/changed-package/rpm/pool/*.rpm; do
      # One byte, and the size stays the same: only the sums and the signatures can tell.
      printf x | dd of="$file" bs=1 seek=100 conv=notrunc status=none
    done
    # What is in an application of Flatpak is small here: one byte near the end of each piece.
    rm -r trial/changed-package/flatpak/repo/deltas
    for file in $(find trial/changed-package/flatpak/repo/objects -name "*.filez"); do
      printf x | dd of="$file" bs=1 seek=$(($(stat -c %s "$file") - 3)) conv=notrunc status=none
    done'
fi

failed=0
python3 -m http.server "$port" --bind 127.0.0.1 --directory trial/live >trial/server.log 2>&1 &
server=$!
trap 'kill "$server"' EXIT
for image in "${images[@]}"; do
  ln -sfn old trial/live
  echo "== $image"
  kind=
  [ "$image" != flatpak ] || { kind=flatpak; image=debian:trixie; }
  log="trial/${kind:-${image//[:\/]/-}}.log"
  # Those of openSUSE are under its own name.
  [[ "$image" = */* ]] || image="library/$image"
  if timeout --kill-after 10 900 "$engine" run --rm --network host --env KIND="$kind" --volume "$PWD:/src" --workdir /src \
    "docker.io/$image" bash ci/test-client.sh trial "$@" >"$log" 2>&1; then
    grep -E "^(ok|installed): " "$log"
  else
    failed=1
    tail -n 25 "$log"
  fi
done
exit "$failed"
