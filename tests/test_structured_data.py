"""JSON-LD structured data: check C15, made-up pages built with the real layouts, and the real site."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import check_site

SITE = "https://pointerpodcast.it"
HOSTING = "https://pub-da006a9d0ee0431aa1c63a049ea51ab1.r2.dev/"

# Property names used here, each checked against the vocabulary published by schema.org
# (schemaorg-current-https.jsonld): the type or one of its parents is in domainIncludes.
THING = {"name", "alternateName", "description", "url", "image"}
PROPERTIES = {
    "PodcastSeries": THING | {"webFeed"},
    "PodcastEpisode": THING | {"datePublished", "duration", "episodeNumber", "partOfSeries",
                               "associatedMedia", "contributor", "video"},
    "AudioObject": {"contentUrl", "encodingFormat"},
    "VideoObject": THING | {"embedUrl", "thumbnailUrl"},
    "Person": THING,
}


class LdJson(HTMLParser):
    """The JSON-LD blocks of a page, cut where a browser would cut them."""

    def __init__(self, path):
        super().__init__()
        self.blocks = []
        self.inside = False
        with open(path, encoding="utf-8") as handle:
            self.feed(handle.read())

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("type") == "application/ld+json":
            self.inside = True
            self.blocks.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self.inside = False

    def handle_data(self, data):
        if self.inside:
            self.blocks[-1] += data


def build(test_class, *extra):
    if not shutil.which("hugo"):
        raise unittest.SkipTest("hugo is not installed")
    if not (ROOT / "themes" / "hugo-theme-stack-podcast" / "layouts").is_dir():
        raise unittest.SkipTest("the theme submodule is not checked out")
    tmp = tempfile.mkdtemp(prefix="jsonld-test-")
    test_class.addClassCleanup(shutil.rmtree, tmp, ignore_errors=True)
    site = os.path.join(tmp, "site")
    subprocess.run(["hugo", "--source", str(ROOT), "--destination", site,
                    "--cacheDir", os.path.join(tmp, "cache"), *extra],
                   check=True, capture_output=True)
    return Path(site)


class SchemaAssertions(unittest.TestCase):
    def only(self, path, kind):
        found = [data for data in map(json.loads, LdJson(path).blocks) if data.get("@type") == kind]
        self.assertEqual(len(found), 1, "%s: expected one %s" % (path, kind))
        self.assertEqual(found[0]["@context"], "https://schema.org")
        self.assert_known_properties(found[0])
        return found[0]

    def assert_known_properties(self, value):
        if isinstance(value, list):
            for item in value:
                self.assert_known_properties(item)
        elif isinstance(value, dict):
            names = {key for key in value if not key.startswith("@")}
            self.assertLessEqual(names, PROPERTIES[value["@type"]], value["@type"])
            for name in names:
                self.assertNotIn(value[name], (None, "", [], {}), name)
                self.assert_known_properties(value[name])


FIXTURES = {
    "post/ostile/index.md": r'''---
title: "Un \"titolo\" </script><script>alert(1)</script> 🚀 A&B\nsu due righe"
slug: ostile
description: |
  Primo "paragrafo" 💯 con </script> e A &amp; B,
  <br>Seconda riga.

  Terzo.
date: 2020-03-04
type: episode
episode: 0
podcast: Ostile0.mp3
podcast_bytes: 10
duration: 01:08:09
youtube: https://www.youtube.com/watch?feature=shared&v=abcdefghijk
guests: [{"antonio_gulli": "antonio_gulli.jpg"}, {"nessuno": "nessuno.jpg"}]
---
''',
    "post/scarna/index.md": '''---
title: "Scarna"
description:
date: 2020-03-05
type: episode
podcast: scarna.mp3
podcast_bytes: 10
---
''',
    "post/breve/index.md": '''---
title: "Breve"
description: "%s"
date: 2020-03-06
type: episode
podcast: breve.mp3
podcast_bytes: 10
duration: 00:08:00
youtube: https://youtu.be/ABCDEFGHIJ_?si=x
---
''' % ("parola " * 100),
    "post/diretta/index.md": '''---
title: "Diretta"
date: 2020-03-07
type: episode
podcast: diretta.mp3
podcast_bytes: 10
youtube: https://www.youtube.com/live/abc-efghijk
---
''',
    "post/sbagliata/index.md": '''---
title: "Sbagliata"
date: 2020-03-08
type: episode
podcast: sbagliata.mp3
podcast_bytes: 10
youtube: https://example.com/video
---
''',
    "post/avviso/index.md": '''---
title: "Avviso"
date: 2020-03-09
type: post
---
Non è una puntata.
''',
    "page/guests/antoniogulli/antoniogulli.md": r'''---
title: Antonio Gulli
type: guests
slug: guests/antoniogulli
layout: guestPage
image: guest_images/antonio_gulli.jpg
bio: "Direttore \"R&D\" 🚀"
youtube: https://www.youtube.com/watch?v=abcdefghijk
---
''',
    "page/guests/senzabio/senzabio.md": '''---
title: Senza Bio
type: guests
slug: guests/senzabio
layout: guestPage
image: guest_images/non_esiste.jpg
bio:
---
''',
}


class MadeUpContent(SchemaAssertions):
    @classmethod
    def setUpClass(cls):
        content = tempfile.mkdtemp(prefix="jsonld-content-")
        cls.addClassCleanup(shutil.rmtree, content, ignore_errors=True)
        for name, text in FIXTURES.items():
            path = Path(content, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        cls.site = build(cls, "--contentDir", content)

    def episode(self, slug):
        return self.only(self.site / "p" / slug / "index.html", "PodcastEpisode")

    def test_hostile_text_stays_valid_json_encoded_once(self):
        data = self.episode("ostile")
        self.assertEqual(data["name"], 'Un "titolo" </script><script>alert(1)</script> 🚀 A&B\nsu due righe')
        self.assertEqual(data["description"], 'Primo "paragrafo" 💯 con e A & B,')

    def test_episode_properties(self):
        data = self.episode("ostile")
        self.assertEqual(data["url"], SITE + "/p/ostile/")
        self.assertEqual(data["datePublished"], "2020-03-04")
        self.assertEqual(data["duration"], "PT1H8M9S")
        self.assertEqual(data["episodeNumber"], 0)
        self.assertEqual(data["partOfSeries"]["@type"], "PodcastSeries")
        self.assertEqual(data["partOfSeries"]["url"], SITE + "/")
        self.assertEqual(data["associatedMedia"],
                         {"@type": "AudioObject", "contentUrl": HOSTING + "Ostile0.mp3",
                          "encodingFormat": "audio/mpeg"})

    def test_guests_come_from_the_guest_data_only(self):
        self.assertEqual(self.episode("ostile")["contributor"],
                         [{"@type": "Person", "name": "Antonio Gulli", "url": SITE + "/guests/antoniogulli/"}])

    def test_missing_values_are_left_out(self):
        data = self.episode("scarna")
        for name in ("description", "duration", "episodeNumber", "contributor", "video"):
            self.assertNotIn(name, data)

    def test_long_description_is_shortened_between_words(self):
        description = self.episode("breve")["description"]
        self.assertLessEqual(len(description), 302)
        self.assertRegex(description, r"parola …$")
        self.assertEqual(self.episode("breve")["duration"], "PT8M")

    def test_video_for_each_kind_of_youtube_link(self):
        for slug, video_id in (("ostile", "abcdefghijk"), ("breve", "ABCDEFGHIJ_"),
                               ("diretta", "abc-efghijk")):
            video = self.episode(slug)["video"]
            self.assertEqual(video["@type"], "VideoObject")
            self.assertEqual(video["embedUrl"], "https://www.youtube-nocookie.com/embed/" + video_id)
            self.assertEqual(video["thumbnailUrl"], "https://i.ytimg.com/vi/%s/hqdefault.jpg" % video_id)
        self.assertEqual(self.episode("breve")["video"]["url"], "https://youtu.be/ABCDEFGHIJ_?si=x")

    def test_link_that_is_not_a_youtube_video_gives_no_video(self):
        self.assertNotIn("video", self.episode("sbagliata"))

    def test_post_that_is_not_an_episode_has_no_structured_data(self):
        self.assertEqual(LdJson(self.site / "p" / "avviso" / "index.html").blocks, [])

    def test_guest_page(self):
        data = self.only(self.site / "guests" / "antoniogulli" / "index.html", "Person")
        self.assertEqual(data, {"@context": "https://schema.org", "@type": "Person", "name": "Antonio Gulli",
                                "description": 'Direttore "R&D" 🚀', "url": SITE + "/guests/antoniogulli/",
                                "image": SITE + "/guest_images/antonio_gulli.jpg"})

    def test_guest_page_without_bio_or_photo(self):
        data = self.only(self.site / "guests" / "senzabio" / "index.html", "Person")
        self.assertEqual(sorted(data), ["@context", "@type", "name", "url"])


class RealSite(SchemaAssertions):
    @classmethod
    def setUpClass(cls):
        cls.site = build(cls)

    def test_home(self):
        data = self.only(self.site / "index.html", "PodcastSeries")
        self.assertEqual(data["name"], "PointerPodcast")
        self.assertEqual(data["url"], SITE + "/")
        self.assertEqual(data["webFeed"], SITE + "/index.xml")
        self.assertEqual(data["image"], SITE + "/images/logo_puntata.png")
        self.assertIn("tecnologia", data["description"])

    def test_every_feed_episode_has_the_same_audio_url_in_its_structured_data(self):
        items = ET.parse(self.site / "index.xml").getroot().findall("channel/item")
        self.assertEqual(len(items), check_site.episode_count())
        for item in items:
            link = item.findtext("link")
            path = self.site / check_site.unquote(link[len(SITE) + 1:]) / "index.html"
            data = self.only(path, "PodcastEpisode")
            self.assertEqual(data["url"], link)
            self.assertEqual(data["associatedMedia"]["contentUrl"], item.find("enclosure").get("url"), link)

    def test_every_guest_page_has_a_person(self):
        sources = list((ROOT / "content" / "page" / "guests").glob("*/*.md"))
        # Redirect stubs for old addresses have no <body>.
        pages = [p for p in (self.site / "guests").glob("*/index.html")
                 if "<body" in p.read_text(encoding="utf-8")]
        self.assertGreaterEqual(len(pages), len(sources))
        for page in pages:
            self.only(page, "Person")

    def test_check_c15_passes(self):
        self.assertEqual(check_site.c15(str(self.site)), [])


def page(*blocks, card=False):
    scripts = "".join('<script type="application/ld+json">%s</script>' % block for block in blocks)
    return "<head>%s</head><body>%s</body>" % (scripts, '<div data-pp-scope="card"></div>' if card else "")


SERIES = '{"@type": "PodcastSeries"}'
EPISODE = '{"@type": "PodcastEpisode"}'


class CheckC15(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name, "site")
        patch = mock.patch.object(check_site, "REPO_ROOT", str(Path(tmp.name, "repo")))
        patch.start()
        self.addCleanup(patch.stop)
        self.write("index.html", page(SERIES))
        self.write("p/uno/index.html", page(EPISODE, card=True))

    def write(self, name, text):
        path = self.site / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def check(self):
        return check_site.c15(str(self.site))

    def test_passes(self):
        self.assertEqual(self.check(), [])

    def test_episode_page_without_or_with_broken_json_ld(self):
        for text in (page(card=True), page(SERIES, card=True), page('{"@type": ', card=True),
                     page(EPISODE, "nope", card=True)):
            self.write("p/uno/index.html", text)
            self.assertIn("p/uno/index.html", " ".join(self.check()), text)

    def test_home_without_podcast_series(self):
        self.write("index.html", page())
        self.assertIn("index.html: no PodcastSeries", " ".join(self.check()))

    def test_no_episode_page_at_all(self):
        (self.site / "p" / "uno" / "index.html").unlink()
        self.assertTrue(self.check())


if __name__ == "__main__":
    unittest.main()
