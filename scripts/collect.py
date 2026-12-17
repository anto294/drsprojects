#!/usr/bin/env python3
"""Downloads the packages of the latest release of each application of repository.toml.

    scripts/collect.py packages

Each file is checked before it is kept: its SHA-256 against the one GitHub has for it and, where the
application signs the provenance of its builds, that provenance too. One file that does not pass
stops everything: what comes after signs whatever is in the folder.

Needs the GitHub CLI, gh. Beside the packages it writes apps.json, which the page is made from.
"""

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# The files of a release that are packages of ours. Of the .rpm, the ones for every distribution and
# the ones for Fedora and openSUSE: name-1.0-1.x86_64.rpm, name-1.0-1.fc45.x86_64.rpm,
# name-1.0-1.leap16.0.x86_64.rpm, name-1.0-1.tumbleweed.x86_64.rpm. Those for Flatpak are bundles:
# name-x86_64.flatpak.
PACKAGE = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._+-]*(\.deb|\.pkg\.tar\.zst"
    r"|-[0-9]+(\.fc[0-9]+|\.leap[0-9]+\.[0-9]+|\.tumbleweed)?\.(x86_64|aarch64|noarch)\.rpm"
    r"|-(x86_64|aarch64)\.flatpak)"
)


def gh(*args, may_lack=False):
    """Runs gh and gives back its output. Its failure stops everything, but for something GitHub does
    not have where the caller says that it may not: then the answer is None. A package with no
    provenance is told in the same way, and must not pass for that."""
    ran = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if ran.returncode == 0:
        return ran.stdout
    if may_lack and "HTTP 404" in ran.stderr:
        return None
    sys.exit(f"gh {' '.join(args)}: {ran.stderr.strip()}")


def sha256(path):
    """The SHA-256 of a file."""
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def collect(app, folder):
    """Downloads the packages of an application; what the page says of it, or None with no release."""
    repository = app["repository"]
    answer = gh("api", f"repos/{repository}/releases/latest", may_lack=True)
    if answer is None:
        print(f"{repository}: no release yet")
        return None
    release = json.loads(answer)
    tag = release["tag_name"]
    packages = [asset for asset in release["assets"] if PACKAGE.fullmatch(asset["name"])]
    if not packages:
        sys.exit(f"{repository} {tag}: no packages in the release")
    for asset in packages:
        path = folder / asset["name"]
        if path.exists():
            sys.exit(f"{asset['name']}: two applications have a file of this name")
        gh("release", "download", tag, "--repo", repository, "--dir", str(folder), "--pattern", asset["name"])
        if asset.get("digest") != f"sha256:{sha256(path)}":
            sys.exit(f"{asset['name']}: not the file GitHub has, or one it gives no SHA-256 for")
        if app["provenance"]:
            # Built by a workflow of that repository, from that tag.
            gh("attestation", "verify", str(path), "--repo", repository, "--source-ref", f"refs/tags/{tag}")
    print(f"{repository} {tag}: {len(packages)} packages")
    return {
        "name": repository.split("/")[1],
        "version": tag.removeprefix("v"),
        "summary": app["summary"],
        "page": app.get("page", f"https://github.com/{repository}"),
        "files": [asset["name"] for asset in packages],
    }


def main():
    """Fills the folder, which is emptied first."""
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    folder = Path(sys.argv[1])
    if folder.exists():
        if not (folder / "apps.json").exists() and any(folder.iterdir()):
            sys.exit(f"{folder} is not a folder of this script")
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    (folder / "apps.json").write_text("[]\n", encoding="utf-8")
    config = tomllib.loads((ROOT / "repository.toml").read_text(encoding="utf-8"))
    apps = [told for app in config["app"] if (told := collect(app, folder))]
    (folder / "apps.json").write_text(json.dumps(apps, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
