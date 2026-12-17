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

rpm() { # name, version, release
  local root="$work/rpm-$1-$2-$3"
  mkdir -p "$root"
  printf '%s\n' "Name: $1" "Version: $2" "Release: $3" "Summary: A trial" "License: GPL-3.0-or-later" \
    "BuildArch: noarch" "%description" "A trial." "%install" \
    "mkdir -p %{buildroot}/usr/share/$1" "echo $2 > %{buildroot}/usr/share/$1/version" \
    "%files" "/usr/share/$1" > "$root/$1.spec"
  rpmbuild --quiet -bb --define "_topdir $root" --define "_rpmdir $out" \
    --define "_rpmfilename %{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}.rpm" "$root/$1.spec"
}

bundle() { # name, version, architecture
  local root="$work/flatpak-$1-$2-$3"
  mkdir -p "$root/app/files" "$root/app/export"
  echo "$2" > "$root/app/files/version"
  printf '[Application]\nname=%s\nruntime=org.example.Platform/%s/1\nsdk=org.example.Sdk/%s/1\n' "$1" "$3" "$3" \
    > "$root/app/metadata"
  flatpak build-export --arch="$3" "$root/repo" "$root/app" stable >/dev/null
  flatpak build-bundle --arch="$3" "$root/repo" "$out/${1##*.}-$3.flatpak" "$1" stable
}

out=$(realpath "$out")
deb trial-everywhere "$version-1"
for ending in debian13 ubuntu24.04 ubuntu26.04; do
  deb trial-each "$version-1~$ending"
done
arch trial-everywhere "$version-1"
rpm trial-everywhere "$version" 1
for ending in fc44 fc45 leap16.0 leap16.1 tumbleweed; do
  rpm trial-each "$version" "1.$ending"
done
for architecture in x86_64 aarch64; do
  bundle org.example.trial "$version-1" "$architecture"
done
files=$(cd "$out" && printf '"%s",' *.deb *.zst *.rpm *.flatpak)
printf '[{"name": "trial-everywhere", "version": "%s", "summary": "A <trial>", "page": "https://example.org", "files": [%s]}]\n' \
  "$version" "${files%,}" > "$out/apps.json"
