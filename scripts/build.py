#!/usr/bin/env python3
"""Makes the repository, for apt, dnf, zypper, pacman and Flatpak, and its page, from a folder of packages.

    scripts/build.py packages site [--url http://localhost:8099]

Nothing is signed here: scripts/sign.sh does it, and only that sees the key. It runs on Debian, with
apt-utils (apt-ftparchive), dpkg, createrepo-c, rpm, pacman-package-manager and makepkg (repo-add),
flatpak and ostree: ci/Containerfile.
"""

import argparse
import base64
import hashlib
import html
import json
import re
import shutil
import string
import subprocess
import sys
import tempfile
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from list import size_of

ROOT = Path(__file__).resolve().parent.parent

# The architectures, by the name each family gives them.
DEBIAN = ["amd64", "arm64"]
RPM = ["x86_64", "aarch64"]
ARCH = ["x86_64", "aarch64"]
FLATPAK = ["x86_64", "aarch64"]

# A version made for one release of a distribution: 1.0-1~debian13.
ENDING = re.compile(r"~((?:debian|ubuntu)[0-9.]+)$")


def run(*args, **more):
    """Runs a program and gives back its output; its failure is ours, in its own words."""
    ran = subprocess.run(args, capture_output=True, text=True, check=False, **more)
    if ran.returncode != 0:
        sys.exit(f"{' '.join(args)}: {(ran.stderr or ran.stdout).strip()}")
    return ran.stdout


def fields(paragraph):
    """The fields of a paragraph of control data that take one line."""
    return dict(re.findall(r"^([A-Za-z0-9-]+): *(.*)$", paragraph, re.MULTILINE))


def suites_of(version, suites):
    """The suites a package goes to, by how its version ends."""
    found = ENDING.search(version)
    if not found:
        return list(suites)
    return [codename for codename, suite in suites.items() if suite["ending"] == found[1]]


def build_apt(debs, config, url, site):
    """The repository for apt: every package once in pool/, and the lists of each suite."""
    apt = site / "apt"
    pool = apt / "pool"
    pool.mkdir(parents=True)
    for deb in debs:
        shutil.copy2(deb, pool)
    paragraphs = [p + "\n" for p in run("apt-ftparchive", "packages", "pool", cwd=apt).split("\n\n") if p.strip()]
    if len(paragraphs) != len(debs):
        sys.exit("apt-ftparchive did not read every package")
    served = set()
    for codename, suite in config["suites"].items():
        dist = apt / "dists" / codename
        for architecture in DEBIAN:
            index = dist / "main" / f"binary-{architecture}" / "Packages"
            index.parent.mkdir(parents=True)
            mine = []
            for paragraph in paragraphs:
                package = fields(paragraph)
                if package["Architecture"] in (architecture, "all") and codename in suites_of(
                    package["Version"], config["suites"]
                ):
                    mine.append(paragraph.strip("\n") + "\n")
                    served.add(package["Filename"])
            index.write_text("\n".join(mine), encoding="utf-8")
            run("gzip", "--keep", "--no-name", "-9", "Packages", cwd=index.parent)
            # By their sum too: lists that change while a computer reads them do not mix. apt asks by
            # the strongest sum of Release, which is SHA512.
            for file in (index, index.with_suffix(".gz")):
                for kind in ("SHA256", "SHA512"):
                    copies = index.parent / "by-hash" / kind
                    copies.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(file, copies / hashlib.new(kind, file.read_bytes()).hexdigest())
        about = {
            "Origin": config["name"],
            "Label": config["name"],
            "Suite": codename,
            "Codename": codename,
            "Architectures": " ".join(DEBIAN),
            "Components": "main",
            "Description": f"Applications of {config['name']} for {suite['name']}",
            "Acquire-By-Hash": "yes",
        }
        options = [word for key, value in about.items() for word in ("-o", f"APT::FTPArchive::Release::{key}={value}")]
        # Made outside of the folder it describes, or it would list itself.
        release = run("apt-ftparchive", *options, "release", str(dist))
        (dist / "Release").write_text(release, encoding="utf-8")
        (apt / f"{codename}.sources").write_text(
            f"Types: deb\nURIs: {url}/apt\nSuites: {codename}\nComponents: main\n"
            f"Signed-By: /etc/apt/keyrings/{config['name']}.gpg\n",
            encoding="utf-8",
        )
    if left := {fields(p)["Filename"] for p in paragraphs} - served:
        sys.exit(f"for no suite of repository.toml: {', '.join(sorted(left))}")
    return [fields(p) for p in paragraphs]


def rpm_systems(config):
    """The releases of Fedora and openSUSE served, by how the release of a package made for one ends:
    the name of each, and its folder."""
    systems = {f"fc{release}": (f"Fedora {release}", f"fedora/{release}") for release in config["fedora"]}
    for release in config["opensuse"]:
        name = "Tumbleweed" if release == "tumbleweed" else f"Leap {release.removeprefix('leap')}"
        systems[release] = (f"openSUSE {name}", f"opensuse/{release}")
    return systems


def systems_of(release, systems):
    """Those a package goes to, by how its own release ends."""
    found = re.search(r"\.(fc[0-9]+|leap[0-9.]+|tumbleweed)$", release)
    return [ending for ending in systems if not found or ending == found[1]]


def build_rpm(rpms, config, url, site):
    """The repository for dnf and zypper: every package once in pool/, and the lists of each release of
    Fedora and openSUSE."""
    pool = site / "rpm" / "pool"
    pool.mkdir(parents=True)
    systems = rpm_systems(config)
    packages = []
    for rpm in rpms:
        shutil.copy2(rpm, pool)
        told = run("rpm", "-qp", "--nosignature", "--queryformat", "%{RELEASE} %{ARCH}", str(rpm)).split()
        packages.append({"file": rpm.name, "systems": systems_of(told[0], systems), "architecture": told[1]})
    if left := [p["file"] for p in packages if not p["systems"] or p["architecture"] not in (*RPM, "noarch")]:
        sys.exit(f"for no release of Fedora or openSUSE of repository.toml: {', '.join(left)}")
    for ending, (_, path) in systems.items():
        for architecture in RPM:
            folder = site / "rpm" / path / architecture
            folder.mkdir(parents=True)
            mine = [
                p["file"]
                for p in packages
                if ending in p["systems"] and p["architecture"] in (architecture, "noarch")
            ]
            # The packages are not beside their list: it says where they are, to dnf with an address,
            # which zypper does not read, and to zypper with the way there from the list.
            where = ("--baseurl", f"{url}/rpm/pool/") if path.startswith("fedora/") else ("--location-prefix", "../../../pool/")
            with tempfile.NamedTemporaryFile("w", encoding="utf-8") as names:
                names.write("".join(f"{name}\n" for name in mine))
                names.flush()
                run(
                    "createrepo_c", "--quiet", "--general-compress-type", "gz", "--pkglist", names.name,
                    *where, "--outputdir", str(folder), str(pool),
                )
        (site / "rpm" / f"{path}.repo").write_text(settings_of(path, config, url), encoding="utf-8")
    return packages


def settings_of(path, config, url):
    """The settings of the repository for a release of Fedora or openSUSE.

    The packages are as their application published them, with no signature of ours: it is on the list,
    which has their sums, as for apt. The key is the one the computer has, not the one of the site, or
    who changes the site could give out theirs. The release is left to the computer to tell, so that
    they stay right when it goes to the next."""
    name = config["name"]
    if path.startswith("fedora/"):
        # A repository that cannot be reached does not stop the updates of the system.
        return (
            f"[{name}]\nname={name}\nbaseurl={url}/rpm/fedora/$releasever/$basearch\n"
            f"enabled=1\nrepo_gpgcheck=1\ngpgcheck=0\ngpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-{name}\n"
            "skip_if_unavailable=1\n"
        )
    # Tumbleweed has no releases: the one it tells is the day. With gpgcheck, zypper lets a package in
    # by the signature of its list.
    folder = path if path.endswith("/tumbleweed") else "opensuse/leap$releasever"
    return (
        f"[{name}]\nname={name}\nbaseurl={url}/rpm/{folder}/$basearch\n"
        "enabled=1\nautorefresh=1\ngpgcheck=1\nrepo_gpgcheck=1\n"
    )


def build_arch(packages, config, site):
    """The repository for pacman: a folder for each architecture, with its packages and their list."""
    names = set()
    for architecture in ARCH:
        folder = site / "arch" / architecture
        folder.mkdir(parents=True)
        mine = [p for p in packages if p.name.endswith((f"-{architecture}.pkg.tar.zst", "-any.pkg.tar.zst"))]
        for package in mine:
            shutil.copy2(package, folder)
            names.add(package.name)
        if not mine:
            # pacman asks for the list of its architecture: one that is empty is still an answer.
            run("bsdtar", "-czf", f"{config['name']}.db.tar.gz", "-T", "/dev/null", cwd=folder)
            run("bsdtar", "-czf", f"{config['name']}.files.tar.gz", "-T", "/dev/null", cwd=folder)
        else:
            run("repo-add", "--quiet", f"{config['name']}.db.tar.gz", *sorted(p.name for p in mine), cwd=folder)
        for kind in ("db", "files"):
            # repo-add makes links, which GitHub Pages does not serve.
            link = folder / f"{config['name']}.{kind}"
            link.unlink(missing_ok=True)
            (folder / f"{config['name']}.{kind}.tar.gz").rename(link)
    if left := {p.name for p in packages} - names:
        sys.exit(f"for no architecture served: {', '.join(sorted(left))}")


def build_flatpak(bundles, apps, config, url, key, site):
    """The repository for Flatpak, one for every distribution: the applications in it, with the file
    that installs each. With no bundle there is none."""
    if not bundles:
        return []
    folder = site / "flatpak"
    repo = folder / "repo"
    folder.mkdir()
    run("ostree", "init", "--mode=archive-z2", f"--repo={repo}")
    public = base64.b64encode(key.read_bytes()).decode()
    (folder / f"{config['name']}.flatpakrepo").write_text(
        f"[Flatpak Repo]\nTitle={config['name']}\nUrl={url}/flatpak/repo/\nHomepage={url}/\nGPGKey={public}\n",
        encoding="utf-8",
    )
    packages = []
    known = set()
    for bundle in bundles:
        run("flatpak", "build-import-bundle", "--no-update-summary", str(repo), str(bundle))
        refs = set(run("ostree", f"--repo={repo}", "refs").split())
        new = refs - known
        known = refs
        if len(new) != 1:
            sys.exit(f"{bundle.name}: not one application that no other bundle has")
        kind, name, architecture, branch = new.pop().split("/")
        if kind != "app" or architecture not in FLATPAK:
            sys.exit(f"{bundle.name}: {kind} {name} for {architecture}, which is not served")
        app = next(app for app in apps if bundle.name in app["files"])
        ref = folder / f"{name}.flatpakref"
        # The runtime an application needs is of Flathub: this tells Flatpak to propose it.
        ref.write_text(
            f"[Flatpak Ref]\nName={name}\nBranch={branch}\nTitle={app['name']}\nUrl={url}/flatpak/repo/\n"
            f"SuggestRemoteName={config['name']}\nHomepage={app['page']}\n"
            "RuntimeRepo=https://dl.flathub.org/repo/flathub.flatpakrepo\nIsRuntime=false\n"
            f"GPGKey={public}\n",
            encoding="utf-8",
        )
        packages.append({"file": bundle.name, "name": name, "architecture": architecture, "size": bundle.stat().st_size})
    return packages


def files_of(app, debian, rpms, flatpaks, config, site):
    """The packages of an application: for which systems, architecture, where each is and its size."""
    for systems, architecture, path in packages_of(app, debian, rpms, config):
        yield systems, architecture, path, (site / path).stat().st_size
    for package in flatpaks:
        if package["file"] in app["files"]:
            yield ["Flatpak"], package["architecture"], f"flatpak/{package['name']}.flatpakref", package["size"]


def packages_of(app, debian, rpms, config):
    """Those that are in the site as files, for apt, dnf, zypper and pacman."""
    systems = rpm_systems(config)
    for package in debian:
        if Path(package["Filename"]).name in app["files"]:
            suites = [config["suites"][codename]["name"] for codename in suites_of(package["Version"], config["suites"])]
            yield suites, package["Architecture"], f"apt/{package['Filename']}"
    for package in rpms:
        if package["file"] in app["files"]:
            yield [systems[ending][0] for ending in package["systems"]], package["architecture"], f"rpm/pool/{package['file']}"
    for name in app["files"]:
        if name.endswith(".pkg.tar.zst"):
            architecture = name.removesuffix(".pkg.tar.zst").rpartition("-")[2]
            yield ["Arch Linux"], architecture, f"arch/{ARCH[0] if architecture == 'any' else architecture}/{name}"


# The blocks of the page an application has its files in, by the first word of the systems they are for.
FAMILIES = {
    "Debian": "Debian, Ubuntu", "Ubuntu": "Debian, Ubuntu", "Fedora": "Fedora", "openSUSE": "openSUSE",
    "Arch": "Arch Linux", "Flatpak": "Flatpak",
}


def families_of(files):
    """The files of an application by family of systems: one for two families is in both."""
    families = {}
    for systems, *file in files:
        mine = {}
        for system in systems:
            mine.setdefault(FAMILIES[system.split()[0]], []).append(system)
        for family, names in mine.items():
            families.setdefault(family, []).append((names, *file))
    return families


def package_block(app, files):
    """An application on the page: a closed block, with one in it for each family of systems."""
    escape = html.escape
    blocks = []
    for family, mine in families_of(files).items():
        # Which of them, without the name of the family over again.
        systems = list(dict.fromkeys(system for names, *_ in mine for system in names))
        which = ", ".join(system.removeprefix(family).strip() for system in systems if system != family)
        rows = "\n".join(
            f'<tr><td>{escape(", ".join(names))}</td><td>{escape(architecture)}</td>'
            f'<td class="file"><a href="{escape(quote(path))}">{escape(Path(path).name)}</a></td>'
            f'<td class="size">{size_of(size)}</td></tr>'
            for names, architecture, path, size in mine
        )
        blocks.append(
            f'<details>\n<summary><h4>{escape(family)}</h4> <span>{escape(which)}</span></summary>\n'
            '<table>\n<thead><tr><th scope="col">For</th><th scope="col">Architecture</th><th scope="col">File</th>'
            f'<th scope="col" class="size">Size</th></tr></thead>\n<tbody>\n{rows}\n</tbody>\n</table>\n</details>'
        )
    inside = "\n".join(blocks)
    return (
        f'<details class="package">\n<summary><h3>{escape(app["name"])}</h3> <b>{escape(app["version"])}</b> '
        f'<span>{escape(app["summary"])}</span></summary>\n'
        f'<p><a href="{escape(app["page"])}">What {escape(app["name"])} does</a></p>\n{inside}\n</details>'
    )


def build_page(apps, debian, rpms, flatpaks, config, url, key, site):
    """The page, with what there is and how to use it."""
    escape = html.escape
    packages = [package_block(app, files_of(app, debian, rpms, flatpaks, config, site)) for app in apps]
    model = (ROOT / "page/index.html").read_text(encoding="utf-8")
    # What is between these two is there only with something for Flatpak.
    model = re.sub(r"<!-- flatpak -->(.*?)<!-- end -->", r"\1" if flatpaks else "", model, flags=re.DOTALL)
    page = string.Template(model).substitute(
        name=config["name"],
        url=url,
        fingerprint=fingerprint(key),
        apps="\n".join(packages) or "<p>Nothing yet.</p>",
        debian=", ".join(suite["name"] for suite in config["suites"].values()),
        fedora=", ".join(name for name, path in rpm_systems(config).values() if path.startswith("fedora/")),
        opensuse=", ".join(name for name, path in rpm_systems(config).values() if path.startswith("opensuse/")),
        updated=f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
        example=escape(apps[0]["name"]) if apps else "NAME",
        flatpak=escape(flatpaks[0]["name"]) if flatpaks else "NAME",
    )
    (site / "index.html").write_text(page, encoding="utf-8")
    shutil.copy2(ROOT / "page/style.css", site)


def fingerprint(key):
    """The fingerprint of a public key."""
    told = run("gpg", "--batch", "--with-colons", "--show-keys", str(key))
    return re.search(r"^fpr:+([0-9A-F]{40}):", told, re.MULTILINE)[1]


def main():
    """Makes the folder of the site, which is emptied first."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("packages", type=Path)
    parser.add_argument("site", type=Path)
    parser.add_argument("--url", help="another address than that of repository.toml")
    parser.add_argument("--key", type=Path, default=ROOT / "keys/drsprojects.asc", help="another public key than that of keys/")
    args = parser.parse_args()
    config = tomllib.loads((ROOT / "repository.toml").read_text(encoding="utf-8"))
    url = (args.url or config["url"]).rstrip("/")
    if args.site.exists():
        if not (args.site / "index.html").exists() and any(args.site.iterdir()):
            sys.exit(f"{args.site} is not a folder of this script")
        shutil.rmtree(args.site)
    args.site.mkdir(parents=True)

    apps = json.loads((args.packages / "apps.json").read_text(encoding="utf-8"))
    debian = build_apt(sorted(args.packages.glob("*.deb")), config, url, args.site)
    rpms = build_rpm(sorted(args.packages.glob("*.rpm")), config, url, args.site)
    build_arch(sorted(args.packages.glob("*.pkg.tar.zst")), config, args.site)
    shutil.copy2(args.key, args.site / f"{config['name']}.asc")
    public = args.site / f"{config['name']}.gpg"
    run("gpg", "--batch", "--yes", "--dearmor", "--output", str(public), str(args.key))
    flatpaks = build_flatpak(sorted(args.packages.glob("*.flatpak")), apps, config, url, public, args.site)
    build_page(apps, debian, rpms, flatpaks, config, url, args.key, args.site)
    # GitHub Pages would pass the files through its own generator of sites.
    (args.site / ".nojekyll").touch()
    print(f"{args.site}: {len(list(args.packages.glob('*.deb')))} packages for apt, "
          f"{len(rpms)} for dnf and zypper, {len(list(args.packages.glob('*.pkg.tar.zst')))} for pacman, "
          f"{len(flatpaks)} for Flatpak")


if __name__ == "__main__":
    main()
