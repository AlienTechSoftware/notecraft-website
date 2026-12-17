"""The Welcome notebook ships one folder per interface language in both editions. bundle_demo.py, its
test and web.diff each state that count, because they run where the folders cannot be counted. This
test keeps each stated number equal to the folders in the pinned desktop's docs/demo/DemoNotebook.
It is the website half of the desktop's `cargo xtask` language-count gate (xtask/src/language_count.rs),
which covered these three files before they moved here.
"""

from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent

# Each file that states the count, and the text it must contain; {n} is the number of languages.
SITES = {
    "bundle_demo.py": ["len(language_folders) != {n}:", 'expected {n}"'],
    "test_bundle_demo.py": ["len(languages), {n},"],
    "web.diff": ["languages.len() != {n} {", 'expected {n}"'],
}


def languages(notebook: Path) -> list[str]:
    editions = []
    for edition in ("html", "cmgfm"):
        folders = sorted(p.name for p in (notebook / edition).iterdir() if p.is_dir() and re.fullmatch(r"(?:1\d|2\d)-[a-z]{2}", p.name))
        editions.append(folders)
    if editions[0] != editions[1]:
        raise AssertionError(f"html and cmgfm hold different language folders: {editions}")
    return editions[0]


class LanguageCount(unittest.TestCase):
    def test_every_stated_count_matches_the_pinned_notebook(self) -> None:
        desktop = Path(os.environ.get("NOTECRAFT_DESKTOP") or HERE.parents[1] / ".build" / "desktop")
        notebook = desktop / "docs" / "demo" / "DemoNotebook"
        if not notebook.is_dir():
            self.skipTest(f"no desktop checkout at {desktop}: run scripts/build.py first")
        n = len(languages(notebook))
        for name, needles in SITES.items():
            text = (HERE / name).read_text(encoding="utf-8")
            for needle in needles:
                with self.subTest(file=name, needle=needle):
                    self.assertIn(needle.replace("{n}", str(n)), text, f"{name} must state {n} languages")


if __name__ == "__main__":
    unittest.main()
