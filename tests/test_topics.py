"""Episode topics: data/topics.json is the only list of the tags an episode may use, and
each one has a public page at /tags/<slug>/.

Set SITE_DIR to check an existing build instead of building one. The tests on the built
site are skipped if the site cannot be built here.
"""
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# This topic was published before the list existed, with its own feed.
WITH_FEED = "quantum-computing"


def topics():
    return json.loads((ROOT / "data" / "topics.json").read_text(encoding="utf-8"))


def tags_of(path):
    """The tags in the YAML front matter of a content file, as an inline or a block list."""
    text = path.read_text(encoding="utf-8-sig")
    matter = re.match(r"---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(\r?\n|$)", text, re.S)
    if not matter:
        return []
    lines = matter.group(1).splitlines()
    for number, line in enumerate(lines):
        found = re.match(r"""["']?tags["']?[ \t]*:(.*)$""", line, re.I)
        if not found:
            continue
        value = found.group(1).strip()
        if value:
            tags = json.loads(value)  # write them as tags: ["One", "Two"]
            if not isinstance(tags, list):
                raise ValueError("tags is not a list")
            return tags
        tags = []
        for item in lines[number + 1:]:
            entry = re.match(r"""[ \t]*-[ \t]+(["']?)(.*?)\1[ \t]*$""", item)
            if not entry:
                break
            tags.append(entry.group(2))
        return tags
    return []


class TopicList(unittest.TestCase):
    def test_each_topic_has_a_name_a_slug_and_a_description(self):
        for topic in topics():
            with self.subTest(topic=topic):
                self.assertEqual(set(topic), {"name", "slug", "description"})
                self.assertTrue(topic["name"].strip() and topic["description"].strip())
                self.assertRegex(topic["slug"], r"^[a-z0-9]+(-[a-z0-9]+)*$")

    def test_names_and_slugs_are_unique(self):
        for key in ("name", "slug"):
            values = [topic[key].lower() for topic in topics()]
            self.assertEqual(len(values), len(set(values)), key)

    def test_every_tag_in_the_content_is_in_the_list(self):
        allowed = {topic["name"] for topic in topics()}
        tagged = 0
        for path in sorted((ROOT / "content").rglob("*.md")):
            with self.subTest(path=str(path.relative_to(ROOT))):
                tags = tags_of(path)
                tagged += bool(tags)
                self.assertEqual([t for t in tags if t not in allowed], [], "not in data/topics.json")
                self.assertEqual(len(tags), len(set(tags)), "the same tag twice")
        self.assertGreater(tagged, 300)


class TopicPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        site = os.environ.get("SITE_DIR")
        if not site:
            if not shutil.which("hugo"):
                raise unittest.SkipTest("hugo is not installed")
            if not (ROOT / "themes" / "hugo-theme-stack-podcast" / "layouts").is_dir():
                raise unittest.SkipTest("the theme submodule is not checked out")
            tmp = tempfile.TemporaryDirectory(prefix="site-topics-")
            cls.addClassCleanup(tmp.cleanup)
            site = str(Path(tmp.name, "site"))
            subprocess.run(["hugo", "--source", str(ROOT), "--destination", site,
                            "--cacheDir", str(Path(tmp.name, "cache"))],
                           check=True, capture_output=True)
        cls.site = Path(site)

    def page(self, path):
        return html.unescape((self.site / path / "index.html").read_text(encoding="utf-8"))

    def test_every_topic_has_a_page_with_its_name_and_description(self):
        used = {tag for path in (ROOT / "content").rglob("*.md") for tag in tags_of(path)}
        for topic in topics():
            with self.subTest(slug=topic["slug"]):
                page = self.page("tags/%s" % topic["slug"])
                self.assertIn('<h1 class="section-term">%s</h1>' % topic["name"], page)
                self.assertIn('<h2 class="section-description">%s</h2>' % topic["description"], page)
                self.assertIn('<meta name=\'description\' content=\'%s\'>' % topic["description"], page)
                self.assertRegex(page, r"<title>(Tag: )?%s( \| PointerPodcast)?</title>"
                                 % re.escape(topic["name"]))
                if topic["name"] in used:
                    self.assertIn("<article", page)

    def test_there_are_no_other_topic_pages(self):
        folders = {p.name for p in (self.site / "tags").iterdir() if p.is_dir()}
        self.assertEqual(folders - {"page"}, {topic["slug"] for topic in topics()})

    def test_every_link_to_a_topic_leads_to_a_page(self):
        linked = set()
        for path in ("", "tags", "post"):
            linked.update(re.findall(r'href="?(/tags/[^"/ >]+/)', self.page(path)))
        self.assertTrue(linked)
        self.assertEqual([p for p in sorted(linked)
                          if p != "/tags/page/" and not (self.site / p[1:] / "index.html").is_file()], [])

    def test_new_topics_publish_no_copy_of_the_podcast_feed(self):
        feeds = sorted(p.parent.name for p in (self.site / "tags").glob("*/index.xml"))
        self.assertEqual(feeds, [WITH_FEED])

    def test_tags_do_not_reach_the_podcast_feed(self):
        feed = (self.site / "index.xml").read_text(encoding="utf-8")
        self.assertNotIn("<category", feed)


if __name__ == "__main__":
    unittest.main()
