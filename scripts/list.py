#!/usr/bin/env python3
"""Makes the page of each folder of the repository, with what is in it: GitHub Pages shows none.

    scripts/list.py site

It runs last, when the signatures are there too, and sees no key.
"""

import html
import string
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent


def size_of(size):
    """A size, as a person reads it."""
    for unit in ("B", "kB", "MB"):
        if size < 1000:
            return f"{size:.1f} {unit}" if unit != "B" and size < 100 else f"{size:.0f} {unit}"
        size /= 1000
    return f"{size:.1f} GB"


def row(path):
    """The row of a file, or of a folder."""
    name = path.name + ("/" if path.is_dir() else "")
    size = "" if path.is_dir() else size_of(path.stat().st_size)
    return f'<tr><td><a href="{quote(name)}">{html.escape(name)}</a></td><td class="size">{size}</td></tr>'


def is_ostree(folder):
    """Whether a folder is the repository of Flatpak. Its folders are hundreds, with files named by
    their sum, that nobody looks through: they get no page."""
    return (folder / "objects").is_dir()


def main():
    """Writes index.html in every folder under the first, which has the page of the repository."""
    if len(sys.argv) != 2 or not (Path(sys.argv[1]) / "index.html").is_file():
        sys.exit(__doc__)
    site = Path(sys.argv[1])
    model = string.Template((ROOT / "page/folder.html").read_text(encoding="utf-8"))
    folders = [path for path in site.rglob("*") if path.is_dir() and not any(map(is_ostree, path.parents))]
    for folder in folders:
        inside = sorted(
            (path for path in folder.iterdir() if path.name != "index.html" and not (is_ostree(folder) and path.is_dir())),
            key=lambda p: (p.is_file(), p.name),
        )
        page = model.substitute(
            path=html.escape(f"/{folder.relative_to(site).as_posix()}/"), rows="\n".join(row(path) for path in inside)
        )
        (folder / "index.html").write_text(page, encoding="utf-8")
    print(f"{site}: {len(folders)} folders listed")


if __name__ == "__main__":
    main()
