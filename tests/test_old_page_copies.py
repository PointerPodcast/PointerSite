"""Old addresses redirect to the current pages, and no old-layout copy is served.

Builds the site with Hugo, or checks the build in SITE_DIR. Skipped when the site
cannot be built here: Hugo or the theme submodule is missing.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://pointerpodcast.it/"

# The copy of episode 168 is handled separately, with the legacy address of episode 102.
NOT_COVERED = {"p/pointer168-scrivere-un-libro-scientifico-con-manenti/index.html"}

# Old episode address -> the folder in content/post/ of the episode it showed.
# The copy at the "224" address played episode 234, and the one called
# "299-bis-fable-è-tornato" played episode 299 bis.
OLD_EPISODES = {
    "p/pointer217-hai-un-amico-in-me/": "217",
    "p/pointer224-advent-of-code-grandmaster-con-andrea-manzini/": "234",
    "p/pointer288/": "288",
    "p/pointer299-bis-fable-è-tornato/": "299_bis",
    "p/pointer313-classi-di-complessità/": "313",
}
OLD_EPISODES.update(("post_old/%d/" % n, str(n)) for n in range(101))
OLD_EPISODES.update(("post_old/%s/" % name, name)
                    for name in ("auguri_reti_unificate", "christmas_2022", "pointer_evolve"))

OLD_LISTS = ["post_old/"] + ["post_old/page/%d/" % n for n in range(1, 22)]


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.canonical, self.refresh, self.title = [], [], ""
        self.has_body = self.in_title = False
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "body":
            self.has_body = True
        elif tag == "title":
            self.in_title = True
        elif tag == "link" and a.get("rel") == "canonical":
            self.canonical.append(a.get("href") or "")
        elif tag == "meta" and (a.get("http-equiv") or "").lower() == "refresh":
            self.refresh.append((a.get("content") or "").split("url=", 1)[-1])

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


def source_title(folder):
    text = (ROOT / "content" / "post" / folder / "index.md").read_text(encoding="utf-8")
    title = re.search(r"^title:[ \t]*(.*?)[ \t]*$", text, re.M).group(1)
    if title[:1] in "\"'":
        title = title[1:-1].replace('\\"', '"')
    return title.strip()


class OldPageCopies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        site = os.environ.get("SITE_DIR")
        if not site:
            if not shutil.which("hugo"):
                raise unittest.SkipTest("hugo is not installed")
            if not (ROOT / "themes" / "hugo-theme-stack-podcast" / "layouts").is_dir():
                raise unittest.SkipTest("the theme submodule is not checked out")
            tmp = tempfile.TemporaryDirectory(prefix="site-old-pages-")
            cls.addClassCleanup(tmp.cleanup)
            site = os.path.join(tmp.name, "site")
            subprocess.run(["hugo", "--source", str(ROOT), "--destination", site,
                            "--cacheDir", os.path.join(tmp.name, "cache")],
                           check=True, capture_output=True)
        cls.site = Path(site)

    def page(self, path):
        file = self.site / path / "index.html"
        self.assertTrue(file.is_file(), "%s: not built" % path)
        return Page(file.read_text(encoding="utf-8"))

    def redirect_target(self, old):
        page = self.page(old)
        self.assertFalse(page.has_body, "%s: serves a page instead of a redirect" % old)
        self.assertEqual(len(page.canonical), 1, "%s: canonical links" % old)
        self.assertEqual(page.refresh, page.canonical, "%s: refresh and canonical differ" % old)
        self.assertTrue(page.canonical[0].startswith(BASE), page.canonical[0])
        return unquote(page.canonical[0][len(BASE):])

    def test_old_episode_addresses_redirect_to_the_same_episode(self):
        for old, folder in OLD_EPISODES.items():
            with self.subTest(old):
                target = self.page(self.redirect_target(old))
                self.assertTrue(target.has_body, "%s: redirects to another redirect" % old)
                # The layout capitalises "pointer[2]", so the case is not compared.
                self.assertIn(source_title(folder).casefold(), target.title.casefold())

    def test_old_episode_lists_redirect_to_the_archive(self):
        for old in OLD_LISTS:
            with self.subTest(old):
                self.assertEqual(self.redirect_target(old), "archives/")

    def test_no_old_layout_copy_is_served(self):
        served = []
        for file in self.site.rglob("*.html"):
            path = file.relative_to(self.site).as_posix()
            if path in NOT_COVERED:
                continue
            text = file.read_text(encoding="utf-8", errors="replace")
            # A full page copied from static/, or one with the old player wherever it is.
            # The hand-written redirects in static/ (apple/, rss/, ...) may stay.
            page = Page(text)
            copied = (ROOT / "static" / path).is_file() and page.has_body and not page.refresh
            if copied or "Plyr.setup(" in text:
                served.append(path)
        self.assertEqual(sorted(served), [])

    def test_old_list_feed_no_longer_publishes_the_copies(self):
        feed = (self.site / "post_old" / "index.xml").read_text(encoding="utf-8")
        self.assertNotIn("<item>", feed)
        self.assertIn(BASE + "index.xml", feed)


if __name__ == "__main__":
    unittest.main()
