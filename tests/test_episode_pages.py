"""Build the real layouts and theme with made-up content and read the result."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_site

SITE = "https://pointerpodcast.it"
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}


class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs), parent, []

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def find(self, tag=None, cls=None):
        return [n for n in self.walk() if (tag is None or n.tag == tag)
                and (cls is None or cls in (n.attrs.get("class") or "").split())]

    @property
    def text(self):
        return "".join(c if isinstance(c, str) else c.text for c in self.children).strip()


class Tree(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.root = self.node = Node("root", [])
        with open(path, encoding="utf-8") as handle:
            self.feed(handle.read())

    def handle_starttag(self, tag, attrs):
        child = Node(tag, attrs, self.node)
        self.node.children.append(child)
        if tag not in VOID:
            self.node = child

    def handle_startendtag(self, tag, attrs):
        self.node.children.append(Node(tag, attrs, self.node))

    def handle_endtag(self, tag):
        node = self.node
        while node.parent and node.tag != tag:
            node = node.parent
        if node.parent:
            self.node = node.parent

    def handle_data(self, data):
        self.node.children.append(data)


BLOCK = """|
  🤖 L'inizio con <b>tag</b> & "virgolette".

  📝 Secondo paragrafo.

  👀 Terzo paragrafo.
"""
PARAGRAPHS = ["🤖 L'inizio con <b>tag</b> & \"virgolette\".", "📝 Secondo paragrafo.", "👀 Terzo paragrafo."]

EPISODES = {
    1: (None, None),
    2: ('"Prima riga &amp; basta.&nbsp; <br> Seconda riga."', None),
    3: ('"Una sola riga."', None),
    4: ('"Video sbagliato."', "https://vimeo.com/12345678901"),
    5: ('"Diretta."', "https://www.youtube.com/live/liveVideo_5?si=abc"),
    6: ('"Breve."', "https://youtu.be/shortVid-06?t=10"),
    7: (BLOCK, "https://www.youtube.com/watch?v=watchVid_07&t=5s"),
}


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


@unittest.skipUnless(shutil.which("hugo"), "hugo is not installed")
class EpisodePagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = cls.tmp.name
        content = os.path.join(tmp, "content")
        for number, (description, youtube) in EPISODES.items():
            lines = ["---", f'title: "Pointer[{number}]: prova"', f"date: 2020-01-0{number}",
                     "type: episode", f"episode: {number}", f"podcast: pointer{number}.mp3",
                     "podcast_bytes: 100", f"artwork: pp{number}.png", "duration: 00:45:0" + str(number)]
            if description is not None:
                lines.append("description: " + description.rstrip("\n"))
            if youtube:
                lines.append(f"youtube: {youtube}")
            write(os.path.join(content, "post", str(number), "index.md"),
                  "\n".join(lines) + "\n---\nNote della puntata.\n")
        write(os.path.join(content, "post", "7", "transcript.json"), '[[0, "Ciao a tutti."]]')
        # A newer post that is not an episode, and a guest with a YouTube channel.
        write(os.path.join(content, "post", "news", "index.md"),
              '---\ntitle: "Notizia"\ndate: 2020-02-01\n---\nTesto.\n')
        write(os.path.join(content, "page", "guests", "ada", "ada.md"),
              '---\ntitle: "Ada"\ntype: guests\nslug: guests/ada\nlayout: guestPage\n'
              'youtube: https://www.youtube.com/@ada\n---\n')
        os.makedirs(os.path.join(tmp, "static"))
        override = os.path.join(tmp, "override.toml")
        write(override, f"staticDir = '{tmp}/static'\n")
        cls.public = os.path.join(tmp, "public")
        subprocess.run(
            ["hugo", "--source", ROOT, "--contentDir", content, "--destination", cls.public,
             "--config", f"{ROOT}/config.toml,{override}", "--noBuildLock",
             "--cacheDir", os.path.join(tmp, "cache")],
            env={**os.environ, "HUGO_RESOURCEDIR": os.path.join(tmp, "resources")},
            check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def page(self, *parts):
        return Tree(os.path.join(self.public, *parts, "index.html")).root

    def titles(self, node):
        return [h.text for h in node.find("h2", "article-title")]

    # Home

    def test_newest_episode_is_featured_on_the_first_page(self):
        (featured,) = self.page().find(cls="pp-featured")
        self.assertEqual(featured.find(cls="pp-featured__title")[0].text, "Pointer[7]: prova")
        self.assertIn("00:45:07", featured.text)
        (description,) = featured.find(cls="pp-description")
        self.assertEqual(" ".join(description.text.split()), " ".join(PARAGRAPHS))
        self.assertEqual(featured.find("img")[0].attrs["src"], "/artworks/pp7.png")
        links = {a.attrs["href"]: a.text for a in featured.find("a")}
        self.assertIn("/p/pointer7-prova/", links)
        self.assertIn("Vai alla puntata", links.values())

    def test_featured_episode_uses_the_shared_player(self):
        (featured,) = self.page().find(cls="pp-featured")
        (card,) = featured.find(cls="pp-card")
        (episode,) = self.page("p", "pointer7-prova").find(cls="pp-card")
        # Same data as on the episode page, so the player treats them as one episode.
        for name in ("data-pp-scope", "data-url", "data-src", "data-title", "data-art",
                     "data-duration", "data-transcript"):
            self.assertEqual(card.attrs.get(name), episode.attrs.get(name), name)
        self.assertEqual(card.attrs["data-pp-scope"], "card")
        self.assertTrue(card.attrs["data-src"].endswith(".r2.dev/pointer7.mp3"))
        actions = {b.attrs.get("data-pp-action") for b in card.find("button")}
        self.assertEqual(actions, {"back", "toggle", "fwd", "drawer", "overlay"})
        (drawer,) = card.find(cls="pp-drawer")
        self.assertIn("hidden", drawer.attrs)
        self.assertEqual([a.attrs.get("id") for a in self.page().find("audio")], ["pp-audio"])

    def test_the_home_has_one_player_and_only_on_the_first_page(self):
        def cards(page):
            return [n for n in page.walk() if n.attrs.get("data-pp-scope") == "card"]
        self.assertEqual(len(cards(self.page())), 1)
        self.assertEqual(cards(self.page("page", "2")), [])

    def test_player_checks_accept_the_featured_player(self):
        with mock.patch.object(check_site, "REPO_ROOT", self.tmp.name):
            self.assertEqual(check_site.c7(self.public), [])
            self.assertEqual(check_site.c8(self.public), [])
            self.assertEqual(check_site.c9(self.public), [])

    def test_featured_episode_is_listed_once_and_nothing_is_lost(self):
        first, second = self.page(), self.page("page", "2")
        (listing,) = first.find("section", "article-list")
        self.assertEqual(self.titles(listing),
                         ["Notizia"] + [f"Pointer[{n}]: prova" for n in (6, 5, 4)])
        self.assertEqual(self.titles(first).count("Pointer[7]: prova"), 0)
        self.assertEqual(self.titles(second), [f"Pointer[{n}]: prova" for n in (3, 2, 1)])
        self.assertEqual(second.find(cls="pp-featured"), [])


if __name__ == "__main__":
    unittest.main()
