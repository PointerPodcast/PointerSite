"""The transcript text in the episode page: the Hugo partial and check C13."""
import html
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("check_site", ROOT / "scripts" / "check_site.py")
check_site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_site)

LINES = [[0, "Ciao a tutti, benvenuti."],
         [12.5, "Un'intervista lunga abbastanza da superare la soglia: \"A & B\" <ecco>, c'è tutto."]]


def block(*paragraphs):
    return ('<div class="pp-text" hidden><div class="pp-text__body">%s</div></div>'
            % "".join("<p>%s</p>\n" % html.escape(p) for p in paragraphs))


class TranscriptTextCheckTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name)
        self.text = " ".join(text for _, text in LINES)

    def page(self, path, body, head="", transcript=None):
        folder = self.site / path
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.html").write_text("<head>%s</head><body>%s</body>" % (head, body), encoding="utf-8")
        if transcript is not None:
            (folder / "transcript.json").write_text(json.dumps(transcript), encoding="utf-8")

    def problems(self):
        return check_site.c13(str(self.site))

    def test_passes_when_the_whole_text_is_on_the_episode_page(self):
        self.page("p/uno", block(LINES[0][1], LINES[1][1]), transcript=LINES)
        self.page("p/senza", "<p>Note</p>")
        self.page(".", "<p>Elenco</p>")
        self.assertEqual(self.problems(), [])

    def test_fails_when_the_text_is_missing_incomplete_or_twice(self):
        for body in ("<p>Note</p>", block(LINES[0][1]), block(self.text) * 2, block("0:00 " + self.text)):
            with self.subTest(body=body):
                self.page("p/uno", body, transcript=LINES)
                self.assertEqual(len(self.problems()), 1, self.problems())

    def test_fails_when_the_text_is_not_hidden(self):
        self.page("p/uno", block(self.text).replace(" hidden", ""), transcript=LINES)
        self.assertEqual(len(self.problems()), 1, self.problems())

    def test_fails_when_the_text_is_not_escaped(self):
        self.page("p/uno", block(self.text).replace("&lt;ecco&gt;", "<ecco>"), transcript=LINES)
        self.assertEqual(len(self.problems()), 1, self.problems())

    def test_fails_when_a_published_transcript_has_no_page(self):
        (self.site / "p" / "uno").mkdir(parents=True)
        (self.site / "p" / "uno" / "transcript.json").write_text(json.dumps(LINES), encoding="utf-8")
        self.assertEqual(len(self.problems()), 1, self.problems())

    def test_fails_when_another_page_shows_a_transcript(self):
        self.page("p/uno", block(self.text), transcript=LINES)
        self.page("p/senza", block("Testo"))
        self.page(".", block(self.text))
        self.assertEqual(len(self.problems()), 2, self.problems())

    def test_fails_when_the_text_leaks_into_a_meta_description(self):
        self.page("p/uno", block(self.text), transcript=LINES,
                  head='<meta name="description" content="%s">' % html.escape(LINES[1][1]))
        self.assertEqual(len(self.problems()), 1, self.problems())

    def test_fails_when_there_is_no_transcript_at_all(self):
        self.page(".", "<p>Elenco</p>")
        self.assertEqual(len(self.problems()), 1, self.problems())


@unittest.skipUnless(shutil.which("hugo"), "hugo is not installed")
class TranscriptPartialTest(unittest.TestCase):
    """layouts/partials/transcript/text.html, rendered in a tiny site."""

    SHORT = "Questa frase serve a riempire un paragrafo della trascrizione."
    UNPUNCTUATED = "parole senza punteggiatura come in molte trascrizioni automatiche"

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        site = Path(tmp.name)
        for folder in ("layouts/_default", "layouts/partials"):
            (site / folder).mkdir(parents=True)
        shutil.copytree(ROOT / "layouts" / "partials" / "transcript", site / "layouts" / "partials" / "transcript")
        (site / "layouts" / "_default" / "single.html").write_text(
            '<body>{{ partial "transcript/text.html" . }}</body>', encoding="utf-8")
        (site / "hugo.toml").write_text("baseURL = 'https://example.org/'\n", encoding="utf-8")
        cls.lines = {
            "escape": [[0, "<script>alert(1)</script> & \"virgolette\" {{ .Title }}"], [3, "  l'ultima  "]],
            "punctuated": [[i * 5, cls.SHORT] for i in range(40)],
            "unpunctuated": [[i * 5, cls.UNPUNCTUATED] for i in range(60)],
            "none": None,
        }
        for name, lines in cls.lines.items():
            post = site / "content" / "post" / name
            post.mkdir(parents=True)
            (post / "index.md").write_text("---\ntitle: %s\n---\n" % name, encoding="utf-8")
            if lines:
                (post / "transcript.json").write_text(json.dumps(lines, ensure_ascii=False), encoding="utf-8")
        subprocess.run(["hugo", "--source", str(site), "--destination", str(site / "public"),
                        "--cacheDir", str(site / "cache")], check=True, capture_output=True)
        cls.pages = {name: (site / "public" / "post" / name / "index.html").read_text(encoding="utf-8")
                     for name in cls.lines}

    def paragraphs(self, name):
        return [html.unescape(p) for p in re.findall(r"<p>(.*?)</p>", self.pages[name], re.S)]

    def test_the_text_is_in_the_page_but_hidden(self):
        self.assertIn('<div class="pp-text" hidden>', self.pages["escape"])
        self.assertNotIn("Leggi la trascrizione", self.pages["escape"])
        self.assertNotIn("<summary>", self.pages["escape"])

    def test_text_is_escaped_and_has_no_timestamps(self):
        self.assertNotIn("<script>", self.pages["escape"])
        self.assertEqual(self.paragraphs("escape"),
                         ["<script>alert(1)</script> & \"virgolette\" {{ .Title }} l'ultima"])

    def test_sentences_are_grouped_into_paragraphs_that_end_a_sentence(self):
        paragraphs = self.paragraphs("punctuated")
        self.assertGreater(len(paragraphs), 2)
        self.assertEqual(" ".join(paragraphs), " ".join([self.SHORT] * 40))
        for paragraph in paragraphs[:-1]:
            self.assertTrue(paragraph.endswith("."), paragraph)
            self.assertTrue(400 <= len(paragraph) < 600, len(paragraph))

    def test_text_without_punctuation_is_still_split(self):
        paragraphs = self.paragraphs("unpunctuated")
        self.assertGreater(len(paragraphs), 2)
        self.assertEqual(" ".join(paragraphs), " ".join([self.UNPUNCTUATED] * 60))
        self.assertLess(max(map(len, paragraphs)), 1000)

    def test_nothing_without_a_transcript(self):
        self.assertEqual(self.pages["none"].strip(), "<body></body>")


if __name__ == "__main__":
    unittest.main()
