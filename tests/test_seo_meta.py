"""Page titles and meta descriptions: the check in check_site.py and the templates.

The templates are built from the real layouts and theme with made-up content.
"""
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("check_site", os.path.join(ROOT, "scripts", "check_site.py"))
check_site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_site)

HOME_TITLE = "PointerPodcast | Pointer Podcast: podcast italiano di tecnologia e AI"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def html_page(title, description, social=None):
    social = description if social is None else social
    return ('<html><head><title>%s</title><meta name="description" content="%s">'
            '<meta property="og:title" content="%s"><meta property="og:description" content="%s">'
            '<meta name="twitter:title" content="%s"><meta name="twitter:description" content="%s">'
            '</head><body><svg><title>icona</title></svg></body></html>'
            % (title, description, title, social, title, social))


class CheckTest(unittest.TestCase):
    def check(self, pages):
        with tempfile.TemporaryDirectory() as site:
            for name, text in pages.items():
                write(os.path.join(site, name), text)
            return check_site.meta_problems(site)

    def test_unique_values_pass_and_redirect_stubs_are_ignored(self):
        self.assertEqual(self.check({
            "a/index.html": html_page("Uno", "Primo"),
            "b/index.html": html_page("Due", "Secondo"),
            "vecchio/index.html": "<html><head><title>Uno</title></head></html>",
        }), [])

    def test_empty_and_missing_values(self):
        found = self.check({"a/index.html": html_page(" ", ""),
                            "b/index.html": "<html><head></head><body></body></html>"})
        for page in ("a", "b"):
            for what in ("title", "description"):
                self.assertTrue(any(p.startswith(os.path.join(page, "index.html")) and "empty " + what in p
                                    for p in found), (page, what, found))

    def test_duplicates(self):
        found = self.check({"a/index.html": html_page("Uno", "Primo"),
                            "b/index.html": html_page("Uno", "Primo")})
        self.assertEqual(len(found), 2, found)
        self.assertTrue(all("a/index.html" in p and "b/index.html" in p for p in found), found)

    def test_social_tags_follow_the_page(self):
        found = self.check({"a/index.html": html_page("Uno", "Primo", social="Altro")})
        self.assertEqual(len(found), 2, found)


class Meta(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.title, self.in_title, self.meta = "", False, {}
        with open(path, encoding="utf-8") as handle:
            self.feed(handle.read().split("<body")[0])

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.in_title = True
        elif tag == "meta":
            self.meta[a.get("name") or a.get("property")] = a.get("content") or ""

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data

    @property
    def description(self):
        return self.meta.get("description", "")


LONG = " ".join(["parola%02d" % n for n in range(40)])
BLOCK = """|
  L'inizio dell'episodio, con <b>tag</b> &amp; "virgolette": un primo paragrafo abbastanza lungo.

  Secondo paragrafo, che non deve comparire."""
SHORT_FIRST = """|
  🤖 Ciao!

  Secondo paragrafo."""

EPISODES = {
    1: ("Uno", None),
    2: ("Blocco", BLOCK),
    3: ("Lungo", '"%s"' % LONG),
    4: ("Breve", SHORT_FIRST),
    5: ("Entit\u00e0", '"Prima riga &amp; basta.&nbsp; <br> Seconda riga, che resta fuori dalla pagina."'),
    6: ("Un titolo molto lungo che da solo supera di parecchio i sessanta caratteri", '"Sei."'),
    7: ("Vuoto", '""'),
    8: ("Ultimo - con Ada Rossi", '"Otto."'),
}


def guest(name, bio, *numbers):
    lines = ["---", 'title: "%s"' % name, "type: guests", "slug: guests/%s" % name.split()[0].lower(),
             "layout: guestPage", 'bio: "%s"' % bio]
    if numbers:
        lines.append("episodes:")
        lines += ['  "vecchio titolo %d": "https://pointerpodcast.it/p/pointer%d-x/"' % (n, n) for n in numbers]
    return "\n".join(lines) + "\n---\n"


@unittest.skipUnless(shutil.which("hugo"), "hugo is not installed")
@unittest.skipUnless(os.path.isdir(os.path.join(ROOT, "themes", "hugo-theme-stack-podcast", "layouts")),
                     "the theme submodule is not checked out")
class TemplateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = cls.tmp.name
        content = os.path.join(tmp, "content")
        for number, (title, description) in EPISODES.items():
            lines = ["---", 'title: "pointer[%d]: %s"' % (number, title), "date: 2020-01-0%d" % number,
                     "type: episode", "categories: [Podcast]", "tags: [Prova]", "episode: %d" % number,
                     "podcast: pointer%d.mp3" % number, "podcast_bytes: 100"]
            if description is not None:
                lines.append("description: " + description)
            write(os.path.join(content, "post", str(number), "index.md"),
                  "\n".join(lines) + "\n---\nNote della puntata.\n")
        guests = os.path.join(content, "page", "guests")
        write(os.path.join(guests, "ada", "ada.md"), guest("Ada Rossi", "Ingegnera presso Esempio", 8))
        write(os.path.join(guests, "bruno", "bruno.md"), guest("Bruno Neri", "", 2, 3))
        write(os.path.join(guests, "carla", "carla.md"), guest("Carla Blu", ""))
        write(os.path.join(content, "post", "9", "index.md"),
              '---\ntitle: "pointer[9] Dati aperti con Dario Verdi ."\ndate: 2020-01-09\ntype: episode\n'
              'episode: 9\npodcast: pointer9.mp3\npodcast_bytes: 100\ndescription: "Nove."\n---\n')
        write(os.path.join(guests, "dario", "dario.md"), guest("Dario Verdi", "", 9))
        write(os.path.join(content, "page", "info.md"),
              "---\ntitle: Informazioni\nslug: info\n---\n%s\n" % LONG.replace("parola", "voce"))
        os.makedirs(os.path.join(tmp, "static"))
        override = os.path.join(tmp, "override.toml")
        write(override, "staticDir = '%s/static'\n" % tmp)
        cls.public = os.path.join(tmp, "public")
        subprocess.run(
            ["hugo", "--source", ROOT, "--contentDir", content, "--destination", cls.public,
             "--config", "%s/config.toml,%s" % (ROOT, override), "--noBuildLock",
             "--cacheDir", os.path.join(tmp, "cache")],
            # Small pages, so a few made-up episodes are enough to fill two.
            env={**os.environ, "HUGO_RESOURCEDIR": os.path.join(tmp, "resources"),
                 "HUGO_PAGINATION_PAGERSIZE": "5"},
            check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def page(self, *parts):
        return Meta(os.path.join(self.public, *parts, "index.html"))

    def episode(self, number):
        folders = os.listdir(os.path.join(self.public, "p"))
        (folder,) = [f for f in folders if f.startswith("pointer%d-" % number)]
        return self.page("p", folder)

    def test_home(self):
        home = self.page()
        self.assertEqual(home.title, HOME_TITLE)
        self.assertIn("Pointer Podcast", home.description)
        self.assertLessEqual(len(home.description), 160)
        for key in ("og:title", "twitter:title"):
            self.assertEqual(home.meta[key], home.title)
        for key in ("og:description", "twitter:description"):
            self.assertEqual(home.meta[key], home.description)

    def test_episode_title_is_kept_whole(self):
        self.assertEqual(self.episode(6).title, "Pointer[6]: " + EPISODES[6][0])

    def test_first_paragraph_on_one_line(self):
        page = self.episode(2)
        expected = "L'inizio dell'episodio, con tag & \"virgolette\": un primo paragrafo abbastanza lungo."
        for key in ("description", "og:description", "twitter:description"):
            self.assertEqual(page.meta[key], expected, key)

    def test_long_text_is_cut_between_words(self):
        for page in (self.episode(3), self.page("info")):
            text = page.description
            self.assertTrue(text.endswith("\u2026"), text)
            self.assertTrue(130 <= len(text) <= 160, len(text))
            self.assertRegex(text, r"(parola|voce)\d\d\u2026$")

    def test_very_short_first_paragraph_is_completed(self):
        self.assertEqual(self.episode(4).description, "\U0001F916 Ciao! Secondo paragrafo.")
        self.assertEqual(self.episode(5).description,
                         "Prima riga & basta. Seconda riga, che resta fuori dalla pagina.")

    def test_episode_without_description(self):
        for number in (1, 7):
            self.assertIn(EPISODES[number][0], self.episode(number).description)
            self.assertIn("PointerPodcast", self.episode(number).description)

    def test_guests(self):
        ada = self.page("guests", "ada")
        self.assertEqual(ada.title, "Ada Rossi | PointerPodcast")
        self.assertEqual(ada.description, "Ada Rossi, ospite del PointerPodcast nell'episodio 8: Ultimo. "
                                          "Ingegnera presso Esempio")
        self.assertEqual(self.page("guests", "bruno").description,
                         "Bruno Neri, ospite del PointerPodcast negli episodi 2 e 3.")
        self.assertEqual(self.page("guests", "carla").description, "Carla Blu, ospite del PointerPodcast.")

    def test_guest_topic_leaves_out_the_number_and_the_guest(self):
        self.assertEqual(self.page("guests", "dario").description,
                         "Dario Verdi, ospite del PointerPodcast nell'episodio 9: Dati aperti.")

    def test_paginated_pages_are_numbered(self):
        self.assertIn("2", self.page("page", "2").title)
        self.assertIn("pagina 2", self.page("page", "2").description)
        self.assertIn("pagina 2", self.page("categories", "podcast", "page", "2").title)

    def test_no_empty_or_duplicate_values(self):
        self.assertEqual(check_site.meta_problems(self.public), [])


if __name__ == "__main__":
    unittest.main()
