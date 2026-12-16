#!/usr/bin/env bash
# Makes the packages of the trials, of a version: they hold one file, and stand for the two kinds
# there are, one for every distribution and one made for each.
#
#   ci/make-packages.sh <folder> <version>
set -euo pipefail

out="$1"
version="$2"
mkdir -p "$out"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

deb() { # name, version
  local root="$work/$1-$2"
  mkdir -p "$root/DEBIAN" "$root/usr/share/$1"
  echo "$2" > "$root/usr/share/$1/version"
  printf 'Package: %s\nVersion: %s\nArchitecture: all\nMaintainer: Trial <trial@example.org>\nDescription: a trial\n' \
    "$1" "$2" > "$root/DEBIAN/control"
  # As GitHub names the files of a release: with a dot for the ~.
  dpkg-deb --root-owner-group --build "$root" "$out/$1_${2//\~/.}_all.deb" >/dev/null
}

arch() { # name, version
  local root="$work/arch-$1-$2"
  mkdir -p "$root/usr/share/$1"
  echo "$2" > "$root/usr/share/$1/version"
  printf 'pkgname = %s\npkgbase = %s\npkgver = %s\npkgdesc = a trial\nbuilddate = 0\npackager = Trial\nsize = 4\narch = any\n' \
    "$1" "$1" "$2" > "$root/.PKGINFO"
  (cd "$root" && bsdtar --uid 0 --gid 0 -cf - .PKGINFO usr | zstd -q -o "$out/$1-$2-any.pkg.tar.zst")
}

out=$(realpath "$out")
deb trial-everywhere "$version-1"
for ending in debian13 ubuntu24.04 ubuntu26.04; do
  deb trial-each "$version-1~$ending"
done
arch trial-everywhere "$version-1"
files=$(cd "$out" && printf '"%s",' *.deb *.zst)
printf '[{"name": "trial-everywhere", "version": "%s", "summary": "A <trial>", "page": "https://example.org", "files": [%s]}]\n' \
  "$version" "${files%,}" > "$out/apps.json"
