"""The "Puntate correlate" block at the end of every episode page.

The first class builds made-up episodes to check how the links are chosen. The second reads the
whole site; set SITE_DIR to check an existing build instead of building one.
"""

import os
import shutil
import subprocess
import tempfile
import unicodedata
import unittest
import xml.etree.ElementTree as ET
from urllib.parse import unquote, urlsplit

from test_episode_pages import ROOT, Tree, build, write

GUESTS = {2: "ada", 12: "ada", 3: "", 13: ""}
TAGS = {2: "AI", 9: "ai", 7: "grande", 8: "grande", 10: "grande", 11: "grande", 13: "grande",
        14: "grande"}
HIDDEN = 5
# "bis" has no episode number; its date puts it between episodes 6 and 7.
EXPECTED = {
    "1": ["2", "3", "4", "6", "14"],  # no earlier episode, so the newest one is kept
    "2": ["12", "9", "1", "3", "4"],  # guest before tag (any letter case) before neighbours
    "3": ["2", "4", "1", "6", "bis"],  # an empty guest slug matches nothing
    "6": ["bis", "4", "7", "3", "8"],  # the hidden episode 5 is skipped
    "bis": ["6", "7", "8", "4", "9"],
    "7": ["8", "10", "11", "13", "bis"],  # many matches: the last place is the previous episode
    "9": ["2", "8", "10", "7", "11"],
    "13": ["14", "11", "10", "8", "12"],
}


def related(path):
    """[(link, title, date), ...] of the block in a built page, or None without a block."""
    blocks = Tree(path).root.find("aside", "pp-related")
    if not blocks:
        return None
    assert len(blocks) == 1, path
    return [(item.find("a")[0].attrs["href"], item.find("a")[0].text, item.find("time")[0].text)
            for item in blocks[0].find("li")]


def normal(path):
    return unicodedata.normalize("NFC", unquote(path))


def episode(name, number, day, extra=()):
    lines = ["---", f'title: "Pointer[{name}]: prova"', f"date: 2020-01-{day}", "type: episode",
             f"podcast: pointer{name}.mp3", "podcast_bytes: 100", f"artwork: pp{name}.png",
             "duration: 00:45:00", *extra]
    if number:
        lines.append(f"episode: {number}")
    return "\n".join(lines) + "\n---\nNote.\n"


@unittest.skipUnless(shutil.which("hugo"), "hugo is not installed")
class ChoiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        content = os.path.join(cls.tmp.name, "content")
        for number in range(1, 15):
            extra = []
            if number in GUESTS:
                extra.append('guests: [{"%s": "foto.jpg"}]' % GUESTS[number])
            if number in TAGS:
                extra.append('tags: ["%s"]' % TAGS[number])
            if number == HIDDEN:
                extra.append("hidden: true")
            write(os.path.join(content, "post", str(number), "index.md"),
                  episode(number, number, "%02d" % (number * 2), extra))
        write(os.path.join(content, "post", "bis", "index.md"), episode("bis", None, "13"))
        write(os.path.join(content, "post", "news", "index.md"),
              '---\ntitle: "Notizia"\ndate: 2020-01-09\n---\nTesto.\n')
        cls.public = build(cls.tmp.name)
        cls.names = [str(n) for n in range(1, 15)] + ["bis"]

    def page(self, name):
        return os.path.join(self.public, "p", f"pointer{name}-prova", "index.html")

    def linked(self, name):
        return [title.split("[")[1].split("]")[0] for _, title, _ in related(self.page(name))]

    def test_guests_then_tags_then_neighbours(self):
        for name, expected in EXPECTED.items():
            with self.subTest(page=name):
                self.assertEqual(expected, self.linked(name))

    def test_no_self_hidden_or_duplicate_links(self):
        for name in self.names:
            with self.subTest(page=name):
                links = self.linked(name)
                self.assertEqual(5, len(set(links)))
                self.assertEqual(5, len(links))
                self.assertNotIn(name, links)
                self.assertNotIn(str(HIDDEN), links)

    def test_every_visible_episode_is_linked(self):
        linked = {other for name in self.names if name != str(HIDDEN) for other in self.linked(name)}
        self.assertEqual(set(self.names) - {str(HIDDEN)}, linked)

    def test_link_title_and_italian_date(self):
        link, title, date = related(self.page("2"))[0]
        self.assertEqual(("/p/pointer12-prova/", "Pointer[12]: prova", "24 gennaio 2020"),
                         (link, title, date))
        heading = Tree(self.page("2")).root.find("aside", "pp-related")[0].find("h2")
        self.assertEqual(["Puntate correlate"], [h.text for h in heading])

    def test_only_on_episode_pages(self):
        for path in ("index.html", os.path.join("p", "notizia", "index.html")):
            with self.subTest(path=path):
                self.assertIsNone(related(os.path.join(self.public, path)))
        with open(os.path.join(self.public, "index.xml"), encoding="utf-8") as handle:
            self.assertNotIn("Puntate correlate", handle.read())


class WholeSiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        site = os.environ.get("SITE_DIR")
        if not site:
            if not shutil.which("hugo"):
                raise unittest.SkipTest("hugo is not installed")
            tmp = tempfile.mkdtemp(prefix="related-test-")
            cls.addClassCleanup(shutil.rmtree, tmp, ignore_errors=True)
            site = os.path.join(tmp, "site")
            subprocess.run(["hugo", "--source", ROOT, "--destination", site, "--noBuildLock",
                            "--cacheDir", os.path.join(tmp, "cache")],
                           check=True, capture_output=True)
        cls.blocks = {}  # "/p/slug/" -> links of its block, for every episode in the feed
        for item in ET.parse(os.path.join(site, "index.xml")).iter("item"):
            url = normal(urlsplit(item.findtext("link")).path)
            links = related(os.path.join(site, url.lstrip("/"), "index.html")) or []
            cls.blocks[url] = [normal(link) for link, _, _ in links]

    def test_every_episode_page_links_at_least_three_others(self):
        self.assertGreater(len(self.blocks), 300)
        for url, links in self.blocks.items():
            with self.subTest(page=url):
                self.assertTrue(3 <= len(set(links)) == len(links) <= 5, links)
                self.assertNotIn(url, links)
                self.assertLessEqual(set(links), set(self.blocks))

    def test_no_episode_is_without_incoming_links(self):
        linked = {link for links in self.blocks.values() for link in links}
        self.assertEqual([], sorted(set(self.blocks) - linked))


if __name__ == "__main__":
    unittest.main()
