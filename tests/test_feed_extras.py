"""Video embeds and links to listen to our show elsewhere stay on the website and out of the feed."""
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_site  # noqa: E402

CONFIG = ("baseURL = 'https://example.org/'\n[params.podcast]\nhosting = 'https://example.org/'\n"
          "[markup.goldmark.renderer]\nunsafe = true\n")
SPOTIFY = "https://open.spotify.com/show/3XmDzcZv4rCIx1VpWrbrkh"
APPLE = "https://podcasts.apple.com/it/podcast/pointerpodcast/id1465505870"
AMAZON = "https://music.amazon.it/podcasts/1f42f647-0aca-4c67-95d8-ac7bd5a87fe2"
SUPPORT = '<h2 id="supporta-il-pointerpodcast">'
# The paragraph with the link to the episode page, tagged so that visits from the feed can be told apart.
LINK = re.compile(r'<p>Note e link della puntata sul sito: <a href="(https://example\.org/episode/\d+/)'
                  r'\?utm_source=podcast-feed&amp;utm_medium=rss">\1</a></p>\n?')
VIDEO = '<iframe src="https://www.youtube.com/embed/abc" allowfullscreen=""></iframe>'

# name: (Markdown of the episode, HTML expected in the feed)
REMOVED = {
    "video": (f"<p>{VIDEO}</p>\n\n<p>Dopo</p>", "<p>Dopo</p>"),
    "video in a wrapper": (f'<div class="video-wrapper">\n{VIDEO}\n</div>\n\n<p>Dopo</p>', "<p>Dopo</p>"),
    "lead-in": (f"Ascolta la puntata su [Apple Podcast]({APPLE}) o su [Spotify]({SPOTIFY})!\n\nDopo", "<p>Dopo</p>"),
    "short lead-ins": (f"Ascoltaci su [Apple Podcast]({APPLE}), [Spotify]({SPOTIFY})\n\n"
                       f"Ci trovi su [Spotify]({SPOTIFY}) | [Amazon Music]({AMAZON}).\n\nDopo", "<p>Dopo</p>"),
    "icons": (f"[![Spotify](/s.svg)]({SPOTIFY}) [![Apple](/a.svg)]({APPLE})\n\nDopo", "<p>Dopo</p>"),
    "list items": (f"- Uno\n- [Spotify]({SPOTIFY})\n- [Ascoltaci su Apple Podcast]({APPLE})\n- Due",
                   "<ul>\n<li>Uno</li>\n<li>Due</li>\n</ul>"),
    "loose list items": (f"- Uno\n\n- [Spotify]({SPOTIFY})\n\n- Due",
                         "<ul>\n<li>\n<p>Uno</p>\n</li>\n<li>\n<p>Due</p>\n</li>\n</ul>"),
    "list with its heading": (f"### Ascoltaci\n\n- [Spotify]({SPOTIFY})\n\n## Note",
                              '<h2 id="note">Note</h2>'),
    "list before other text": (f"## Link\n\n- [Spotify]({SPOTIFY})\n\nGrazie!",
                               '<h2 id="link">Link</h2>\n<p>Grazie!</p>'),
    "variants": (f"- [Spotify]({SPOTIFY.replace('https', 'http')}?si=1)\n"
                 f"- [Spotify]({SPOTIFY.replace('show', 'intl-it/show')})\n"
                 "- [Apple Podcasts](https://podcasts.apple.com/us/podcast/id1465505870?l=it&mt=2)\n"
                 "- [Apple Podcast](https://itunes.apple.com/it/podcast/x/id1465505870)\n- Uno",
                 "<ul>\n<li>Uno</li>\n</ul>"),
    "listen next to a review": (f"Ascoltaci su [Spotify]({SPOTIFY})!\n\nGrazie per ogni recensione.",
                                "<p>Grazie per ogni recensione.</p>"),
}
REVIEW_ITEMS = (f'<ul>\n<li><a href="{SPOTIFY}">%sSpotify</a></li>\n'
                f'<li><a href="{APPLE}">%sApple Podcast</a></li>\n</ul>')
ASK = "Lascia una recensione su "
# Links that ask for a review are not touched.
REVIEWS = {
    "review in the link": (f"- [{ASK}Spotify]({SPOTIFY})\n- [{ASK}Apple Podcast]({APPLE})", REVIEW_ITEMS % (ASK, ASK)),
    "review in the heading": (f"### Recensioni\n\n- [Spotify]({SPOTIFY})\n- [Apple Podcast]({APPLE})",
                              '<h3 id="recensioni">Recensioni</h3>\n' + REVIEW_ITEMS % ("", "")),
    "review in the lead-in": (f"Lasciateci una recensione:\n\n- [Spotify]({SPOTIFY})\n- [Apple Podcast]({APPLE})",
                              "<p>Lasciateci una recensione:</p>\n" + REVIEW_ITEMS % ("", "")),
    "review in the item": (f"- Una recensione su [Spotify]({SPOTIFY})",
                           f'<ul>\n<li>Una recensione su <a href="{SPOTIFY}">Spotify</a></li>\n</ul>'),
    "review in the sentence": (f"Ascoltaci e lascia una recensione su [Spotify]({SPOTIFY})!",
                               f'<p>Ascoltaci e lascia una recensione su <a href="{SPOTIFY}">Spotify</a>!</p>'),
}
KEPT = {
    "other show": "https://open.spotify.com/show/5sEto8EKtIeEC4QkgBYmPi",
    "other Apple show": "https://podcasts.apple.com/us/podcast/stardust-podcast/id1610918573",
    "one episode": APPLE + "?i=1000633105270",
    "one episode, later parameter": APPLE + "?l=it&i=1000633105270",
    "playlist": "https://open.spotify.com/playlist/6nowI30i78KAf75GJUOfz0",
    "video link": "https://www.youtube.com/watch?v=abc",
    "Telegram": "https://t.me/pointerpodcastgruppo",
}


@unittest.skipUnless(shutil.which("hugo"), "hugo is not installed")
class FeedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        episodes = {name: source for name, (source, _) in {**REMOVED, **REVIEWS}.items()}
        episodes.update({name: f"- [Link]({url})" for name, url in KEPT.items()})
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "layouts"))
            os.makedirs(os.path.join(d, "content", "episode"))
            shutil.copy(os.path.join(ROOT, "layouts", "rss.xml"), os.path.join(d, "layouts"))
            shutil.copytree(os.path.join(ROOT, "layouts", "partials", "description"),
                            os.path.join(d, "layouts", "partials", "description"))
            shutil.copytree(os.path.join(ROOT, "layouts", "partials", "episode"),
                            os.path.join(d, "layouts", "partials", "episode"))
            shutil.copytree(os.path.join(ROOT, "data"), os.path.join(d, "data"))
            with open(os.path.join(d, "hugo.toml"), "w", encoding="utf-8") as f:
                f.write(CONFIG)
            for number, (name, source) in enumerate(episodes.items()):
                with open(os.path.join(d, "content", "episode", f"{number}.md"), "w", encoding="utf-8") as f:
                    f.write(f"---\ntitle: '{name}'\ndate: 2020-01-01\n---\n{source}\n")
            out = os.path.join(d, "public")
            subprocess.run(
                ["hugo", "--source", d, "--destination", out, "--cacheDir", os.path.join(d, "cache")],
                check=True, capture_output=True)
            # The support section and the contacts follow the notes on every item.
            items = list(ET.parse(os.path.join(out, "index.xml")).iter("item"))
            # Every item starts its notes with a link to the episode page: kept apart from the rest.
            cls.links = {item.findtext("title").lower(): LINK.search(item.findtext("description")) for item in items}
            cls.found = {item.findtext("title").lower():
                         LINK.sub("", item.findtext("description")).split(SUPPORT)[0].strip() for item in items}
            cls.problems = check_site.feed_extras(out)

    def test_extras_are_removed_without_leftovers(self):
        for name, (_, expected) in REMOVED.items():
            with self.subTest(name):
                self.assertEqual(self.found[name.lower()], expected)

    def test_review_links_are_kept(self):
        for name, (_, expected) in REVIEWS.items():
            with self.subTest(name):
                self.assertEqual(self.found[name.lower()], expected)

    def test_other_links_are_kept(self):
        for name, url in KEPT.items():
            with self.subTest(name):
                self.assertEqual(self.found[name.lower()],
                                 f'<ul>\n<li><a href="{html.escape(url)}">Link</a></li>\n</ul>')

    def test_every_item_links_to_its_episode_page(self):
        for name, match in self.links.items():
            with self.subTest(name):
                self.assertIsNotNone(match)

    def test_the_result_passes_the_site_check(self):
        self.assertEqual(self.problems, [])


class FeedExtrasCheckTest(unittest.TestCase):
    def problems(self, description):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "index.xml"), "w", encoding="utf-8") as f:
                f.write("<rss><channel><item><title>e</title><description>%s</description></item></channel></rss>"
                        % html.escape(description))
            return check_site.feed_extras(d)

    def test_video_embeds_fail(self):
        for embed in (VIDEO, "<iframe\nsrc='//player.vimeo.com/video/1'></iframe>", '<video src="a.mp4"></video>'):
            with self.subTest(embed):
                self.assertEqual(len(self.problems(embed)), 1)

    def test_links_to_our_show_fail(self):
        for url in (SPOTIFY, SPOTIFY + "?si=1", SPOTIFY.replace("show", "embed/show"), APPLE, APPLE + "?mt=2", AMAZON,
                    "http://itunes.apple.com/us/podcast/id1465505870"):
            with self.subTest(url):
                self.assertEqual(len(self.problems(f'<a href="{url}">x</a>')), 1)

    def test_listen_links_next_to_a_review_fail(self):
        for listen in (f'Ascoltaci su <a href="{SPOTIFY}">Spotify</a>', f'<a href="{APPLE}">Ascolta su Apple</a>'):
            with self.subTest(listen):
                self.assertEqual(len(self.problems(f"<p>Lascia una recensione!</p><p>{listen}</p>")), 1)

    def test_review_links_pass(self):
        for name, (_, description) in REVIEWS.items():
            with self.subTest(name):
                self.assertEqual(self.problems(description), [])

    def test_other_links_pass(self):
        for url in KEPT.values():
            with self.subTest(url):
                self.assertEqual(self.problems(f'<a href="{html.escape(url)}">x</a>'), [])


if __name__ == "__main__":
    unittest.main()
