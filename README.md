# drsprojects

One package repository for the applications of [DRSProjects](https://drsprojects.app): add it once, and `apt`, `dnf`, `zypper`, `pacman` or `flatpak` installs them and keeps them up to date with the rest of the system.

It serves Debian 13, Ubuntu 24.04 and 26.04 (amd64 and arm64), Fedora 44 and 45, openSUSE Leap 16.0 and 16.1 and Tumbleweed (x86_64 and aarch64), and Arch Linux (x86_64, and aarch64 where an application has it); and any distribution with Flatpak (x86_64 and aarch64), for the applications that have one. The commands to add it are on its page, which is made with the repository: [page/index.html](page/index.html) is its model.

## How it works

Nothing is built here. Each application builds its packages in its own repository and attaches them to a release; this one collects them, makes the lists `apt`, `dnf`, `zypper`, `pacman` and `flatpak` read, signs, and publishes the whole as a static site on GitHub Pages.

1. `scripts/collect.py` downloads the packages of the latest release of each application in `repository.toml`, and checks each: its SHA-256 and, where the application signs the provenance of its builds, that provenance.
2. `scripts/build.py` makes the repositories and the page. It sees no key.
3. `scripts/sign.sh` signs, and checks every signature with the public key.
4. `scripts/list.py` makes the page of each folder, so that the files can be looked through.

There is no state: the site is made again, whole, from the releases. Only the latest version of each application is served.

## Adding an application

1. Its repository publishes a release (not a draft, nor a pre-release) with packages attached:
   - `.deb`, for Debian and Ubuntu. One that goes to every release of them has a plain version, `1.2.0-1`; one built for a single release ends with its name: `1.2.0-1~debian13`, `1.2.0-1~ubuntu24.04`, `1.2.0-1~ubuntu26.04`. Without a package for a distribution, the application is not offered there.
   - `.rpm`, for Fedora and openSUSE, named `name-version-release.architecture.rpm`. One that goes to every release of both has a plain release, `1.2.0-1`; one built for a single release ends with it: `1.2.0-1.fc45`, `1.2.0-1.leap16.0`, `1.2.0-1.tumbleweed`. Those of other distributions, as `1.2.0-1.el10`, are left out.
   - `.pkg.tar.zst`, for Arch Linux, named `name-version-release-architecture.pkg.tar.zst` as `makepkg` does.
   - `.flatpak`, for Flatpak, named `name-x86_64.flatpak` and `name-aarch64.flatpak`: what `flatpak build-bundle` makes. Its runtime is of Flathub.
2. It gets an `[[app]]` in `repository.toml`:

   ```toml
   [[app]]
   repository = "anto294/name"
   summary = "One line for the page"
   page = "https://drsprojects.app/name/"
   provenance = true
   ```

   `page` is where its name leads on the page: without it, to its repository.

`provenance = true` wants a step with `actions/attest-build-provenance` in the workflow that builds the packages, as in those of ups-gui and quickrest. It is what makes sure that a package was built by that repository from that tag; without it, who could change the files of a release would have them signed here.

A new version of an application needs nothing: it is published at the next run, once a day, or at once with `gh workflow run publish.yml`.

## The key

`scripts/make-key.sh ~/drsprojects-key` makes it, once. The whole key stays off line with its owner; GitHub has only the signing part, in the secrets `SIGNING_KEY` and `SIGNING_PASSPHRASE` of the environment `signing`. The public key is in `keys/`.

It does not expire, since there would be no way to bring another to the computers that use the repository. If the signing part is stolen: take it out of GitHub, and have a new one made from the whole key.

What it signs is the lists, which have the sum of every package, and for `pacman` and `flatpak` the packages too. The packages for `apt`, `dnf` and `zypper` are as their application published them.

## A new release of a distribution

It goes in `repository.toml`, and its image in `ci/trial.sh`. A package built for a release that is not there stops everything, so that it is not forgotten: lhwmon is built for the latest Fedora, and its first version after a new Fedora asks for this.

## Publishing it the first time

1. Choose the address, `url` in `repository.toml`. It is written in the settings of every computer that uses the repository, so it is better one that can move to another host: a name of a domain of one's own.
2. Make the key, and commit `keys/drsprojects.asc`.
3. On GitHub: Pages from GitHub Actions, with that address; the environment `signing`, for `main` only, with the two secrets.
4. `gh workflow run publish.yml`.

## Trying it

With podman or docker, and python3:

```sh
ci/test_collect.py                            # what is let in and what is not
ci/test_list.py                               # the pages of the folders
ci/trial.sh                                   # small packages made there: install, update, what must be refused
scripts/collect.py packages                   # needs gh
ci/trial.sh packages quickrest                # the true packages, installed on each distribution
```

The trials make a key for the occasion, serve the repository on this computer, and use it from clean containers with the commands of the page, as they are written there. The one with small packages also gives out a repository signed by someone else, one with no signature, one with its lists changed and one with its packages changed: each must be refused.

## License

[GPL-3.0-or-later](LICENSE). Each application has its own.
