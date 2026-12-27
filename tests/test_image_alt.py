"""The episode cover says which episode it shows, and screen readers can reach it."""
import os
import shutil
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Covers(HTMLParser):
    """The cover of the episode card: (episode title, alt text, hidden from screen readers)."""

    def __init__(self):
        super().__init__()
        self.title = None
        self.art = []  # open tags from .pp-card__art down to its image
        self.found = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("data-pp-scope") == "card":
            self.title = a["data-title"]
        if self.art or "pp-card__art" in (a.get("class") or "").split():
            self.art.append(a)
            if tag == "img":
                hidden = any(x.get("aria-hidden") == "true" for x in self.art)
                self.found.append((self.title, a.get("alt"), hidden))
                self.art = []


@unittest.skipUnless(shutil.which("hugo") and (ROOT / "themes" / "hugo-theme-stack-podcast" / "layouts").is_dir(),
                     "hugo or the theme submodule is missing")
class EpisodeCoverAlt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.mkdtemp(prefix="site-alt-")
        cls.addClassCleanup(shutil.rmtree, tmp, ignore_errors=True)
        cls.site = os.environ.get("SITE_DIR") or os.path.join(tmp, "site")
        if not os.environ.get("SITE_DIR"):
            subprocess.run(["hugo", "--source", str(ROOT), "--destination", cls.site,
                            "--cacheDir", os.path.join(tmp, "cache")], check=True, capture_output=True)

    def test_every_episode_page_describes_its_cover(self):
        checked, problems = 0, []
        for page in Path(self.site, "p").rglob("index.html"):
            parser = Covers()
            parser.feed(page.read_text(encoding="utf-8"))
            if parser.title is None:  # no player, so no episode card
                continue
            checked += 1
            if parser.found != [(parser.title, "Copertina della puntata %s" % parser.title, False)]:
                problems.append("%s: %s" % (page.parent.name, parser.found))
        self.assertGreater(checked, 0)
        self.assertEqual(problems[:5], [], "%d of %d episode pages" % (len(problems), checked))


if __name__ == "__main__":
    unittest.main()
