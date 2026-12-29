"""Guests who were interviewed have a profile, also while their photo is missing."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_episodes  # noqa: E402

SITE = "https://pointerpodcast.it"
GUESTS = {
    "stefanoguidolotti": ("Stefano Guidolotti", 89),
    "matteomanzi": ("Matteo Manzi", 89),
    "nicolapalmieri": ("Nicola Palmieri", 90),
    "enricoprati": ("Enrico Prati", 91),
    "alexpagnoni": ("Alex Pagnoni", 92),
    "martamarchiorimanerba": ("Marta Marchiori Manerba", 94),
    "emanueladamiani": ("Emanuela Damiani", 95),
    "davidemandelli": ("Davide Mandelli", 101),
    "silviazorzetti": ("Silvia Zorzetti", 106),
    "ambratonon": ("Ambra Tonon", 116),
    "fiorelladeluca": ("Fiorella De Luca", 116),
    "sabrinascoma": ("Sabrina Scoma", 116),
    "marcofoco": ("Marco Foco", 133),
    "lorenzodefrancesco": ("Lorenzo De Francesco", 152),
    "michaelarnaldi": ("Michael Arnaldi", 163),
    "sirionegri": ("Sirio Negri", 165),
}


class Page(HTMLParser):
    """Links, images and guest cards of a built page."""

    def __init__(self, path):
        super().__init__()
        self.links, self.images, self.cards = [], [], []
        self.placeholders = 0
        self.in_caption = False
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "a":
            self.links.append(unquote(attrs.get("href") or ""))
        elif tag == "img" and "data-pp" not in attrs:  # the mini player fills its own
            self.images.append(attrs.get("src") or "")
        elif tag == "figcaption":
            self.in_caption = True
            self.cards.append([self.links[-1] if self.links else "", ""])
        if "guest-card-placeholder" in classes:
            self.placeholders += 1

    def handle_endtag(self, tag):
        if tag == "figcaption":
            self.in_caption = False

    def handle_data(self, data):
        if self.in_caption:
            self.cards[-1][1] += data.strip()


class PhotolessGuestCheckTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        for name in ("content/page/guests/mariorossi/mariorossi.md", "data/guests/mariorossi.json"):
            path = os.path.join(self.root, name)
            os.makedirs(os.path.dirname(path))
            with open(path, "w", encoding="utf-8") as f:
                f.write("{}")

    def test_empty_image_is_a_warning_not_an_error(self):
        errors, warnings = check_episodes.guest_problems('[{"mariorossi": ""}]', self.root)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, ["guests: mariorossi è senza foto"])

    def test_named_image_that_does_not_exist_is_still_an_error(self):
        errors, _ = check_episodes.guest_problems('[{"mariorossi": "mario_rossi.jpg"}]', self.root)
        self.assertEqual(errors, ["guests: manca l'immagine static/guest_images/mario_rossi.jpg"])


class GuestProfileSourceTest(unittest.TestCase):
    def test_episodes_name_their_guests_without_errors(self):
        for slug, (_, number) in GUESTS.items():
            with self.subTest(slug):
                path = ROOT / "content" / "post" / str(number) / "index.md"
                fields, _ = check_episodes.parse(path.read_text(encoding="utf-8"))
                self.assertIn(slug, [s for s, _ in check_episodes.GUEST_RE.findall(fields.get("guests", ""))])
                errors, warnings = check_episodes.guest_problems(fields.get("guests", ""), str(ROOT))
                self.assertEqual(errors, [])
                self.assertEqual([w for w in warnings if "data/guests" in w], [])

    def test_data_files(self):
        for slug, (name, _) in GUESTS.items():
            with self.subTest(slug):
                data = json.loads((ROOT / "data" / "guests" / (slug + ".json")).read_text(encoding="utf-8"))
                self.assertEqual((data["Name"], data["url"]), (name, slug))


class BuiltGuestPagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("hugo"):
            raise unittest.SkipTest("hugo is not installed")
        work = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, work)
        cls.site = Path(work) / "site"
        subprocess.run(["hugo", "--source", str(ROOT), "--destination", str(cls.site),
                        "--cacheDir", os.path.join(tempfile.gettempdir(), "hugo-cache")],
                       check=True, capture_output=True)
        cls.episodes = {}
        for path in (cls.site / "p").glob("*/index.html"):
            prefix = path.parent.name.split("-")[0]
            if prefix.startswith("pointer") and prefix[7:].isdigit():
                cls.episodes[int(prefix[7:])] = path

    def built_file(self, url):
        return self.site / unquote(urlsplit(url).path).lstrip("/")

    def assert_no_broken_images(self, page):
        for src in page.images:
            self.assertTrue(src.strip(), "image without a source")
            url = urljoin(SITE + "/", src)
            if url.startswith(SITE + "/"):
                self.assertTrue(self.built_file(url).is_file(), src)

    def test_listed_once_with_placeholder(self):
        page = Page(self.site / "guests" / "index.html")
        for slug, (name, _) in GUESTS.items():
            with self.subTest(slug):
                found = [link for link, caption in page.cards if caption == name]
                self.assertEqual(found, ["/guests/" + slug])
        self.assertGreaterEqual(page.placeholders, len(GUESTS))
        self.assert_no_broken_images(page)

    def test_guest_page_links_to_the_episode(self):
        for slug, (_, number) in GUESTS.items():
            with self.subTest(slug):
                page = Page(self.site / "guests" / slug / "index.html")
                episode = "%s/p/%s/" % (SITE, self.episodes[number].parent.name)
                self.assertIn(unquote(episode), page.links)
                self.assert_no_broken_images(page)

    def test_episode_links_back(self):
        for slug, (_, number) in GUESTS.items():
            with self.subTest(slug):
                page = Page(self.episodes[number])
                self.assertIn("/guests/" + slug, page.links)
                self.assert_no_broken_images(page)


if __name__ == "__main__":
    unittest.main()
