"""Short episode links: /<episode>/ redirects to the episode page.

The partial is built alone with made-up content, then the whole site is built (or the
build in SITE_DIR is read) to check every numbered episode. Builds are skipped when
Hugo or the theme submodule is missing.
"""
import glob
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_episodes
import check_site

BASE = "https://pointerpodcast.it/"
PARTIAL = os.path.join("layouts", "partials", "seo", "short-links.html")


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class Stub(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.canonical, self.refresh, self.links, self.robots = [], [], [], []
        self.has_body = False
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "body":
            self.has_body = True
        elif tag == "a":
            self.links.append(a.get("href"))
        elif tag == "link" and a.get("rel") == "canonical":
            self.canonical.append(a.get("href"))
        elif tag == "meta" and a.get("name") == "robots":
            self.robots.append(a.get("content"))
        elif tag == "meta" and (a.get("http-equiv") or "").lower() == "refresh":
            self.refresh.append(a.get("content"))


def episode(number, extra=""):
    return '---\ntitle: "Puntata"\ndate: 2020-01-01\nepisode: %s\n%s---\n' % (number, extra)


@unittest.skipUnless(shutil.which("hugo"), "hugo is not installed")
class PartialTest(unittest.TestCase):
    def build(self, files):
        """Build a tiny site with the real partial; return (result, output folder)."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        site = tmp.name
        write(os.path.join(site, "hugo.toml"),
              'baseURL = "%s"\ndisableKinds = ["taxonomy", "term", "RSS", "sitemap"]\n' % BASE)
        write(os.path.join(site, PARTIAL), read(os.path.join(ROOT, PARTIAL)))
        write(os.path.join(site, "layouts", "index.html"), '{{ partial "seo/short-links.html" . }}')
        write(os.path.join(site, "layouts", "_default", "single.html"), "<body>pagina</body>")
        for path, text in files.items():
            write(os.path.join(site, path), text)
        result = subprocess.run(["hugo", "--source", site, "--noBuildLock",
                                 "--cacheDir", os.path.join(site, "cache")],
                                capture_output=True, text=True)
        return result, os.path.join(site, "public")

    def built(self, files):
        result, public = self.build(files)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return public

    def fails(self, files):
        result, _ = self.build(files)
        self.assertNotEqual(result.returncode, 0, "the build should fail")
        return result.stdout + result.stderr

    def test_numbered_episode_gets_a_redirect(self):
        public = self.built({"content/post/a/index.md": episode(7, "slug: sette-è\n")})
        stub = Stub(read(os.path.join(public, "7", "index.html")))
        target = stub.canonical[0]
        self.assertEqual(unquote(target), BASE + "post/sette-è/")
        self.assertEqual(stub.canonical, [target])
        self.assertEqual(stub.refresh, ["0; url=" + target])
        self.assertEqual(stub.links, [target])
        self.assertEqual(stub.robots, [])
        self.assertFalse(stub.has_body)

    def test_quoted_number_leading_zeros_and_zero(self):
        public = self.built({"content/post/a/index.md": episode('"008"')})
        self.assertTrue(os.path.isfile(os.path.join(public, "8", "index.html")))
        public = self.built({"content/post/a/index.md": episode(0)})
        self.assertTrue(os.path.isfile(os.path.join(public, "0", "index.html")))

    def test_no_link_without_a_whole_number(self):
        public = self.built({
            "content/post/a/index.md": episode('"299-Bis"'),
            "content/post/b/index.md": episode("1.5"),
            "content/post/c/index.md": '---\ntitle: "Speciale"\n---\n',
            "content/post/d/index.md": episode(9, "draft: true\n"),
        })
        self.assertEqual(sorted(os.listdir(public)), ["post"])

    def test_duplicate_number_fails_the_build(self):
        output = self.fails({"content/post/a/index.md": episode(7),
                             "content/post/b/index.md": episode('"07"')})
        self.assertIn("il numero di episodio 7 è usato da due puntate", output)

    def test_clash_with_a_page_fails_the_build(self):
        output = self.fails({"content/post/a/index.md": episode(7),
                             "content/altra.md": '---\ntitle: "Altra"\nurl: /7/\n---\n'})
        self.assertIn("l'indirizzo /7/ è già usato dalla pagina", output)

    def test_clash_with_an_alias_fails_the_build(self):
        output = self.fails({"content/post/a/index.md": episode(7),
                             "content/altra.md": '---\ntitle: "Altra"\naliases: [/7]\n---\n'})
        self.assertIn("l'indirizzo /7/ è già usato dalla pagina", output)

    def test_clash_with_a_static_file_fails_the_build(self):
        for path in ("static/7/index.html", "static/7"):
            with self.subTest(path):
                output = self.fails({"content/post/a/index.md": episode(7), path: "ciao"})
                self.assertIn("l'indirizzo /7/ è già usato da static/7", output)


class DuplicateNumberTest(unittest.TestCase):
    """The episode check, which comments on the pull request, reports it before the build does."""

    def errors(self, numbers, checked):
        with tempfile.TemporaryDirectory() as root:
            for folder, number in numbers.items():
                write(os.path.join(root, "content", "post", folder, "index.md"), episode(number))
            path = os.path.join(root, "content", "post", checked, "index.md")
            return [e for e in check_episodes.check_file(path, root)[0] if "già usato" in e]

    def test_the_same_number_in_two_folders(self):
        self.assertEqual(self.errors({"7": 7, "8": '"07"'}, "8"),
                         ["episode 7 è già usato da content/post/7/index.md: il link breve /7/ "
                          "può portare a una sola puntata"])

    def test_different_numbers(self):
        self.assertEqual(self.errors({"7": 7, "8": 8, "bis": '"7-Bis"'}, "7"), [])


class Card(HTMLParser):
    """The data-src of the player card of an episode page."""

    def __init__(self, text):
        super().__init__()
        self.src = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("data-pp-scope") == "card":
            self.src = a.get("data-src")


def numbered_episodes():
    """{number: audio file} of the published posts with a numeric `episode`."""
    found = {}
    for path in glob.glob(os.path.join(ROOT, "content", "post", "*", "index.md")):
        fields, _ = check_episodes.parse(check_episodes.read(path))
        number = fields.get("episode", "")
        if re.fullmatch(r"\d+", number) and check_site.is_published(check_site.front_matter(path)):
            found[int(number)] = fields.get("podcast")
    return found


class BuiltSiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        site = os.environ.get("SITE_DIR")
        if not site:
            if not shutil.which("hugo"):
                raise unittest.SkipTest("hugo is not installed")
            if not os.path.isdir(os.path.join(ROOT, "themes", "hugo-theme-stack-podcast", "layouts")):
                raise unittest.SkipTest("the theme submodule is not checked out")
            tmp = tempfile.TemporaryDirectory(prefix="site-short-links-")
            cls.addClassCleanup(tmp.cleanup)
            site = os.path.join(tmp.name, "site")
            subprocess.run(["hugo", "--source", ROOT, "--destination", site,
                            "--cacheDir", os.path.join(tmp.name, "cache")],
                           check=True, capture_output=True)
        cls.site = site
        cls.episodes = numbered_episodes()

    def test_every_numbered_episode_redirects_to_its_page(self):
        self.assertGreater(len(self.episodes), 300)
        for number, audio in sorted(self.episodes.items()):
            with self.subTest(number):
                stub = Stub(read(os.path.join(self.site, str(number), "index.html")))
                self.assertEqual(len(stub.canonical), 1)
                target = stub.canonical[0]
                self.assertTrue(target.startswith(BASE + "p/"), target)
                self.assertEqual(stub.refresh, ["0; url=" + target])
                self.assertEqual(stub.links, [target])
                page = read(os.path.join(self.site, unquote(target[len(BASE):]), "index.html"))
                src = html.unescape(Card(page).src or "")
                self.assertTrue(unquote(src).endswith("/" + audio), "%s plays %s" % (target, src))

    def test_no_other_numeric_address(self):
        numeric = {int(name) for name in os.listdir(self.site) if name.isdigit()}
        self.assertEqual(numeric, set(self.episodes))

    def test_sitemap_and_feed_do_not_list_short_links(self):
        short = re.compile(re.escape(BASE) + r"\d+/?(?![\w.%-])")
        for name in ("sitemap.xml", "index.xml"):
            self.assertIsNone(short.search(read(os.path.join(self.site, name))), name)


if __name__ == "__main__":
    unittest.main()
