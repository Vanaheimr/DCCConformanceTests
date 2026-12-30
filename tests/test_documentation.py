"""Keep the suite guide navigable after files or headings move."""
import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit


def anchors(markdown):
    for heading in re.findall(r"^#{1,6} (.+)$", markdown, re.MULTILINE):
        yield re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-")


class DocumentationTests(unittest.TestCase):
    def test_local_links_and_headings(self):
        pages = [Path("README.md"), Path("AGENTS.md"), Path("schematron/INVENTORY.md"),
                 Path("vectors/golden/README.md"), *Path("docs").rglob("*.md")]
        for page in pages:
            for href in re.findall(r"\]\(([^)]+)\)", page.read_text("utf8")):
                url = urlsplit(href)
                if url.scheme or url.netloc:
                    continue
                with self.subTest(page=page, link=href):
                    target = page.parent / unquote(url.path) if url.path else page
                    self.assertTrue(target.exists(), target)
                    if url.fragment and target.suffix == ".md":
                        self.assertIn(unquote(url.fragment), set(anchors(target.read_text("utf8"))))
