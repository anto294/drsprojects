#!/usr/bin/env bash
# Uses the repository as a computer would, in a clean container of a distribution: with the
# commands of the page, as they are written there.
#
#   ci/test-client.sh <folder of ci/trial.sh> <package>...    installs them, and that is all
#   ci/test-client.sh <folder of ci/trial.sh>                 the whole trial, with its packages
set -euo pipefail

trial="$1"
shift

# The page is written for a user; here it is root, in a container that may have no sudo.
sudo() { "$@"; }

# The commands of a block of the page, by its id.
block() {
  sed -n "/<pre id=\"$1\">/,\$ { p; /<\/pre>/q }" "$trial/live/index.html" | sed 's/<[^>]*>//g; s/&gt;/>/g; s/&amp;/\&/g'
}

# Has the server give out another of the repositories of the trial.
serve() { ln -sfn "$1" "$trial/live"; }

# The lists of the distribution, before ours is added: its servers give out halves of them while they
# take a new version, for some minutes.
update_system() {
  local left
  for left in 4 3 2 1 0; do
    apt-get -o APT::Update::Error-Mode=any update -qq && return
    [ "$left" = 0 ] || sleep 45
  done
  return 1
}

package="trial-everywhere"
if [ "${KIND:-}" = flatpak ]; then
  kind=flatpak
  package=org.example.trial
  export DEBIAN_FRONTEND=noninteractive
  update_system
  apt-get install -y -qq --no-install-recommends flatpak ca-certificates >/dev/null
  mine=~/.local/share/flatpak
  # With nothing kept from before, as above.
  refresh() { rm -rf "$mine/repo/tmp/cache"; flatpak remote-ls --user drsprojects; }
  # The trial has no runtime: its application is never started.
  get() { flatpak install --user -y --noninteractive --no-deps --or-update drsprojects "$@"; }
  version() { cat "$mine/app/$1/current/active/files/version" 2>/dev/null || flatpak info --user --show-commit "$1"; }
  declare -A reason=(
    [other-key]="public key not found"
    [no-signature]="no summary signatures found"
    [changed-list]="BAD signature"
    [changed-package]="Corrupted file object"
  )
elif command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  kind=apt
  # What a computer has and a container lacks.
  update_system
  apt-get install -y -qq --no-install-recommends wget ca-certificates >/dev/null
  apt-get() { command apt-get -o Acquire::Languages=none "$@"; }
  # With nothing kept from before, or a list that is known already would not be asked for again.
  refresh() { apt-get clean; rm -f /var/lib/apt/lists/localhost*; apt-get update; }
  get() { apt-get install -y --no-install-recommends "$@"; }
  version() { dpkg-query -W -f '${Version}' "$1"; }
  # Why each is to be refused, as apt says it.
  declare -A reason=(
    [other-key]="Missing key|NO_PUBKEY"
    [no-signature]="is not signed"
    [changed-list]="Hash Sum mismatch|unexpected size"
    [changed-package]="Hash Sum mismatch|unexpected size"
  )
elif command -v zypper >/dev/null; then
  kind=zypper
  zypper() { command zypper --non-interactive "$@"; }
  refresh() { rm -rf /var/cache/zypp/{raw,solv,packages}/drsprojects; zypper refresh drsprojects; }
  get() { zypper install --no-recommends "$@"; }
  version() { rpm -q --queryformat '%{VERSION}-%{RELEASE}' "$1"; }
  declare -A reason=(
    [other-key]="signed with an unknown key"
    [no-signature]="is unsigned"
    [changed-list]="[Dd]igest|exceeded the expected filesize"
    [changed-package]="[Dd]igest"
  )
elif command -v dnf >/dev/null; then
  kind=dnf
  # With nothing kept of ours from before, as above: the lists of Fedora are large, and stay.
  refresh() { rm -rf /var/cache/libdnf5/drsprojects-*; dnf makecache -y --repo drsprojects; }
  # To dnf, installing what is there already is not bringing it up to date.
  get() { dnf install -y "$@"; dnf upgrade -y "$@"; }
  version() { rpm -q --queryformat '%{VERSION}-%{RELEASE}' "$1"; }
  declare -A reason=(
    [other-key]="Signing key not found"
    [no-signature]="repomd.xml.asc"
    [changed-list]="[Cc]hecksum"
    [changed-package]="[Cc]hecksum"
  )
else
  kind=pacman
  pacman-key --init >/dev/null 2>&1
  pacman-key --populate >/dev/null 2>&1
  # pacman looks for a key it does not know on a server of keys, over and over when that answers:
  # there is none here.
  echo "keyserver hkp://127.0.0.1:9" | tee -a /etc/pacman.d/gnupg/gpg.conf >>/etc/pacman.d/gnupg/dirmngr.conf
  refresh() { rm -f /var/cache/pacman/pkg/trial-*; pacman -Syy; }
  get() { pacman -S --noconfirm "$@"; }
  version() { pacman -Q "$1" | cut -d' ' -f2; }
  declare -A reason=(
    [other-key]="key \"[0-9A-F]+\" is unknown"
    [no-signature]="failed retrieving file 'drsprojects.db.sig'"
    [changed-list]="signature from .* is invalid"
    [changed-package]="invalid or corrupted package"
  )
fi

expect() { # package, version, what it is for
  local found
  found=$(version "$1")
  [ "$found" = "$2" ] || { echo "FAILED: $3: $1 is $found, not $2" >&2; exit 1; }
  # On a line of its own, whatever a program left unfinished.
  printf '\nok: %s (%s %s)\n' "$3" "$1" "$found"
}

commands=$(block "$kind")
[ -n "$commands" ] || { echo "no commands for $kind on the page" >&2; exit 1; }
if [ "$kind" = pacman ]; then
  # The only change: no question is answered here.
  commands=${commands/pacman -Syu/pacman -Syu --noconfirm}
fi
if [[ "$kind" = @(apt|dnf|zypper) ]] && [ $# -eq 0 ]; then
  # First on a system that is not served: it is told, and nothing is left for its package manager to read.
  printf '%s\n' 'PRETTY_NAME="Nowhere 1"' 'VERSION_CODENAME=nowhere' 'ID=nowhere' 'VERSION_ID=1' >/tmp/os-release
  elsewhere=${commands/"/etc/os-release"/"/tmp/os-release"}
  (set +eu +o pipefail; unset UBUNTU_CODENAME; eval "$elsewhere") 2>&1 | tee /tmp/told
  for file in /etc/apt/sources.list.d/drsprojects.sources /etc/yum.repos.d/drsprojects.repo \
    /etc/zypp/repos.d/drsprojects.repo; do
    [ ! -e "$file" ] || { echo "FAILED: $file on a system that is not served" >&2; exit 1; }
  done
  grep -q "Nowhere 1" /tmp/told || { echo "FAILED: a system that is not served is not told" >&2; exit 1; }
  echo "ok: a system that is not served is told"
fi
# As a person pastes them: a command that fails stops the trial, though.
set +u
eval "$commands"
set -u

if [ $# -gt 0 ]; then
  get "$@"
  for package in "$@"; do echo "installed: $package $(version "$package")"; done
  exit 0
fi

get "$package"
expect "$package" 1.0-1 "installed with the commands of the page"
if [ "$kind" = apt ]; then
  # shellcheck disable=SC1091  # Of the distribution the trial runs in.
  . /etc/os-release
  get trial-each
  expect trial-each "1.0-1~$ID$VERSION_ID" "the package made for this distribution"
elif [ "$kind" = dnf ]; then
  # shellcheck disable=SC1091  # Of the distribution the trial runs in.
  . /etc/os-release
  get trial-each
  expect trial-each "1.0-1.fc$VERSION_ID" "the package made for this distribution"
elif [ "$kind" = zypper ]; then
  # shellcheck disable=SC1091  # Of the distribution the trial runs in.
  . /etc/os-release
  ending=tumbleweed
  [ "$ID" != opensuse-leap ] || ending="leap$VERSION_ID"
  get trial-each
  expect trial-each "1.0-1.$ending" "the package made for this distribution"
fi

serve new
refresh 2>&1 | tee /tmp/told
if [ "$kind" = apt ]; then
  # apt asks for a list by its sum first, and passes over it ("Ign") when it is not there.
  ! grep -E '^Ign:.*localhost' /tmp/told || { echo "FAILED: a list is not there by its sum" >&2; exit 1; }
  echo "ok: the lists are there by their sum"
  apt-get upgrade -y
elif [ "$kind" = dnf ]; then
  # Not the rest of the system, which takes long and is not ours.
  dnf upgrade -y 'trial-*'
elif [ "$kind" = zypper ]; then
  zypper update --no-recommends 'trial-*'
elif [ "$kind" = flatpak ]; then
  flatpak update --user -y --noninteractive --no-deps
else
  pacman -Su --noconfirm
fi
expect "$package" 2.0-1 "brought up to date with the system"

# From here on version 3.0 is given out in ways that must not be believed.
for wrong in other-key no-signature changed-list changed-package; do
  serve "$wrong"
  { refresh || true; get "$package" || true; } </dev/null 2>&1 | tee /tmp/told
  expect "$package" 2.0-1 "refused: $wrong"
  grep -qE "${reason[$wrong]}" /tmp/told || { echo "FAILED: $wrong: refused for another reason" >&2; exit 1; }
done

# And in the right one, to be sure that it was for that.
serve last
refresh
get "$package"
expect "$package" 3.0-1 "taken once it is right"

if [ "$kind" = apt ]; then
  eval "$(block apt-remove)"
  [[ "$(apt-cache policy trial-everywhere)" != *localhost* ]] || { echo "FAILED: still there" >&2; exit 1; }
  echo "ok: removed with the commands of the page"
elif [ "$kind" = dnf ]; then
  eval "$(block dnf-remove)"
  [[ "$(dnf repo list --all)" != *drsprojects* ]] || { echo "FAILED: still there" >&2; exit 1; }
  echo "ok: removed with the commands of the page"
elif [ "$kind" = zypper ]; then
  eval "$(block zypper-remove)"
  [[ "$(zypper repos)" != *drsprojects* ]] || { echo "FAILED: still there" >&2; exit 1; }
  [[ "$(rpmkeys --list)" != *drsprojects* ]] || { echo "FAILED: its key is still there" >&2; exit 1; }
  echo "ok: removed with the commands of the page, its key too"
elif [ "$kind" = flatpak ]; then
  eval "$(block flatpak-remove)"
  [[ "$(flatpak remotes --user)" != *drsprojects* ]] || { echo "FAILED: still there" >&2; exit 1; }
  expect "$package" 3.0-1 "removed with the commands of the page, and what was installed stays"
fi
