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


if __name__ == "__main__":
    unittest.main()
