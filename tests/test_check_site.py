"""Unit tests for scripts/check_site.py."""
import html
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_site.py"
spec = importlib.util.spec_from_file_location("check_site", SCRIPT)
check_site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_site)

LINE = "Un'intervista lunga abbastanza da superare la soglia: \"A & B\" <ecco>, c'è tutto."


H2 = '<h2 id="%s">x</h2>'
DESCRIPTION, NOTES, SUPPORT, CONTACTS = (H2 % i for i in (
    "descrizione", "note-puntata", "supporta-il-pointerpodcast", "i-nostri-contatti"))
LISTEN = '<div class="pp-listen"></div>'


class StructureCheckTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name)

    def problems(self, page=None, feed=None):
        page = "".join([DESCRIPTION, LISTEN, NOTES, SUPPORT, CONTACTS]) if page is None else page
        feed = "<p>x</p>" + SUPPORT + CONTACTS if feed is None else feed
        (self.site / "p" / "uno").mkdir(parents=True, exist_ok=True)
        (self.site / "p" / "uno" / "index.html").write_text(
            '<body><div data-pp-scope="card"></div>%s</body>' % page, encoding="utf-8")
        (self.site / "index.xml").write_text(
            "<rss><channel><item><title>Uno</title><description>%s</description></item></channel></rss>"
            % html.escape(feed), encoding="utf-8")
        return check_site.c17(str(self.site))

    def test_the_expected_structure(self):
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.problems(page=LISTEN + SUPPORT + CONTACTS), [])  # no description, no notes

    def test_missing_repeated_or_misplaced_sections(self):
        for page in (LISTEN + CONTACTS, LISTEN + SUPPORT, SUPPORT + CONTACTS,
                     LISTEN + SUPPORT + SUPPORT + CONTACTS, LISTEN + CONTACTS + SUPPORT,
                     NOTES + LISTEN + SUPPORT + CONTACTS):
            with self.subTest(page):
                self.assertTrue(self.problems(page=page))

    def test_a_player_outside_p_is_not_an_episode_page(self):
        (self.site / "index.html").write_text('<body><div data-pp-scope="card"></div></body>', encoding="utf-8")
        self.assertEqual(self.problems(), [])

    def test_the_feed(self):
        for feed in ("<p>x</p>", SUPPORT + SUPPORT + CONTACTS, LISTEN + SUPPORT + CONTACTS,
                     "<p>Ascoltaci anche su</p>" + SUPPORT + CONTACTS):
            with self.subTest(feed):
                self.assertTrue(self.problems(feed=feed))


class TranscriptCheckTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name, "repo")
        self.site = Path(tmp.name, "site")
        patch = mock.patch.object(check_site, "REPO_ROOT", str(self.repo))
        patch.start()
        self.addCleanup(patch.stop)
        self.episode("uno", "date: 2020-01-01", built=True)

    def episode(self, name, extra, built):
        post = self.repo / "content" / "post" / name
        post.mkdir(parents=True)
        (post / "index.md").write_text("---\npodcast: a.mp3\n%s\n---\n" % extra, encoding="utf-8")
        folders = [post, self.site / "p" / name] if built else [post]
        for folder in folders:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "transcript.json").write_text(json.dumps([[0, LINE]]), encoding="utf-8")

    def test_drafts_and_future_episodes_are_not_expected_in_the_build(self):
        self.episode("bozza", "date: 2020-01-01\ndraft: true", built=False)
        self.episode("domani", 'date: "2999-01-01"', built=False)
        self.assertEqual(check_site.c6(str(self.site)), [])
        self.assertEqual(check_site.episode_count(), 1)

    def test_finds_transcript_text_escaped_in_the_feed_or_search_index(self):
        (self.site / "search").mkdir()
        (self.site / "index.xml").write_text("<rss>%s</rss>" % html.escape(LINE), encoding="utf-8")
        (self.site / "search" / "index.json").write_text(json.dumps([{"content": LINE}]), encoding="utf-8")
        found = check_site.c6(str(self.site))
        self.assertEqual(len(found), 2, found)


def card(url, transcript=False):
    extra = ' data-transcript="%stranscript.json"' % url if transcript else ""
    button = '<button data-pp-action="drawer">' if transcript else ""
    return '<div data-pp-scope="card" data-url="%s"%s>%s</div>' % (url, extra, button)


class HomePlayerCheckTest(unittest.TestCase):
    """The home has one player, for the featured episode; other list pages have none."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name, "repo")
        self.site = Path(tmp.name, "site")
        patch = mock.patch.object(check_site, "REPO_ROOT", str(self.repo))
        patch.start()
        self.addCleanup(patch.stop)
        post = self.repo / "content" / "post" / "uno"
        post.mkdir(parents=True)
        (post / "index.md").write_text("---\npodcast: a.mp3\ndate: 2020-01-01\n---\n", encoding="utf-8")
        self.page("p/uno", card("/p/uno/", transcript=True))
        (self.site / "p" / "uno" / "transcript.json").write_text('[[0, "a"]]', encoding="utf-8")

    def page(self, folder, content):
        path = self.site / folder
        path.mkdir(parents=True, exist_ok=True)
        (path / "index.html").write_text(
            '<body><script src="https://cloud.umami.is/script.js"></script>'
            '%s<audio id="pp-audio"></audio></body>' % content,
            encoding="utf-8")

    def test_one_featured_player_on_the_home_is_allowed(self):
        self.page("", card("/p/uno/", transcript=True))
        self.page("page/2", "")
        self.assertEqual(check_site.c7(str(self.site)), [])
        self.assertEqual(check_site.c8(str(self.site)), [])

    def test_the_old_plausible_script_fails(self):
        self.page("", card("/p/uno/", transcript=True) + '<script src="plausible.js"></script>')
        self.assertIn("index.html: old Plausible script still present", check_site.c7(str(self.site)))

    def test_the_home_needs_its_featured_player(self):
        self.page("", "")
        self.assertIn("index.html", " ".join(check_site.c7(str(self.site))))

    def test_two_players_on_the_home_are_refused(self):
        self.page("", card("/p/uno/") * 2)
        self.assertIn("index.html", " ".join(check_site.c7(str(self.site))))

    def test_other_list_pages_cannot_have_a_player(self):
        self.page("", card("/p/uno/", transcript=True))
        self.page("page/2", card("/p/uno/", transcript=True))
        self.assertIn("page/2", " ".join(check_site.c7(str(self.site))))

    def test_the_home_player_needs_the_transcript_button_of_its_episode(self):
        self.page("", card("/p/uno/"))
        self.assertIn("index.html", " ".join(check_site.c8(str(self.site))))


def scoped(scope, url="/p/uno/", src="https://x/uno.mp3", transcript=""):
    return ('<div data-pp-scope="%s" data-url="%s" data-src="%s" data-title="Uno" data-art="/a.png" '
            'data-duration="00:10:00"%s>' % (scope, url, src, transcript))


def list_card(**kwargs):
    return ('<article><div class="pp-card pp-card--list">%s<span>Durata 00:10:00</span>'
            '<button data-pp-action="toggle"></button></div>'
            '<a class="pp-btn pp-card__open" href="/p/uno/">Apri</a></div></article>'
            % scoped("list", **kwargs))


class HomeListCardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name)
        self.write("p/uno", scoped("card") + "</div>")

    def write(self, folder, body):
        (self.site / folder).mkdir(parents=True, exist_ok=True)
        (self.site / folder / "index.html").write_text("<body>%s</body>" % body, encoding="utf-8")

    def problems(self, body, folder="page/2"):
        self.write(folder, body)
        return check_site.c18(str(self.site))

    def test_a_card_that_plays_and_opens_its_episode(self):
        self.assertEqual(self.problems(list_card()), [])

    def test_cards_that_are_wrong(self):
        good = list_card()
        for body in ('<article><div class="pp-card pp-card--list"></div></article>',
                     list_card(src="https://x/due.mp3"),
                     list_card(transcript=' data-transcript="/p/uno/transcript.json"'),
                     good.replace('<button data-pp-action="toggle"></button>', ""),
                     good.replace("Durata 00:10:00", ""),
                     good.replace("</article>", '<a href="/p/uno/#note-puntata">Note</a></article>')):
            with self.subTest(body):
                self.assertTrue(self.problems(body))

    def test_a_post_without_audio_has_no_play_button(self):
        self.write("p/testo", "<p>x</p>")
        text = ('<article><div class="pp-card pp-card--list"></div>'
                '<a class="pp-card__open" href="/p/testo/">Apri</a></article>')
        self.assertEqual(self.problems(list_card() + text), [])

    def test_the_transcript_button_check_reads_only_the_episode_card(self):
        self.write("p/uno", scoped("card") + "</div>")
        self.write("p/due", scoped("card", url="/p/due/", transcript=' data-transcript="/p/due/transcript.json"')
                   + '<button data-pp-action="drawer"></button></div>')
        (self.site / "p" / "due" / "transcript.json").write_text("[]", encoding="utf-8")
        self.write("", scoped("card") +"</div>" + list_card(transcript=' data-transcript="/p/due/transcript.json"'))
        self.assertEqual(check_site.c8(str(self.site)), [])


if __name__ == "__main__":
    unittest.main()
