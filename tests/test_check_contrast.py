"""Tests for scripts/check_contrast.py. The ones that need Chrome are skipped without it."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import quote, unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_contrast  # noqa: E402

try:
    check_contrast.find_chrome()
    CHROME = True
except SystemExit:
    CHROME = False

TRANSCRIPT = '<button data-pp-action="drawer">Trascrizione</button>'
# Enough readable text for a page not to count as empty.
FILLER = "".join(f"<p>Riga {i}</p>" for i in range(check_contrast.MIN_TEXTS))


def write(site, path, body, head=""):
    path = os.path.join(site, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(f'<!doctype html><meta charset="utf-8">{head}<body data-scheme="light">{body}')


def temporary_site(cls_or_test):
    site = tempfile.mkdtemp(prefix="contrast-test-")
    add = cls_or_test.addClassCleanup if isinstance(cls_or_test, type) else cls_or_test.addCleanup
    add(shutil.rmtree, site, ignore_errors=True)
    return site


class DefaultPages(unittest.TestCase):
    def test_slugs_are_url_encoded(self):
        site = temporary_site(self)
        write(site, "p/pointer2-così#1/index.html", TRANSCRIPT + "<code>x</code>")
        write(site, "guests/niccolò #2/index.html", "")
        pages = check_contrast.default_pages(site)
        for name in ("episode", "episode-with-code"):
            self.assertEqual(pages[name], "/p/pointer2-cos%C3%AC%231/")
        self.assertEqual(unquote(pages["guest"]), "/guests/niccolò #2/")
        self.assertNotIn("#", pages["guest"])

    def test_episode_is_the_newest_one_with_a_transcript(self):
        site = temporary_site(self)
        write(site, "p/pointer9-a/index.html", TRANSCRIPT)
        write(site, "p/pointer10-b/index.html", TRANSCRIPT)
        write(site, "p/pointer11-c/index.html", "senza trascrizione")
        self.assertEqual(check_contrast.default_pages(site)["episode"], "/p/pointer10-b/")

    def test_no_transcript_at_all_is_an_error(self):
        site = temporary_site(self)
        write(site, "p/pointer1-a/index.html", "senza trascrizione")
        with self.assertRaisesRegex(RuntimeError, "transcript"):
            check_contrast.default_pages(site)


class Loading(unittest.TestCase):
    def test_a_page_that_never_loads_is_an_error(self):
        page = object.__new__(check_contrast.Page)
        page.send = lambda *args: None
        page.evaluate = lambda expression: False
        with mock.patch.object(check_contrast, "LOAD_TIMEOUT", 0.2):
            with self.assertRaisesRegex(TimeoutError, "did not finish loading"):
                page.open("http://127.0.0.1:1/")


class Problems(unittest.TestCase):
    def test_nothing_measured_is_a_problem(self):
        report = {"home desktop": {"results": [], "unmeasured": [], "tiles": 0}}
        self.assertIn("only 0 texts", check_contrast.problems(report)[0])


@unittest.skipUnless(CHROME, "Chrome is not installed")
class Measuring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        site = temporary_site(cls)
        black = ("data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg'>"
                 "<rect width='100%' height='100%'/></svg>")
        write(site, "così #1/index.html", FILLER + """
            <p style="color: oklch(0.85 0.05 200)">pale-oklch</p>
            <p style="color: color-mix(in srgb, black 20%, white)">pale-mix</p>
            <p style="color: oklch(0.3 0.05 200)">dark-oklch</p>
            <p style="background: color-mix(in oklab, black 90%, white); color: #222">dark-background</p>
            <p class="after">label</p>
            <input value="pale-value" style="color: #ccc">
            <select style="color: #ccc"><option>first</option><option selected>pale-option</option></select>
        """, "<style>.after::after { content: 'pale-after'; color: #ccc }</style>")
        write(site, "gradient/index.html", FILLER,
              "<style>body { background: linear-gradient(#000, #111) }</style>")
        write(site, "image/index.html", f"""{FILLER}
            <div style="position: relative; width: 300px; height: 100px">
              <img src="{black}" style="position: absolute; width: 100%; height: 100%">
              <p style="position: relative; color: #000">on-image</p>
            </div>
            <div style="width: 300px; height: 40px; overflow: auto; background: white">
              <p style="height: 100px">scrolled</p><p>below-the-fold</p>
            </div>
            <img src="{black}" style="display: block; width: 300px; height: 100px; margin-top: -10px">
            <div class="article-list--tile" style="background-image: linear-gradient(#000, #000)">tile</div>
        """)
        cls.report = check_contrast.check(
            site, pages={"colours": f"/{quote('così #1')}/", "gradient": "/gradient/", "image": "/image/"})

    def bad(self):
        return {item["text"] for item in self.report["colours desktop"]["results"]
                if item["ratio"] < item["need"]}

    def test_modern_colours_are_read(self):
        self.assertIn("pale-oklch", self.bad())
        self.assertIn("pale-mix", self.bad())
        self.assertIn("dark-background", self.bad())
        self.assertNotIn("dark-oklch", self.bad())

    def test_pseudo_element_text_and_field_values_are_measured(self):
        self.assertLessEqual({"::after pale-after", "value: pale-value", "value: pale-option"}, self.bad())

    def test_gradient_behind_the_page_fails(self):
        self.assertEqual(self.report["gradient desktop"]["results"], [])
        found = "\n".join(check_contrast.problems(self.report))
        self.assertIn("gradient desktop: only 0 texts", found)
        self.assertIn('"Riga 0"', found)

    def test_text_over_an_img_fails_but_tiles_and_clipped_text_do_not(self):
        measured = self.report["image desktop"]
        self.assertEqual([item["text"] for item in measured["unmeasured"]], ["on-image"])
        self.assertEqual(measured["tiles"], 1)
        self.assertIn("below-the-fold", [item["text"] for item in measured["results"]])

    def test_a_colour_that_cannot_be_parsed_is_an_error(self):
        site = temporary_site(self)
        write(site, "x/index.html", """<p>testo</p><script>
            const real = getComputedStyle;
            window.getComputedStyle = (el, pseudo) => el.tagName !== 'P' ? real(el, pseudo) :
              new Proxy(real(el, pseudo), { get: (s, key) => key === 'color' ? 'nonsense()' : s[key] });
        </script>""")
        with self.assertRaisesRegex(RuntimeError, "cannot parse colour"):
            check_contrast.check(site, pages={"x": "/x/"})


@unittest.skipUnless(CHROME, "Chrome is not installed")
class TranscriptColours(unittest.TestCase):
    def test_search_matches_stay_readable_on_a_hovered_line(self):
        def read(path):
            with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
                return handle.read()

        # Chrome nests rules like SCSS does; only the // comments must go.
        scss = "\n".join(line for line in read("static/scss/custom.scss").splitlines()
                         if not line.lstrip().startswith("//"))
        site = temporary_site(self)
        write(site, "x/index.html", """
            <div class="pp-tx" style="background: var(--card-background)"><ol class="pp-tx__list">
              <li><button class="pp-line"><time>0:01</time><span>
                prima <mark>trovato</mark> poi <mark class="is-on">attivo</mark></span></button></li>
            </ol></div>""",
              "<style>:root { --card-background: #fff; --card-text-color-main: #000 }</style>"
              f"<style>{scss}</style><style>{read('static/player/player.css')}</style>")
        server = check_contrast.serve(site)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        chrome = check_contrast.Chrome()
        self.addCleanup(chrome.close)
        page = check_contrast.Page(chrome, "light", "desktop")
        page.open(f"http://127.0.0.1:{server.server_address[1]}/x/")
        x, y = page.evaluate("""(() => {
          const box = document.querySelector('.pp-line time').getBoundingClientRect();
          return [box.left + box.width / 2, box.top + box.height / 2];
        })()""")
        page.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        self.assertTrue(page.evaluate("!!document.querySelector('.pp-line:hover')"))
        results = {item["text"]: item for item in page.evaluate(check_contrast.MEASURE_JS)["results"]}
        for text in ("trovato", "attivo"):
            self.assertGreaterEqual(results[text]["ratio"], 4.5, results[text])


if __name__ == "__main__":
    unittest.main()
