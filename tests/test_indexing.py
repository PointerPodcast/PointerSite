"""Which pages search engines may index, and check C16 of scripts/check_site.py.

The site is built once, from a copy of content/ with two extra guests. The build is
skipped when Hugo or the theme submodule is missing.
"""
import importlib.util
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote, unquote

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://pointerpodcast.it/"
NOINDEX = '<meta name="robots" content="noindex,follow">'

spec = importlib.util.spec_from_file_location("check_site", ROOT / "scripts" / "check_site.py")
check_site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_site)


def guest(name, extra):
    return ("---\ntitle: %s\ntype: guests\nslug: guests/%s\nlayout: guestPage\n%s\n---\n"
            % (name, name, extra))


class BuiltSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("hugo"):
            raise unittest.SkipTest("hugo is not installed")
        if not (ROOT / "themes" / "hugo-theme-stack-podcast" / "layouts").is_dir():
            raise unittest.SkipTest("the theme submodule is not checked out")
        tmp = tempfile.TemporaryDirectory(prefix="site-indexing-")
        cls.addClassCleanup(tmp.cleanup)
        content = Path(tmp.name, "content")
        shutil.copytree(ROOT / "content", content)
        for name, extra in (("zzsenzabio", 'bio: "  "'),
                            ("zzsolodescrizione", 'description: "Ricercatrice."')):
            folder = content / "page" / "guests" / name
            folder.mkdir()
            (folder / (name + ".md")).write_text(guest(name, extra), encoding="utf-8")
        cls.site = Path(tmp.name, "site")
        subprocess.run(["hugo", "--source", str(ROOT), "--contentDir", str(content),
                        "--destination", str(cls.site), "--cacheDir", str(Path(tmp.name, "cache"))],
                       check=True, capture_output=True)
        sitemap = (cls.site / "sitemap.xml").read_text(encoding="utf-8")
        cls.listed = {unquote(u)[len(BASE):] for u in re.findall(r"<loc>(.*?)</loc>", sitemap)}

    def html(self, path):
        return (self.site / path / "index.html").read_text(encoding="utf-8")

    def assert_hidden(self, path):
        self.assertEqual(self.html(path).count(NOINDEX), 1, path)
        self.assertNotIn(path, self.listed)

    def assert_indexable(self, path):
        self.assertNotIn("noindex", self.html(path).split("<body", 1)[0], path)
        self.assertIn(path, self.listed)

    def test_search_and_affiliate_links_are_hidden(self):
        for path in ("search/", "amazon/"):
            with self.subTest(path=path):
                self.assert_hidden(path)

    def test_category_and_tag_lists_are_hidden(self):
        for path in ("categories/", "categories/podcast/", "categories/posts/",
                     "tags/", "tags/quantum-computing/"):
            with self.subTest(path=path):
                self.assert_hidden(path)

    def test_deep_pagination_is_hidden_on_every_list(self):
        deep = [p for p in self.site.glob("**/page/*/index.html")
                if p.parent.name.isdigit() and int(p.parent.name) > 1
                and "<body" in p.read_text(encoding="utf-8")  # not a redirect from an old page
                and not (ROOT / "static" / p.relative_to(self.site)).is_file()]
        lists = {p.parent.parent.parent.relative_to(self.site).as_posix() for p in deep}
        for name in (".", "post", "page", "categories/podcast"):
            self.assertIn(name, lists)
        self.assertEqual([str(p) for p in deep if p.read_text(encoding="utf-8").count(NOINDEX) != 1], [])
        self.assertEqual([u for u in self.listed if re.search(r"(^|/)page/\d+/", u)], [])

    def test_every_page_of_a_list_is_its_own_canonical(self):
        for path in ("", "page/2/", "post/page/3/", "categories/podcast/page/2/", "archives/"):
            with self.subTest(path=path):
                found = re.findall(r"""<link rel=["']canonical["'] href=["']([^"']*)["']""", self.html(path))
                self.assertEqual(found, [BASE + path])

    def test_main_pages_stay_indexable(self):
        for path in ("", "archives/", "chi-siamo/", "init/", "il-pointerpodcast/",
                     "supportaci/", "guests/", "post/"):
            with self.subTest(path=path):
                self.assert_indexable(path)

    def test_guest_without_bio_or_description_is_hidden(self):
        self.assert_hidden("guests/zzsenzabio/")

    def test_guest_with_a_bio_or_a_description_is_indexable(self):
        for path in ("guests/albertomassidda/", "guests/zzsolodescrizione/"):
            with self.subTest(path=path):
                self.assert_indexable(path)

    def test_check_c16_passes(self):
        self.assertEqual(check_site.c16(str(self.site)), [])


class CheckC16Test(unittest.TestCase):
    EPISODE = "p/pointer1-è-qui/"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name, "repo")
        self.site = Path(tmp.name, "site")
        patch = mock.patch.object(check_site, "REPO_ROOT", str(self.repo))
        patch.start()
        self.addCleanup(patch.stop)
        post = self.repo / "content" / "post" / "1"
        post.mkdir(parents=True)
        (post / "index.md").write_text("---\npodcast: a.mp3\ndate: 2020-01-01\n---\n", encoding="utf-8")
        self.page(self.EPISODE, body='<div data-pp-scope="card"></div>')
        self.page("archives/")
        self.page("search/", head=NOINDEX)
        self.sitemap(self.EPISODE, "archives/")

    def page(self, path, head="", body=""):
        folder = self.site / path
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.html").write_text(
            "<html><head>%s</head><body>%s</body></html>" % (head, body), encoding="utf-8")

    def sitemap(self, *paths):
        urls = "".join("<url><loc>%s%s</loc></url>" % (BASE, quote(p)) for p in paths)
        (self.site / "sitemap.xml").write_text(
            '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">%s</urlset>' % urls,
            encoding="utf-8")

    def assert_one_problem(self, *words):
        found = check_site.c16(str(self.site))
        self.assertEqual(len(found), 1, found)
        for word in words:
            self.assertIn(word, found[0])

    def test_good_site_passes(self):
        self.assertEqual(check_site.c16(str(self.site)), [])

    def test_noindex_page_in_the_sitemap(self):
        self.sitemap(self.EPISODE, "archives/", "search/")
        self.assert_one_problem("search/", "noindex")

    def test_episode_missing_from_the_sitemap(self):
        self.sitemap("archives/")
        self.assert_one_problem(self.EPISODE, "not in the sitemap")

    def test_noindex_episode(self):
        self.page(self.EPISODE, head=NOINDEX, body='<div data-pp-scope="card"></div>')
        self.sitemap("archives/")
        found = check_site.c16(str(self.site))
        self.assertTrue(any(self.EPISODE in p and "noindex" in p for p in found), found)

    def test_archives_missing_from_the_sitemap(self):
        self.sitemap(self.EPISODE)
        self.assert_one_problem("archives/", "not in the sitemap")

    def test_noindex_archives(self):
        self.page("archives/", head="<meta content='NOINDEX' name='Robots'>")
        self.sitemap(self.EPISODE)
        found = check_site.c16(str(self.site))
        self.assertTrue(any("archives/" in p and "noindex" in p for p in found), found)

    def test_fewer_episode_pages_than_episodes(self):
        self.page(self.EPISODE)
        self.assert_one_problem("1 episodes", "0 episode pages")

    def test_sitemap_url_without_a_page(self):
        self.sitemap(self.EPISODE, "archives/", "gone/")
        self.assert_one_problem("gone/")

    def test_missing_sitemap(self):
        (self.site / "sitemap.xml").unlink()
        self.assert_one_problem("sitemap.xml")


if __name__ == "__main__":
    unittest.main()
