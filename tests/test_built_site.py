"""Builds the site with Hugo and checks robots.txt, social images and alt text.

Set SITE_DIR to check an existing build instead. Without it, the test is skipped if
the site cannot be built here: Hugo, the theme submodule or the audio files are missing.
Pages copied verbatim from static/ (old hand-kept HTML) are not checked.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://pointerpodcast.it/"
LOGO = BASE + "images/logo_puntata.png"
# These badges live in article/components/details.html, which the transcript and
# player pull request rewrites (with alt text), so they are not fixed here.
ALT_PENDING = {"/images/telegram_group.svg", "/images/apple_podcast.svg", "/images/spotify.svg"}


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.redirect = False
        self.images = []
        self.meta = {"og:image": [], "twitter:image": [], "twitter:card": []}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "img":
            self.images.append(a)
        elif tag == "meta":
            if (a.get("http-equiv") or "").lower() == "refresh":
                self.redirect = True
            key = a.get("property") or a.get("name")
            if key in self.meta:
                self.meta[key].append(a.get("content") or "")


def exists_exact_case(root, relative):
    """os.path.isfile ignores case on macOS; the Linux server does not."""
    current = root
    for part in relative.split("/"):
        if not os.path.isdir(current) or part not in os.listdir(current):
            return False
        current = os.path.join(current, part)
    return os.path.isfile(current)


class BuiltSite(unittest.TestCase):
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
            tmp = tempfile.mkdtemp(prefix="site-test-")
            cls.addClassCleanup(shutil.rmtree, tmp, ignore_errors=True)
            site = os.path.join(tmp, "site")
            subprocess.run(["hugo", "--source", ROOT, "--destination", site,
                            "--cacheDir", os.path.join(tmp, "cache")],
                           check=True, capture_output=True)
        cls.site = site
        cls.pages = {}
        for directory, _, files in os.walk(site):
            for name in files:
                path = os.path.join(directory, name)
                rel = os.path.relpath(path, site).replace(os.sep, "/")
                if not name.endswith(".html") or os.path.isfile(os.path.join(ROOT, "static", rel)):
                    continue
                page = Page()
                with open(path, encoding="utf-8", errors="replace") as f:
                    page.feed(f.read())
                if not page.redirect:
                    cls.pages[rel] = page

    def test_robots_allows_indexing_and_names_the_sitemap(self):
        with open(os.path.join(self.site, "robots.txt"), encoding="utf-8") as f:
            lines = f.read().split("\n")
        self.assertIn("User-agent: *", lines)
        self.assertIn("Allow: /", lines)
        self.assertIn("Sitemap: %ssitemap.xml" % BASE, lines)
        self.assertFalse([l for l in lines if l.startswith("Disallow: /")])
        self.assertTrue(os.path.isfile(os.path.join(self.site, "sitemap.xml")))

    def test_every_page_has_one_social_image_that_exists(self):
        problems = []
        for rel, page in self.pages.items():
            counts = {k: len(v) for k, v in page.meta.items()}
            if set(counts.values()) != {1}:
                problems.append("%s: %s" % (rel, counts))
                continue
            url = page.meta["og:image"][0]
            if page.meta["twitter:image"][0] != url:
                problems.append("%s: og and twitter differ" % rel)
            elif not url.startswith(BASE) or "//" in url[len(BASE):]:
                problems.append("%s: not a clean absolute URL %s" % (rel, url))
            elif not exists_exact_case(self.site, unquote(url[len(BASE):])):
                problems.append("%s: missing file %s" % (rel, url))
        self.assertEqual(problems[:10], [], "%d bad pages" % len(problems))

    def test_episode_uses_artwork_and_other_pages_use_logo(self):
        expected = {
            "p/pointer100-cento/index.html": BASE + "artworks/pp100.jpeg",
            "guests/albertomassidda/index.html": LOGO,
            "index.html": LOGO,
            "chi-siamo/index.html": LOGO,
        }
        for rel, url in expected.items():
            with self.subTest(page=rel):
                self.assertEqual(self.pages[rel].meta["og:image"], [url])

    def test_theme_strings_are_rendered_in_italian(self):
        with open(os.path.join(self.site, "p", "pointer100-cento", "index.html"), encoding="utf-8") as f:
            html = f.read()
        for italian in ("Tema scuro", "Apri o chiudi il menu", "Realizzato con"):
            self.assertIn(italian, html)
        for english in ("Dark Mode", "Toggle Menu", "Built with"):
            self.assertNotIn(english, html)

    def test_images_have_alt_attributes(self):
        missing = sorted({"%s: %s" % (rel, img.get("src"))
                          for rel, page in self.pages.items() for img in page.images
                          if "alt" not in img and img.get("src") not in ALT_PENDING})
        self.assertEqual(missing[:40], [], "%d images without alt" % len(missing))


if __name__ == "__main__":
    unittest.main()
