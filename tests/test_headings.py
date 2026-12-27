"""One h1 per page: the check in scripts/check_site.py, and which heading it is on the built site."""
import importlib.util
import os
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


class HeadingCheck(unittest.TestCase):
    def check(self, body):
        with tempfile.TemporaryDirectory() as site:
            Path(site, "page.html").write_text("<html><body>%s</body></html>" % body, encoding="utf-8")
            return check_site.check_h1(site)

    def test_one_h1_passes(self):
        self.assertEqual(self.check('<h1 class="article-title">Titolo</h1><h2>Note</h2>'), [])

    def test_h1_in_a_comment_or_a_script_does_not_count(self):
        self.assertEqual(self.check("<!-- <h1> --><script>'<h1>'</script><h1>Titolo</h1>"), [])

    def test_no_h1_fails(self):
        self.assertEqual(self.check("<h2>Titolo</h2>"), ["page.html: 0 h1 elements, expected 1"])

    def test_two_h1_fail(self):
        self.assertEqual(self.check("<H1>Sito</H1><h1\nid=a>Titolo</h1>"), ["page.html: 2 h1 elements, expected 1"])


@unittest.skipUnless(shutil.which("hugo") and (ROOT / "themes" / "hugo-theme-stack-podcast" / "layouts").is_dir(),
                     "hugo or the theme submodule is missing")
class BuiltHeadings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.mkdtemp(prefix="site-headings-")
        cls.addClassCleanup(shutil.rmtree, tmp, ignore_errors=True)
        cls.site = os.environ.get("SITE_DIR") or os.path.join(tmp, "site")
        if not os.environ.get("SITE_DIR"):
            subprocess.run(["hugo", "--source", str(ROOT), "--destination", cls.site,
                            "--cacheDir", os.path.join(tmp, "cache")], check=True, capture_output=True)

    def headings(self, page, level):
        html = Path(self.site, page, "index.html").read_text(encoding="utf-8")
        found = re.findall(r"<h%d\b[^>]*>(.*?)</h%d>" % (level, level), html, re.S)
        return [re.sub(r"<[^>]+>", "", text).strip() for text in found]

    def test_episode_title_is_the_h1_and_note_headings_are_h2(self):
        page = "p/pointer308-rubare-i-ragionamenti"
        self.assertEqual(len(self.headings(page, 1)), 1, self.headings(page, 1))
        self.assertIn("ragionamenti", self.headings(page, 1)[0].lower())
        for text in ("Note Puntata", "Supporta il PointerPodcast"):
            self.assertIn(text, self.headings(page, 2))

    def test_site_name_is_the_h1_of_the_home_only(self):
        self.assertEqual(self.headings("", 1), ["PointerPodcast"])
        self.assertEqual(self.headings("page/2", 1), ["PointerPodcast"])
        for page, title in (("chi-siamo", None), ("search", "Search"), ("archives", "Archives"), ("guests", "Guests")):
            with self.subTest(page=page):
                found = self.headings(page, 1)
                self.assertEqual(len(found), 1, found)
                self.assertNotEqual(found[0], "PointerPodcast")
                if title:
                    self.assertEqual(found[0], title)


if __name__ == "__main__":
    unittest.main()
