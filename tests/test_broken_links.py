"""Links without a proper web address, and dead links to our own site."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import check_episodes  # noqa: E402
import check_links  # noqa: E402
import check_site  # noqa: E402

BAD = (
    "Openrouter.ai",
    "www.example.com/page",
    "discord.superherovalley.fun",
    "someone@example.com",
    "[https://a.example.com](https://a.example.com)",
    "**https://amzn.to/447xa7V**",
    "https://amzn.to/447xa7V**",
    "http://https://haveibeenpwned.com",
    "https://",
    "https://example",
    "htps://example.com",
    "https://exa mple.com",
    "https://pointerpodcast.it/podcast/pointer13-ma-docker-cose/",
    "https://www.pointerpodcast.it/wp-content/uploads/a.jpeg",
)
GOOD = (
    "https://example.com",
    "http://example.com/a_(b)?x[]=1#c",
    "https://web.archive.org/web/2024/https://fortune.com/a/",
    "HTTPS://Example.COM",
    "https://pointerpodcast.it/p/pointer1/",
    "https://pointerpodcast.it/podcast.xml",
    "mailto:someone@example.com",
    "tel:+390000000",
    "/p/pointer1/",
    "#note",
    "//example.com/a.js",
)


class UrlProblem(unittest.TestCase):
    def test_bad(self):
        for url in BAD:
            with self.subTest(url=url):
                self.assertTrue(check_links.url_problem(url))

    def test_good(self):
        for url in GOOD:
            with self.subTest(url=url):
                self.assertIsNone(check_links.url_problem(url))


class EpisodeCheck(unittest.TestCase):
    def test_bad_markdown(self):
        for body in (
            "[a](Openrouter.ai)",
            "- [a](<[https://a.example.com](https://a.example.com)>)",
            "[a]([example.com/x](http://example.com/x))",
            "- [a**](**https://amzn.to/447xa7V**)**",
            '<a href="www.example.com">a</a>',
            "[a]: example.com",
            "![a](http://https://example.com/a.png)",
        ):
            with self.subTest(body=body):
                self.assertTrue(check_episodes.link_problems(body))

    def test_good_markdown(self):
        for body in (
            "[a](https://example.com)",
            '[a](https://example.com "Titolo")',
            "[a](<https://example.com/a b>)",
            "[a](mailto:a@example.com) <a@example.com>",
            "![a](picture.png)",
            "[a [b]](https://example.com/a_(b))",
            "`[a](example.com)`",
            '<a href="https://example.com">a</a>',
            "[^1]: una nota",
        ):
            with self.subTest(body=body):
                self.assertEqual(check_episodes.link_problems(body), [])

    def test_every_published_episode_passes(self):
        for path in check_episodes.all_episodes(check_episodes.REPO_ROOT):
            with self.subTest(path=path):
                _, body = check_episodes.parse(check_episodes.read(path))
                self.assertEqual(check_episodes.link_problems(body), [])


class BuiltSite(unittest.TestCase):
    def build(self, link):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, body in (("index.html", ""), ("p/one/index.html", link), ("p/due è/index.html", "")):
            path = os.path.join(folder.name, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write("<html><body>%s</body></html>" % body)
        return folder.name

    def test_reports_bad_links(self):
        for link in ('<a href="Openrouter.ai">a</a>', "<a href=www.example.com>a</a>",
                     '<img src="http://https://example.com/a.png">',
                     '<a href="https://pointerpodcast.it/p/missing/">a</a>'):
            with self.subTest(link=link):
                problems = check_site.proper_links(self.build(link))
                self.assertEqual(len(problems), 1)
                self.assertIn("one", problems[0])

    def test_accepts_good_links(self):
        for link in ('<a href="https://pointerpodcast.it/p/due%20%C3%A8/#x">a</a>',
                     '<a href="https://pointerpodcast.it">a</a>',
                     '<a href="https://example.com">a</a>'):
            with self.subTest(link=link):
                self.assertEqual(check_site.proper_links(self.build(link)), [])


if __name__ == "__main__":
    unittest.main()
