#!/usr/bin/env python3
"""What scripts/collect.py lets through and what it stops at, with a gh that answers as told."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

COLLECT = Path(__file__).resolve().parent.parent / "scripts/collect.py"

# Stands for the GitHub CLI: its answers are in the file FAKE_GH names.
GH = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
told = json.loads(Path(os.environ["FAKE_GH"]).read_text())
words = sys.argv[1:]
missing = "gh: Not Found (HTTP 404)"
if words[0] == "api":
    sys.exit(print(json.dumps(told["release"])) if told["release"] else missing)
if words[0] == "release":
    Path(words[words.index("--dir") + 1], words[words.index("--pattern") + 1]).write_text("a package")
    sys.exit(0)
sys.exit(0 if told["provenance"] else missing)
"""


class Collect(unittest.TestCase):
    """One application, with one package."""

    def collect(self, provenance=True, wanted=True, digest=None, assets=("app_1.0-1_amd64.deb", "SHA256SUMS"), page=None):
        """Runs the script: how it ended, and the files it left. What it told of the application is in self.told."""
        with tempfile.TemporaryDirectory() as name:
            work = Path(name)
            (work / "scripts").mkdir()
            (work / "scripts/collect.py").write_bytes(COLLECT.read_bytes())
            (work / "repository.toml").write_text(
                f'[[app]]\nrepository = "some/app"\nsummary = "An app"\nprovenance = {str(wanted).lower()}\n'
                + (f'page = "{page}"\n' if page else "")
            )
            (work / "gh").write_text(GH)
            (work / "gh").chmod(0o755)
            digest = digest or "sha256:" + hashlib.sha256(b"a package").hexdigest()
            release = {"tag_name": "v1.0", "assets": [{"name": asset, "digest": digest} for asset in assets]}
            (work / "told").write_text(json.dumps({"release": release if assets else None, "provenance": provenance}))
            ran = subprocess.run(
                [sys.executable, "scripts/collect.py", "packages"],
                cwd=work,
                env={**os.environ, "PATH": f"{work}:{os.environ['PATH']}", "FAKE_GH": str(work / "told")},
                capture_output=True,
                text=True,
                check=False,
            )
            self.told = json.loads((work / "packages/apps.json").read_text())
            return ran.returncode, sorted(path.name for path in (work / "packages").iterdir())

    def test_the_packages_of_a_release_are_taken_and_nothing_else_of_it(self):
        self.assertEqual(self.collect(), (0, ["app_1.0-1_amd64.deb", "apps.json"]))

    def test_the_rpm_packages_of_other_distributions_are_left_out(self):
        ours = [
            "app-1.0-1.fc45.x86_64.rpm", "app-1.0-1.leap16.0.x86_64.rpm", "app-1.0-1.noarch.rpm",
            "app-1.0-1.tumbleweed.aarch64.rpm", "app-1.0-1.x86_64.rpm",
        ]
        others = ["app-1.0-1.el10.x86_64.rpm", "app-1.0-1.mga9.x86_64.rpm", "app-1.0-1.src.rpm"]
        self.assertEqual(self.collect(assets=(*ours, *others)), (0, sorted([*ours, "apps.json"])))

    def test_the_bundles_of_flatpak_are_taken(self):
        ours = ["app-aarch64.flatpak", "app-x86_64.flatpak"]
        self.assertEqual(self.collect(assets=(*ours, "app.flatpakref", "app.flatpak")), (0, sorted([*ours, "apps.json"])))

    def test_the_page_of_an_application_is_the_one_told_or_else_its_repository(self):
        self.collect(page="https://example.org/app/")
        self.assertEqual(self.told[0]["page"], "https://example.org/app/")
        self.collect()
        self.assertEqual(self.told[0]["page"], "https://github.com/some/app")

    def test_an_application_with_no_release_is_passed_over(self):
        self.assertEqual(self.collect(assets=()), (0, ["apps.json"]))

    def test_a_release_with_no_packages_stops_everything(self):
        self.assertEqual(self.collect(assets=("SHA256SUMS",))[0], 1)

    def test_a_package_with_no_provenance_stops_everything_where_one_is_wanted(self):
        # GitHub answers as it does for a release that is not there.
        self.assertEqual(self.collect(provenance=False)[0], 1)
        self.assertEqual(self.collect(provenance=False, wanted=False)[0], 0)

    def test_a_file_that_is_not_the_one_of_github_stops_everything(self):
        self.assertEqual(self.collect(digest="sha256:" + "0" * 64)[0], 1)


if __name__ == "__main__":
    unittest.main()
