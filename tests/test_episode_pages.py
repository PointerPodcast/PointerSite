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

    # YouTube

    def test_youtube_embed_for_each_url_form(self):
        for number, video in ((7, "watchVid_07"), (6, "shortVid-06"), (5, "liveVideo_5")):
            (frame,) = self.page("p", f"pointer{number}-prova").find("iframe")
            self.assertEqual(frame.attrs["src"], f"https://www.youtube-nocookie.com/embed/{video}")
            self.assertEqual(frame.attrs["loading"], "lazy")
        self.assertEqual(self.page("p", "pointer3-prova").find("iframe"), [])

    def test_invalid_youtube_url_fails_the_site_check(self):
        self.assertEqual(self.page("p", "pointer4-prova").find("iframe"), [])
        problems = check_site.c10(self.public)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("pointer4-prova", problems[0])
        self.assertIn("vimeo.com", problems[0])

    def test_guest_youtube_channel_is_not_an_episode_video(self):
        guest = self.page("guests", "ada")
        self.assertEqual(guest.find("iframe"), [])
        self.assertIn("https://www.youtube.com/@ada", [a.attrs.get("href") for a in guest.find("a")])


if __name__ == "__main__":
    unittest.main()
