#!/usr/bin/env python3
"""What scripts/list.py writes in the folders of a repository."""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LIST = Path(__file__).resolve().parent.parent / "scripts/list.py"


class List(unittest.TestCase):
    """A small site, with a package and its signature."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.site = Path(self.temporary.name)
        (self.site / "arch/x86_64").mkdir(parents=True)
        (self.site / "index.html").write_text("the page of the repository")
        (self.site / "arch/x86_64/app-1.0-1.pkg.tar.zst").write_bytes(b"x" * 1234567)
        (self.site / "arch/x86_64/app-1.0-1.pkg.tar.zst.sig").write_bytes(b"x" * 119)
        (self.site / "arch/x86_64/<b>&+.txt").write_text("")

    def links(self, folder):
        """Where the rows of the page of a folder lead."""
        return re.findall(r'<td><a href="([^"]*)"', (self.site / folder / "index.html").read_text())

    def run_it(self):
        """Runs the script on the site."""
        subprocess.run([sys.executable, LIST, self.site], check=True, capture_output=True)

    def test_every_file_and_folder_is_in_the_page_of_its_folder(self):
        self.run_it()
        self.assertEqual(self.links("arch"), ["../", "x86_64/"])
        self.assertEqual(
            self.links("arch/x86_64"),
            ["../", "%3Cb%3E%26%2B.txt", "app-1.0-1.pkg.tar.zst", "app-1.0-1.pkg.tar.zst.sig"],
        )

    def test_the_repository_of_flatpak_has_one_page_for_its_files_and_none_inside(self):
        (self.site / "flatpak/repo/objects/ab").mkdir(parents=True)
        (self.site / "flatpak/repo/objects/ab/cd.filez").write_text("")
        (self.site / "flatpak/repo/summary").write_text("")
        self.run_it()
        self.assertEqual(self.links("flatpak"), ["../", "repo/"])
        self.assertEqual(self.links("flatpak/repo"), ["../", "summary"])
        self.assertEqual(list((self.site / "flatpak/repo/objects").rglob("index.html")), [])

    def test_sizes_are_readable_and_names_are_not_markup(self):
        self.run_it()
        page = (self.site / "arch/x86_64/index.html").read_text()
        self.assertIn("1.2 MB", page)
        self.assertIn("119 B", page)
        self.assertIn("&lt;b&gt;&amp;+.txt", page)
        self.assertNotIn("<b>&", page)

    def test_the_page_of_the_repository_stays_and_a_second_run_changes_nothing(self):
        self.run_it()
        first = (self.site / "arch/x86_64/index.html").read_text()
        self.run_it()
        self.assertEqual((self.site / "arch/x86_64/index.html").read_text(), first)
        self.assertEqual((self.site / "index.html").read_text(), "the page of the repository")

    def test_a_folder_that_is_not_a_site_is_refused(self):
        ran = subprocess.run([sys.executable, LIST, self.site / "arch"], check=False, capture_output=True)
        self.assertEqual(ran.returncode, 1)
        self.assertFalse((self.site / "arch/x86_64/index.html").exists())


if __name__ == "__main__":
    unittest.main()
