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


def build(tmp):
    """Build the site with the content in tmp/content; return the output folder."""
    os.makedirs(os.path.join(tmp, "static"))
    override = os.path.join(tmp, "override.toml")
    write(override, f"staticDir = '{tmp}/static'\n")
    public = os.path.join(tmp, "public")
    subprocess.run(
        ["hugo", "--source", ROOT, "--contentDir", os.path.join(tmp, "content"), "--destination", public,
         "--config", f"{ROOT}/config.toml,{override}", "--noBuildLock",
         "--cacheDir", os.path.join(tmp, "cache")],
        env={**os.environ, "HUGO_RESOURCEDIR": os.path.join(tmp, "resources")},
        check=True, capture_output=True)
    return public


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
        cls.public = build(tmp)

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
        self.assertEqual(self.paragraphs(featured), PARAGRAPHS)
        self.assertEqual(featured.find("b"), [])
        self.assertEqual(featured.find("img")[0].attrs["src"], "/artworks/pp7.png")
        links = {a.attrs["href"]: a.text for a in featured.find("a")}
        self.assertIn("/p/pointer7-prova/", links)
        self.assertIn("Vai alla puntata", links.values())
        self.assertEqual(links.get("https://www.youtube.com/watch?v=watchVid_07&t=5s"), "Guarda su YouTube")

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

    def paragraphs(self, node):
        (description,) = node.find(cls="pp-description")
        return [p.text for p in description.find("p")]

    # Descriptions

    def test_episode_page_shows_paragraphs_as_text(self):
        page = self.page("p", "pointer7-prova")
        self.assertEqual(self.paragraphs(page), PARAGRAPHS)
        self.assertEqual(page.find(cls="pp-description")[0].find("b"), [])

    def test_br_and_missing_descriptions(self):
        self.assertEqual(self.paragraphs(self.page("p", "pointer2-prova")),
                         ["Prima riga & basta.", "Seconda riga."])
        self.assertEqual(self.page("p", "pointer1-prova").find(cls="pp-description"), [])

    def test_entities_in_old_descriptions_are_not_escaped_twice(self):
        items = ET.parse(os.path.join(self.public, "index.xml")).findall("channel/item")
        (description,) = [i.findtext("description") for i in items
                          if i.findtext("guid") == f"{SITE}/p/pointer2-prova/"]
        self.assertIn("<p>Prima riga &amp; basta.</p>", description)
        self.assertNotIn("nbsp", description)

    def test_meta_tags_are_one_clean_line(self):
        metas = self.page("p", "pointer7-prova").find("meta")
        found = [m.attrs["content"] for m in metas
                 if m.attrs.get("name") in ("description", "twitter:description")
                 or m.attrs.get("property") == "og:description"]
        self.assertEqual(len(found), 3)
        for value in found:
            self.assertEqual(value, " ".join(value.split()))
            self.assertIn("L'inizio", value)
            self.assertIn("\"virgolette\". 📝 Secondo paragrafo. 👀 Terzo", value)

    def test_feed(self):
        items = ET.parse(os.path.join(self.public, "index.xml")).findall("channel/item")
        by_guid = {item.findtext("guid"): item for item in items}
        self.assertEqual(sorted(by_guid), [f"{SITE}/p/pointer{n}-prova/" for n in EPISODES])
        item = by_guid[f"{SITE}/p/pointer7-prova/"]
        self.assertTrue(item.find("enclosure").get("url").endswith(".r2.dev/pointer7.mp3"))
        description = item.findtext("description")
        self.assertTrue(description.startswith(
            "<p>🤖 L&#39;inizio con &lt;b&gt;tag&lt;/b&gt; &amp; &#34;virgolette&#34;.</p>\n"
            "<p>📝 Secondo paragrafo.</p>\n<p>👀 Terzo paragrafo.</p>"), description)
        self.assertIn("Note della puntata.", description)
        for tag in ("summary", "subtitle"):
            value = item.findtext(ITUNES + tag)
            self.assertEqual(value, " ".join(value.split()), tag)
            self.assertIn("L'inizio", value, tag)  # escaped once, not twice
            self.assertNotIn("<p>", value, tag)
        self.assertEqual(by_guid[f"{SITE}/p/pointer1-prova/"].findtext(ITUNES + "summary") or "", "")


@unittest.skipUnless(shutil.which("hugo"), "hugo is not installed")
class FeaturedEpisodeTest(unittest.TestCase):
    """The home when the newest posts have no audio, and featured episodes without a video."""

    def site(self, youtube=None, newer_posts=0):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        posts = os.path.join(tmp.name, "content", "post")
        for number in (1, 2):
            link = f"youtube: {youtube}\n" if youtube and number == 2 else ""
            write(os.path.join(posts, str(number), "index.md"),
                  f'---\ntitle: "Pointer[{number}]: prova"\ndate: 2020-01-0{number}\ntype: episode\n'
                  f"podcast: pointer{number}.mp3\npodcast_bytes: 100\n{link}---\nNote.\n")
        for number in range(1, newer_posts + 1):
            write(os.path.join(posts, f"news{number}", "index.md"),
                  f'---\ntitle: "Notizia {number}"\ndate: 2020-02-0{number}\n---\nTesto.\n')
        return tmp.name, build(tmp.name)

    def test_featured_even_after_a_full_page_of_posts_without_audio(self):
        for newer in (5, 6):
            with self.subTest(newer=newer):
                root, public = self.site(newer_posts=newer)
                first = Tree(os.path.join(public, "index.html")).root
                second = Tree(os.path.join(public, "page", "2", "index.html")).root
                (featured,) = first.find(cls="pp-featured")
                self.assertEqual(featured.find(cls="pp-featured__title")[0].text, "Pointer[2]: prova")
                self.assertEqual(second.find(cls="pp-featured"), [])
                listed = [h.text for page in (first, second) for h in page.find("h2", "article-title")]
                self.assertEqual(listed, [f"Notizia {n}" for n in range(newer, 0, -1)] + ["Pointer[1]: prova"])
                with mock.patch.object(check_site, "REPO_ROOT", root):
                    self.assertEqual(check_site.c7(public), [])

    def test_no_youtube_button_or_description_without_them(self):
        for youtube in (None, "https://vimeo.com/12345678901", "https://www.youtube.com/@pointerpodcast"):
            with self.subTest(youtube=youtube):
                _, public = self.site(youtube=youtube)
                (featured,) = Tree(os.path.join(public, "index.html")).root.find(cls="pp-featured")
                self.assertNotIn("YouTube", featured.text)
                self.assertEqual(featured.find(cls="pp-description"), [])


if __name__ == "__main__":
    unittest.main()
