import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_amazon  # noqa: E402
import check_episodes  # noqa: E402
import check_site  # noqa: E402

TAG = "?tag=pointerpodc09-21"


class Urls(unittest.TestCase):
    def test_accepted(self):
        for url in ("https://www.amazon.it/dp/1783253061" + TAG,
                    "https://www.amazon.com/b?node=1&tag=pointerpodc09-21",
                    "https://www.amazon.com/b?node=1&amp;tag=pointerpodc09-21",
                    "https://music.amazon.it/podcasts/x" + TAG,
                    "https://www.amazon.com/b?node=1&amp;amp;tag=pointerpodc09-21",
                    "https://amzn.to/4cQOJww",
                    "https://link.amazon/A09Rq9L26",
                    "https://aws.amazon.com/it/braket/",
                    "https://m.media-amazon.com/images/I/a.jpg",
                    "https://example.org/amazon.it/dp/1"):
            with self.subTest(url):
                self.assertEqual(check_amazon.problems("[x](%s)" % url), [])

    def test_refused(self):
        for url in ("https://www.amazon.it/dp/1783253061",
                    "http://amazon.com/dp/1",
                    "//www.amazon.de/dp/1",
                    "www.amazon.co.uk/dp/1",
                    "https://www.amazon.it/dp/1?tag=pointerpodc04-21",
                    "https://www.amazon.it/dp/1?tag=pointerpodc09-21x",
                    "https://www.amazon.it/dp/1?tag=pointerpodc09-21&tag=other-21",
                    "https://www.amazon.it/dp/1#tag=pointerpodc09-21",
                    "https://amzn.to/abc",
                    "https://amzn.eu/d/abc",
                    "https://a.co/d/abc",
                    "https://link.amazon/unknown"):
            for text in ("[x](%s)" % url, '<a href="%s">x</a>' % url, 'url: "%s"' % url):
                with self.subTest(text):
                    found = check_amazon.problems(text)
                    self.assertEqual(len(found), 1, found)
                    self.assertIn(url, found[0])

    def test_punctuation_after_a_link_is_not_part_of_it(self):
        self.assertEqual(check_amazon.problems("Vedi https://amzn.to/4cQOJww."), [])
        self.assertEqual(check_amazon.problems("**https://www.amazon.it/dp/1%s**" % TAG), [])


class Repository(unittest.TestCase):
    def test_every_amazon_link_in_the_sources_carries_the_store_id(self):
        self.assertEqual(check_amazon.check_paths(check_amazon.default_paths(ROOT)), [])

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "index.md")
            for url, status in (("https://amzn.to/abc", 1), ("https://amzn.to/4cQOJww", 0)):
                with open(path, "w", encoding="utf-8") as f:
                    f.write("[x](%s)\n" % url)
                run = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "check_amazon.py"), path],
                                     capture_output=True, text=True)
                self.assertEqual(run.returncode, status, run.stdout + run.stderr)


class Episodes(unittest.TestCase):
    def errors(self, body="", front=""):
        with tempfile.TemporaryDirectory() as root:
            folder = os.path.join(root, "content", "post", "about")
            os.makedirs(folder)
            path = os.path.join(folder, "index.md")
            with open(path, "w", encoding="utf-8") as f:
                f.write("---\ntype: post\n%s---\n%s\n" % (front, body))
            return check_episodes.check_file(path, root)[0]

    def test_notes_and_product_are_checked(self):
        for errors in (self.errors(body="[x](https://amzn.to/abc)"),
                       self.errors(front='product:\n  - name: x\n    url: "https://amzn.to/abc"\n')):
            self.assertEqual(len(errors), 1)
            self.assertIn("amzn.to/abc", errors[0])

    def test_code_is_ignored(self):
        self.assertEqual(self.errors(body="`https://amzn.to/abc`"), [])


class BuiltSite(unittest.TestCase):
    def problems(self, name, text):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            return check_site.amazon_links(d)

    def test_pages_and_feed_are_checked(self):
        for name in ("index.xml", "post/1/index.html"):
            with self.subTest(name):
                self.assertEqual(len(self.problems(name, '<a href="https://amzn.to/abc">x</a>')), 1)

    def test_pages_copied_from_static_are_left_alone(self):
        # A made-up repository, so the test does not depend on which old copies static/ still holds.
        with tempfile.TemporaryDirectory() as repo:
            os.makedirs(os.path.join(repo, "static", "old"))
            with open(os.path.join(repo, "static", "old", "index.html"), "w", encoding="utf-8") as f:
                f.write("old")
            with mock.patch.object(check_site, "REPO_ROOT", repo):
                self.assertEqual(self.problems("old/index.html", '<a href="https://amzn.to/abc">x</a>'), [])


if __name__ == "__main__":
    unittest.main()
