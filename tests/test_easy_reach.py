"""Old episodes are easy to reach: archive links, 20 episodes per list page, correct
canonical and rel=prev/next, and redirects from the list pages that no longer exist.

Set SITE_DIR to check an existing build instead of building one. Like test_built_site.py,
the tests are skipped if the site cannot be built here.
"""
import collections
import math
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://pointerpodcast.it/"
PER_PAGE = 20
# Highest page number each list had when it showed 5 entries per page.
OLD_PAGES = {"": 64, "post/": 64, "categories/podcast/": 64, "page/": 25, "tags/quantum-computing/": 2}
PAGER_RE = re.compile(r"^(.*?)page/(\d+)/$")


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.links, self.rel, self.images, self.audio, self.robots = [], {}, [], [], ""
        self.refresh, self.body, self.card = None, False, False
        self.menu, self.footer = [], []  # (href, text) of the links there
        self._area, self._href = None, None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "body":
            self.body = True
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
            if self._area is not None:
                self._href = a["href"]
                self._area.append([self._href, ""])
        elif tag == "ol" and a.get("id") == "main-menu":
            self._area = self.menu
        elif tag == "footer" and "site-footer" in (a.get("class") or ""):
            self._area = self.footer
        elif tag == "link" and a.get("rel") in ("canonical", "prev", "next"):
            self.rel.setdefault(a["rel"], []).append(a.get("href"))
        elif tag == "img":
            self.images.append(a)
        elif tag == "audio":
            self.audio.append(a)
        elif tag == "meta" and (a.get("http-equiv") or "").lower() == "refresh":
            self.refresh = a.get("content", "").split("url=", 1)[-1]
        elif tag == "meta" and a.get("name") == "robots":
            self.robots = a.get("content", "")
        if a.get("data-pp-scope") == "card":
            self.card = True

    def handle_endtag(self, tag):
        if tag == "a":
            self._href = None
        elif (tag == "ol" and self._area is self.menu) or (tag == "footer" and self._area is self.footer):
            self._area = None

    def handle_data(self, data):
        if self._href and self._area:
            self._area[-1][1] += data


class EasyReach(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        site = os.environ.get("SITE_DIR")
        if not site:
            if not shutil.which("hugo"):
                raise unittest.SkipTest("hugo is not installed")
            if not os.path.isdir(os.path.join(ROOT, "themes", "hugo-theme-stack-podcast", "layouts")):
                raise unittest.SkipTest("the theme submodule is not checked out")
            records = os.path.join(ROOT, "records")
            if os.path.islink(records) and not os.path.exists(records):
                raise unittest.SkipTest("records is a broken symlink, so the RSS feed cannot be built")
            tmp = tempfile.mkdtemp(prefix="reach-test-")
            cls.addClassCleanup(shutil.rmtree, tmp, ignore_errors=True)
            site = os.path.join(tmp, "site")
            subprocess.run(["hugo", "--source", ROOT, "--destination", site,
                            "--cacheDir", os.path.join(tmp, "cache")],
                           check=True, capture_output=True)
        cls.site = site
        cls.pages = {}  # "p/slug/" -> Page, for every index.html not copied from static/
        for directory, _, files in os.walk(site):
            if "index.html" not in files:
                continue
            rel = os.path.relpath(os.path.join(directory, "index.html"), site).replace(os.sep, "/")
            if os.path.isfile(os.path.join(ROOT, "static", rel)):
                continue
            with open(os.path.join(site, rel), encoding="utf-8", errors="replace") as f:
                cls.pages[rel[:-len("index.html")]] = Page(f.read())
        cls.episodes = {path for path, page in cls.pages.items() if path.startswith("p/") and page.card}

    @staticmethod
    def path_of(url, base=""):
        parts = urlsplit(url)
        if parts.netloc not in ("", "pointerpodcast.it") or not parts.path.startswith("/"):
            return None
        return unquote(parts.path).lstrip("/")

    def lists(self):
        """(list root, page number, path, Page) of every list page that is not a redirect."""
        roots = set(OLD_PAGES)
        for root in sorted(roots):
            yield root, 1, root, self.pages[root]
        for path, page in sorted(self.pages.items()):
            found = PAGER_RE.match(path)
            if found and page.body and found.group(1) in roots:
                yield found.group(1), int(found.group(2)), path, page

    def test_every_episode_is_within_3_clicks_of_the_home_page(self):
        depth = {"": 0}
        queue = collections.deque([""])
        while queue:
            path = queue.popleft()
            for href in self.pages[path].links:
                target = self.path_of(href.split("#")[0])
                if target in self.pages and target not in depth:
                    depth[target] = depth[path] + 1
                    queue.append(target)
        self.assertGreater(len(self.episodes), 300)
        far = sorted(e for e in self.episodes if depth.get(e, 99) > 3)
        self.assertEqual(far, [])

    def test_the_archive_page_links_every_episode(self):
        linked = {self.path_of(href) for href in self.pages["archives/"].links}
        self.assertEqual(sorted(self.episodes - linked), [])

    def test_main_menu_and_footer_link_the_archive_in_italian(self):
        for path in ("", "page/2/", "archives/", "post/"):
            with self.subTest(path=path):
                page = self.pages[path]
                self.assertIn(["/archives/", "Archivio"], [[h, t.strip()] for h, t in page.menu])
                self.assertIn(["/archives/", "Archivio di tutte le puntate"],
                              [[h, t.strip()] for h, t in page.footer])

    def test_the_archive_is_indexable_and_in_the_sitemap(self):
        self.assertNotIn("noindex", self.pages["archives/"].robots)
        root = ET.parse(os.path.join(self.site, "sitemap.xml")).getroot()
        listed = [loc.text for loc in root.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        self.assertIn(BASE + "archives/", listed)

    def test_lists_show_20_entries_per_page(self):
        total = max(n for root, n, _, _ in self.lists() if root == "")
        self.assertEqual(total, math.ceil(len(self.episodes) / PER_PAGE))
        for path in ("page/2/", "post/page/2/", "categories/podcast/page/2/"):
            with self.subTest(path=path):
                with open(os.path.join(self.site, path, "index.html"), encoding="utf-8") as f:
                    self.assertEqual(len(re.findall(r"<article\b", f.read())), PER_PAGE)

    def test_a_list_page_loads_no_audio_and_only_lazy_card_images(self):
        for path in ("", "page/2/"):
            with self.subTest(path=path):
                page = self.pages[path]
                self.assertEqual([a.get("preload") for a in page.audio], ["none"])
                cards = [i for i in page.images if (i.get("src") or "").startswith("/artworks/")]
                self.assertGreaterEqual(len(cards), PER_PAGE - 1)
                eager = [i["src"] for i in cards if i.get("loading") != "lazy"]
                # Only the featured episode, at the top of the home, loads at once.
                self.assertLessEqual(len(eager), 1 if path == "" else 0, eager)

    def test_canonical_prev_and_next_of_every_list_page(self):
        totals = collections.Counter()
        for root, number, _, _ in self.lists():
            totals[root] = max(totals[root], number)

        def url(root, number):
            return BASE + root + ("page/%d/" % number if number > 1 else "")

        for root, number, path, page in self.lists():
            with self.subTest(path=path):
                self.assertEqual(page.rel.get("canonical"), [url(root, number)])
                self.assertEqual(page.rel.get("prev"), [url(root, number - 1)] if number > 1 else None)
                self.assertEqual(page.rel.get("next"),
                                 [url(root, number + 1)] if number < totals[root] else None)

    def test_pages_that_are_not_lists_have_no_prev_or_next(self):
        for path in ("archives/", "chi-siamo/", "guests/", sorted(self.episodes)[0]):
            with self.subTest(path=path):
                self.assertEqual(set(self.pages[path].rel) - {"canonical"}, set())

    def test_every_old_list_address_still_answers(self):
        for root, old in OLD_PAGES.items():
            for number in range(2, old + 1):
                path = "%spage/%d/" % (root, number)
                with self.subTest(path=path):
                    self.assertIn(path, self.pages)
                    page = self.pages[path]
                    if page.body:
                        continue
                    target = self.path_of(page.refresh)
                    self.assertTrue(self.pages[target].body, "redirects to a redirect")
                    self.assertEqual(page.rel.get("canonical"), [page.refresh])

    def test_old_addresses_redirect_to_the_page_with_the_same_episodes(self):
        for path, target in (("page/17/", "page/5/"), ("page/64/", "page/16/"),
                             ("post/page/40/", "post/page/10/"),
                             ("categories/podcast/page/21/", "categories/podcast/page/6/"),
                             ("page/page/25/", "page/page/7/")):
            with self.subTest(path=path):
                self.assertEqual(self.pages[path].refresh, BASE + target)
        # The topic now has more than 20 episodes: its old second page is a page again.
        self.assertTrue(self.pages["tags/quantum-computing/page/2/"].body)


if __name__ == "__main__":
    unittest.main()
