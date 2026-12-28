"""Every episode has one clean URL, and the addresses it used to have redirect there.

The site is built once. The build is skipped when Hugo or the theme submodule is missing.
"""
import collections
import re
import shutil
import subprocess
import tempfile
import unicodedata
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, unquote

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://pointerpodcast.it/"

# Old address -> the only address of the episode.
MOVED = {
    "p/pointer102-read-it-l\u0336a\u0336t\u0336e\u0336r\u0336-never/": "p/pointer102-read-it-later-never/",
    "p/pointer166-pointersummer-\ufe0f/": "p/pointer166-pointersummer/",
    "p/pointer168-scrivere-un-libro-scientifico-con-manenti/":
        "p/pointer168-scrivere-un-libro-scientifico-con-riccardo-manenti/",
}

# Feed guids published before the pages moved. Podcast apps would download an episode again
# if its guid changed.
GUIDS = {
    "pointer102.mp3": BASE + "p/pointer102-read-it-l%CC%B6a%CC%B6t%CC%B6e%CC%B6r%CC%B6-never/",
    "pointer166.mp3": BASE + "p/pointer166-pointersummer-%EF%B8%8F/",
    "pointer168.mp3": BASE + "p/pointer168-scrivere-un-libro-scientifico-con-riccardo-manenti/",
}

# Second copies kept in static/ that are removed by a separate change. Do not add to this list.
OLD_COPIES = {
    "p/pointer217-hai-un-amico-in-me/",
    "p/pointer224-advent-of-code-grandmaster-con-andrea-manzini/",
    "p/pointer288/",
    "p/pointer299-bis-fable-\u00e8-tornato/",
    "p/pointer313-classi-di-complessit\u00e0/",
}

EPISODE_RE = re.compile(r"p/pointer\[?(\d+)(-bis)?(?!\d)", re.I)


def odd_slugs(paths):
    """Paths with combining marks or invisible characters. Accented letters are fine."""
    return sorted(p for p in paths
                  if any(unicodedata.category(c)[0] in "MC" for c in unicodedata.normalize("NFC", p)))


def shared_numbers(paths):
    """{episode number: pages} for the numbers that more than one page has."""
    pages = collections.defaultdict(list)
    for path in paths:
        found = EPISODE_RE.match(path)
        if found:
            pages[found.group(1) + (found.group(2) or "").lower()].append(path)
    return {number: sorted(found) for number, found in pages.items() if len(found) > 1}


class Rules(unittest.TestCase):
    def test_combining_characters_are_odd(self):
        self.assertEqual(odd_slugs(["p/pointer1-l\u0336a/"]), ["p/pointer1-l\u0336a/"])
        self.assertEqual(odd_slugs(["p/pointer1-sole-\ufe0f/"]), ["p/pointer1-sole-\ufe0f/"])
        self.assertEqual(odd_slugs(["p/pointer1-a\u200bb/"]), ["p/pointer1-a\u200bb/"])

    def test_accents_are_not_odd(self):
        self.assertEqual(odd_slugs(["p/pointer1-citt\u00e0/", "p/pointer2-citta\u0300/"]), [])

    def test_two_pages_for_one_number(self):
        self.assertEqual(shared_numbers(["p/pointer1-a/", "p/pointer1-b/", "p/pointer10-c/"]),
                         {"1": ["p/pointer1-a/", "p/pointer1-b/"]})

    def test_a_bis_episode_has_its_own_number(self):
        self.assertEqual(shared_numbers(["p/pointer2-a/", "p/pointer2-bis-b/"]), {})


class BuiltSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("hugo"):
            raise unittest.SkipTest("hugo is not installed")
        if not (ROOT / "themes" / "hugo-theme-stack-podcast" / "layouts").is_dir():
            raise unittest.SkipTest("the theme submodule is not checked out")
        tmp = tempfile.TemporaryDirectory(prefix="site-urls-")
        cls.addClassCleanup(tmp.cleanup)
        cls.site = Path(tmp.name, "site")
        subprocess.run(["hugo", "--source", str(ROOT), "--destination", str(cls.site),
                        "--cacheDir", str(Path(tmp.name, "cache"))], check=True, capture_output=True)
        sitemap = (cls.site / "sitemap.xml").read_text(encoding="utf-8")
        cls.listed = [unquote(u)[len(BASE):] for u in re.findall(r"<loc>(.*?)</loc>", sitemap)]
        # Every address under p/ that returns a page: redirects have no <body>.
        cls.pages = []
        for index in cls.site.glob("p/**/index.html"):
            if "<body" in index.read_text(encoding="utf-8", errors="replace"):
                cls.pages.append(index.parent.relative_to(cls.site).as_posix() + "/")

    def test_no_slug_has_combining_or_invisible_characters(self):
        self.assertEqual(odd_slugs(self.pages + self.listed), [])

    def test_no_two_pages_for_one_episode(self):
        pages = {unicodedata.normalize("NFC", p) for p in self.pages + self.listed}
        self.assertEqual(shared_numbers(pages - OLD_COPIES), {})

    def test_moved_episodes_have_one_page_in_the_sitemap(self):
        for new in MOVED.values():
            self.assertIn(new, self.pages)
            self.assertEqual(self.listed.count(new), 1, new)

    def test_old_addresses_redirect(self):
        for old, new in MOVED.items():
            text = (self.site / old / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("<body", text, old)
            target = re.search(r'http-equiv="?refresh"? content="0; url=([^"]+)"', text)
            self.assertIsNotNone(target, old)
            self.assertEqual(unquote(target.group(1)), BASE + new)
            self.assertNotIn(old, self.listed)

    def test_feed_guids_and_titles_are_unchanged(self):
        items = {item.find("enclosure").get("url").rsplit("/", 1)[1]: item
                 for item in ET.parse(self.site / "index.xml").getroot().findall("channel/item")}
        for audio, guid in GUIDS.items():
            self.assertEqual(items[audio].findtext("guid"), guid)
        self.assertEqual(items["pointer102.mp3"].findtext("title"),
                         "Pointer[102]: Read it l\u0336a\u0336t\u0336e\u0336r\u0336 Never")
        self.assertEqual(items["pointer102.mp3"].findtext("link"),
                         BASE + quote("p/pointer102-read-it-later-never/"))


if __name__ == "__main__":
    unittest.main()
