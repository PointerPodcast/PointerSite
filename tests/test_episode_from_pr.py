import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_episodes as ce  # noqa: E402
import episode_from_pr as ef  # noqa: E402

TEMPLATE = ce.read(os.path.join(ROOT, ".github", "pull_request_template.md"))
FILLED = {
    "Numero episodio": "315",
    "Titolo": "Prova",
    "Descrizione": "Una descrizione",
    "Data": "2020-01-02",
    "Durata": "00:45:00",
    "Note puntata": "- [un link](https://example.org)\n\n## Data\n\nun titolo nelle note",
}


def form(**over):
    """The real template with some sections filled in; keys use _ for spaces."""
    values = dict(FILLED, **{k.replace("_", " "): v for k, v in over.items()})
    body = TEMPLATE
    for heading, value in values.items():
        start = body.index("\n## %s\n" % heading)
        end = body.index("-->\n", start) + len("-->\n")
        body = body[:end] + value + "\n" + body[end:]
    return body.replace("\n", "\r\n")  # as GitHub sends it


def tick(body, *names, mark="x"):
    for name in names:
        line = "- [ ] %s\r\n" % name
        assert line in body, name
        body = body.replace(line, "- [%s] %s\r\n" % (mark, name))
    return body


def without_topics(body):
    """The form of a pull request opened before "Argomenti" existed."""
    start, end = body.index("## Argomenti"), body.index("## Ospiti")
    return body[:start] + body[end:]


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.root = os.path.join(tmp.name, "repo")
        remote = os.path.join(tmp.name, "remote.git")
        subprocess.run(["git", "init", "-q", "--bare", remote], check=True)
        subprocess.run(["git", "init", "-q", "-b", "master", self.root], check=True)
        self.git("config", "core.hooksPath", "/dev/null")
        self.git("remote", "add", "origin", remote)
        os.makedirs(os.path.join(self.root, "archetypes"))
        shutil.copy(os.path.join(ROOT, "archetypes", "episode.md"), os.path.join(self.root, "archetypes"))
        os.makedirs(os.path.join(self.root, "data"))
        shutil.copy(os.path.join(ROOT, "data", "topics.json"), os.path.join(self.root, "data"))
        self.write("config.toml", '[params.podcast]\nhosting = "https://audio.example/"\n')
        self.write("static/artworks/pp314.png", "old cover")
        self.write("content/post/314/index.md", "published")
        self.commit("base")
        self.git("push", "-q", "origin", "master")
        self.git("checkout", "-q", "-b", "episode")
        self.write("cover.png", "new cover")
        self.commit("upload")
        self.git("push", "-q", "origin", "episode")
        self.permission = "write"
        self.comments = []
        self.size = 1234

    def git(self, *args):
        return subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@t",
                               "-c", "commit.gpgsign=false"] + list(args),
                              check=True, capture_output=True, text=True).stdout.strip()

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def exists(self, rel):
        return os.path.lexists(os.path.join(self.root, rel))

    def read(self, rel="content/post/315/index.md"):
        return ce.read(os.path.join(self.root, rel))

    def pushed(self):
        return self.git("ls-remote", "origin", "refs/heads/episode").split()[0]

    def api(self, method, path, data=None):
        if path.endswith("/permission"):
            return {"permission": self.permission}
        if method == "GET":
            return []
        self.comments.append(data["body"])
        return {}

    def run_form(self, body, **pull):
        event = {"sender": {"login": "someone"}, "repository": {"default_branch": "master"},
                 "pull_request": dict({"number": 7, "body": body, "user": {"login": "someone"},
                                       "head": {"ref": "episode", "repo": {"full_name": "o/r"}},
                                       "base": {"ref": "master"}}, **pull)}
        path = os.path.join(self.tmp, "event.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(event, f)
        with redirect_stdout(io.StringIO()):
            return ef.main({"GITHUB_EVENT_PATH": path, "GITHUB_REPOSITORY": "o/r"},
                           self.root, self.api, lambda url: (None, self.size))

    def assert_refused(self, body, message, **pull):
        before = self.pushed()
        self.assertEqual(self.run_form(body, **pull), 1)
        self.assertEqual(self.pushed(), before)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIn(message, self.comments[-1])


class Writing(Base):
    def test_writes_moves_the_cover_commits_and_pushes(self):
        self.assertEqual(self.run_form(form()), 0, self.comments)
        fields, body = ce.parse(self.read())
        self.assertEqual(fields["title"], "Pointer[315]: Prova")
        self.assertEqual(fields["podcast"], "pointer315.mp3")
        self.assertEqual(fields["podcast_bytes"], "1234")
        self.assertEqual(fields["artwork"], "pp315.png")
        # The notes only: player, listen links, support and contacts come from the layouts.
        self.assertEqual(body, "\n- [un link](https://example.org)\n\n## Data\n\nun titolo nelle note\n")
        self.assertNotIn("product", fields)
        self.assertFalse(self.exists("cover.png"))
        self.assertTrue(self.exists("static/artworks/pp315.png"))
        self.assertEqual(self.pushed(), self.git("rev-parse", "HEAD"))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIn("Approve workflows to run", self.comments[-1])

    def test_optional_sections(self):
        self.write("content/page/guests/mariorossi/mariorossi.md", "x")
        self.write("data/guests/mariorossi.json", "{}")
        self.write("static/guest_images/mario_rossi.jpg", "x")
        self.commit("guest")
        self.assertEqual(self.run_form(form(Ospiti="- mariorossi: mario_rossi.jpg", Categorie="Podcast, Libri",
                                            Prodotto_della_settimana="- [Libro](https://example.org)",
                                            File_audio="speciale.mp3", Dimensione_in_byte="99")),
                         0, self.comments)
        text = self.read()
        self.assertIn('guests: [{"mariorossi": "mario_rossi.jpg"}]', text)
        self.assertIn('    - "Podcast"\n    - "Libri"\n', text)
        self.assertIn('\nproduct:\n  - name: "Libro"\n    url: "https://example.org"\n---\n', text)
        self.assertNotIn("Libro", ce.parse(text)[1])
        self.assertIn("podcast: speciale.mp3\npodcast_bytes: 99\n", text)

    def test_every_product_line_becomes_an_entry(self):
        lines = ('- [Libro [2a ed.]](https://example.org/a_(b)) con il codice "X: 1".\n\n'
                 '[Cuffie](https://amzn.to/4cQOJww)')
        self.assertEqual(self.run_form(form(Prodotto_della_settimana=lines)), 0, self.comments)
        self.assertIn('\nproduct:\n  - name: "Libro [2a ed.]"\n    url: "https://example.org/a_(b)"\n'
                      '    note: "con il codice \\"X: 1\\"."\n'
                      '  - name: "Cuffie"\n    url: "https://amzn.to/4cQOJww"\n---\n', self.read())

    def test_a_product_that_is_not_a_link_is_refused(self):
        for line in ("Un libro", "https://example.org", "[Libro](javascript:alert(1))",
                     "[Uno](https://a.example) e [due](https://b.example)"):
            with self.subTest(line):
                self.assert_refused(form(Prodotto_della_settimana=line), "Prodotto della settimana")

    def test_no_notes_leaves_an_empty_body(self):
        self.assertEqual(self.run_form(form(Note_puntata="")), 0, self.comments)
        self.assertEqual(ce.parse(self.read())[1].strip(), "")

    def test_a_standard_block_pasted_in_the_notes_is_reported(self):
        self.assertEqual(self.run_form(form(Note_puntata="# Supporta il PointerPodcast\n\n- x")), 1)
        self.assertIn("Supporta il PointerPodcast", self.comments[-1])

    def test_second_run_without_changes_does_not_commit(self):
        self.run_form(form())
        before = self.pushed()
        self.assertEqual(self.run_form(form()), 0, self.comments)
        self.assertEqual(self.pushed(), before)
        self.assertIn("già aggiornato", self.comments[-1])

    def test_editing_the_description_updates_the_file(self):
        self.run_form(form())
        self.assertEqual(self.run_form(form(Titolo="Altro")), 0, self.comments)
        self.assertIn("Pointer[315]: Altro", self.read())

    def test_changing_the_number_moves_the_episode(self):
        self.run_form(form())
        self.assertEqual(self.run_form(form(Numero_episodio="316")), 0, self.comments)
        self.assertTrue(self.exists("content/post/316/index.md"))
        self.assertTrue(self.exists("static/artworks/pp316.png"))
        self.assertFalse(self.exists("content/post/315"))
        self.assertFalse(self.exists("static/artworks/pp315.png"))

    def test_a_new_upload_replaces_the_cover(self):
        for name in ("second.jpg", "static/artworks/third.jpeg"):
            with self.subTest(name):
                self.run_form(form())
                self.write(name, name)
                self.commit("new cover")
                self.assertEqual(self.run_form(form()), 0, self.comments)
                extension = name.rsplit(".", 1)[1]
                self.assertEqual(self.read("static/artworks/pp315." + extension), name)
                self.assertEqual(ce.parse(self.read())[0]["artwork"], "pp315." + extension)
                self.assertEqual([n for n in os.listdir(os.path.join(self.root, "static/artworks"))
                                  if n.startswith("pp315")], ["pp315." + extension])

    def test_special_episode(self):
        self.assertEqual(self.run_form(form(Numero_episodio="", Cartella="315_bis",
                                            Titolo="Pointer[315-Bis]: x")), 0, self.comments)
        fields = ce.parse(self.read("content/post/315_bis/index.md"))[0]
        self.assertNotIn("episode", fields)
        self.assertEqual(fields["title"], "Pointer[315-Bis]: x")

    def test_checker_errors_are_reported_after_writing(self):
        self.assertEqual(self.run_form(form(Ospiti="nessuno: nessuno.jpg")), 1)
        self.assertTrue(self.exists("content/post/315/index.md"))
        self.assertIn("content/page/guests/nessuno", self.comments[-1])


class Topics(Base):
    def tags(self):
        return ce.tag_list(ce.parse(self.read())[0].get("tags", ""))

    def test_the_ticked_topics_become_tags_in_the_order_of_the_list(self):
        body = tick(form(), "Serie TV, libri e musica")
        body = tick(body, "Privacy", mark="X")
        self.assertEqual(self.run_form(body), 0, self.comments)
        self.assertIn('\ntags: ["Privacy", "Serie TV, libri e musica"]\n', self.read())
        self.assertEqual(self.tags(), ["Privacy", "Serie TV, libri e musica"])
        self.assertNotIn("argomento", self.comments[-1])

    def test_no_tick_or_no_section_writes_no_tags_and_warns(self):
        for body in (form(), without_topics(form())):
            with self.subTest(body=body):
                self.assertEqual(self.run_form(body), 0, self.comments)
                self.assertNotIn("tags", ce.parse(self.read())[0])
                self.assertIn("nessun argomento", self.comments[-1])

    def test_the_checklist_is_not_read_as_topics(self):
        for number, body in enumerate((form(), without_topics(form()))):
            body = tick(body, "File mp3 caricato su Cloudflare R2",
                        "I controlli automatici sono verdi e gli avvisi sono stati letti")
            with self.subTest(number):
                self.assertEqual(self.run_form(body), 0, self.comments)
                self.assertNotIn("tags", ce.parse(self.read())[0])

    def test_editing_the_description_updates_the_tags(self):
        self.run_form(tick(form(), "Privacy"))
        self.assertEqual(self.run_form(tick(form(), "Gaming", "Open source")), 0, self.comments)
        self.assertEqual(self.tags(), ["Open source", "Gaming"])
        self.assertEqual(self.run_form(form()), 0, self.comments)
        self.assertNotIn("tags", ce.parse(self.read())[0])
        self.assertEqual(self.pushed(), self.git("rev-parse", "HEAD"))

    def test_tags_added_by_hand_are_kept(self):
        self.run_form(form())
        self.write("content/post/315/index.md",
                   self.read().replace("type: episode\n", 'type: episode\ntags: ["Privacy"]\n'))
        self.commit("tags by hand")
        for body in (without_topics(form()), tick(form(), "Gaming")):
            self.assert_refused(body, "modificato a mano")
            self.assertEqual(self.tags(), ["Privacy"])

    def test_an_unknown_topic_is_refused(self):
        body = tick(form(), "Privacy").replace("- [x] Privacy", "- [x] Cucina")
        self.assert_refused(body, "Argomenti: `Cucina` non è un argomento del sito")

    def test_a_line_that_is_not_a_box_is_refused(self):
        body = form().replace("- [ ] Privacy\r\n", "- [ ] Privacy\r\nGaming\r\n")
        self.assert_refused(body, "Argomenti: riga non riconosciuta")


class Safety(Base):
    def test_never_overwrites_a_published_episode(self):
        self.assert_refused(form(Numero_episodio="314"), "esiste già")

    def test_never_overwrites_a_published_cover(self):
        self.write("static/artworks/pp315.png", "published")
        self.commit("published")
        self.git("push", "-q", "origin", "HEAD:master")
        self.assert_refused(form(), "esiste già")

    def test_never_overwrites_a_file_written_or_edited_by_hand(self):
        self.write("content/post/315/index.md", "a mano\n")
        self.commit("by hand")
        self.assert_refused(form(), "modificato a mano")
        os.remove(os.path.join(self.root, "content/post/315/index.md"))
        self.commit("removed")
        self.assertEqual(self.run_form(form()), 0, self.comments)
        self.write("content/post/315/index.md", self.read() + "aggiunta a mano\n")
        self.commit("edited")
        self.assert_refused(form(Titolo="Altro"), "modificato a mano")

    def test_paths_from_the_description_are_validated(self):
        for over in ({"Cartella": "../../x"}, {"Cartella": "a/b"}, {"Numero_episodio": "../1"},
                     {"File_audio": "../x.mp3"}, {"Copertina": "../../config.toml"},
                     {"Ospiti": "../x: a.jpg"}, {"Ospiti": "x: ../../a.jpg"}):
            with self.subTest(over):
                self.assert_refused(form(**over), "❌")

    def test_symlinked_folder_is_not_followed(self):
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        os.symlink(outside, os.path.join(self.root, "content/post/315"))
        self.commit("link")
        self.assert_refused(form(), "link simbolico")
        self.assertEqual(os.listdir(outside), [])

    def test_values_cannot_add_front_matter_or_commands(self):
        title = 'x" \\ $(touch pwned) `id`\n---\ndraft: true'
        self.assertEqual(self.run_form(form(Titolo=title, Descrizione="a: b # c {{ .Site }}\x00\u2028fine \U0001FAE9")),
                         0, self.comments)
        fields = ce.parse(self.read())[0]
        self.assertNotIn("draft", fields)
        lines = self.read().split("\n")
        self.assertIn('title: ' + json.dumps("Pointer[315]: " + " ".join(title.split()), ensure_ascii=False), lines)
        self.assertIn('description: "a: b # c {{ .Site }} fine \U0001FAE9"', lines)
        self.assertFalse(self.exists("pwned"))

    def test_youtube_link_is_written_only_when_given(self):
        self.assertEqual(self.run_form(form()), 0, self.comments)
        self.assertNotIn("youtube:", self.read().split("\n---\n")[0])
        link = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        self.assertEqual(self.run_form(form(Video_YouTube=link)), 0, self.comments)
        self.assertIn('\nyoutube: "%s"\n' % link, self.read())

    def test_youtube_link_that_is_not_a_video_is_refused(self):
        self.assert_refused(form(Video_YouTube="https://www.youtube.com/@pointerpodcast"), "Video YouTube")

    def test_paragraphs_are_kept(self):
        text = "Primo.\n\n\n  Secondo   con spazi.\nTerzo: \"x\" # y\n\n---\n\ntype: altro"
        self.assertEqual(self.run_form(form(Descrizione=text)), 0, self.comments)
        written = self.read()
        self.assertIn('description: |\n  Primo.\n\n  Secondo con spazi.\n\n  Terzo: "x" # y\n\n'
                      '  ---\n\n  type: altro\ndate: 2020-01-02\n', written)
        fields = ce.parse(written)[0]
        self.assertEqual(fields["type"], "episode")
        self.assertEqual(fields["description"].split("\n\n"),
                         ["Primo.", "Secondo con spazi.", 'Terzo: "x" # y', "---", "type: altro"])

    def test_placeholder_description_is_refused(self):
        for text in ("Primo paragrafo.\n\nSecondo paragrafo.", "...", "Descrizione della puntata"):
            with self.subTest(text):
                self.assert_refused(form(Descrizione=text), "Descrizione")

    def test_nothing_happens_without_a_filled_form(self):
        before = self.pushed()
        for body in (None, "", "## Titolo\n\nUna PR qualsiasi", TEMPLATE):
            with self.subTest(body):
                self.assertEqual(self.run_form(body), 0)
        self.assertEqual(self.pushed(), before)
        self.assertEqual(self.comments, [])

    def test_forks_and_the_main_branch_are_left_alone(self):
        before = self.pushed()
        for head in ({"ref": "episode", "repo": {"full_name": "fork/r"}}, {"ref": "episode", "repo": None},
                     {"ref": "master", "repo": {"full_name": "o/r"}}):
            self.assertEqual(self.run_form(form(), head=head), 0)
        self.assertEqual(self.pushed(), before)
        self.assertEqual(self.comments, [])

    def test_needs_write_access(self):
        self.permission = "read"
        self.assert_refused(form(), "accesso in scrittura")


class Reporting(Base):
    def test_missing_fields_are_listed_in_italian(self):
        self.assert_refused(form(Titolo="", Data="2 gennaio", Durata="45 minuti"), "Titolo: campo obbligatorio")
        self.assertIn("Data: usa AAAA-MM-GG", self.comments[-1])
        self.assertIn("Durata: usa HH:MM:SS", self.comments[-1])

    def test_unreadable_size(self):
        self.size = None
        self.assert_refused(form(), "Dimensione in byte")

    def test_missing_or_ambiguous_cover(self):
        self.write("other.png", "x")
        self.commit("second image")
        self.assert_refused(form(), "più immagini")
        self.assertEqual(self.run_form(form(Copertina="other.png")), 0, self.comments)
        self.assertEqual(self.read("static/artworks/pp315.png"), "x")

    def test_named_cover_still_works_after_it_was_moved(self):
        self.write("other.png", "x")
        self.commit("second image")
        self.assertEqual(self.run_form(form(Copertina="cover.png")), 0, self.comments)
        self.assertEqual(self.run_form(form(Copertina="cover.png", Titolo="Altro")), 0, self.comments)
        self.assertEqual(self.read("static/artworks/pp315.png"), "new cover")
        self.assertEqual(self.run_form(form(Copertina="cover.png", Numero_episodio="316")), 0, self.comments)
        self.assertEqual(self.read("static/artworks/pp316.png"), "new cover")
        self.assert_refused(form(Copertina="mai-caricata.png"), "non trovo")

    def test_no_cover(self):
        self.git("rm", "-q", "cover.png")
        self.commit("no cover")
        self.assert_refused(form(), "carica l'immagine")


@unittest.skipUnless(shutil.which("hugo"), "hugo is not installed")
class HugoReadsTheFile(unittest.TestCase):
    """The YAML written from untrusted text has to say the same to Hugo."""

    def test_paragraphs_survive_the_build(self):
        paragraphs = ["---", "+++", "...", "# non è un commento", "- voce", "chiave: valore", "{{ .Site }}",
                      '"virgolette', "'apice", "|", "> citazione", "&a *b !c %d @e `f` [g] {h}",
                      "<b>grassetto</b> \\n", "\U0001F916 emoji \ufeff fine"]
        values = {"title": "t", "description": "\n\n".join(paragraphs), "date": "2020-01-02",
                  "categories": ["Podcast"], "number": "315", "podcast": "a.mp3", "podcast_bytes": "1",
                  "artwork": "pp315.png", "duration": "00:00:01", "guests": [], "notes": "",
                  "product": [{"name": p, "url": "https://example.org", "note": p} for p in paragraphs]}
        text = ef.render(values, 7)
        with tempfile.TemporaryDirectory() as tmp:
            for name, content in (("hugo.toml", 'disableKinds = ["taxonomy", "term", "RSS", "sitemap"]\n'),
                                  ("layouts/_default/single.html",
                                   "{{ jsonify (slice .Params.description .Params.product) }}"),
                                  ("layouts/_default/list.html", ""),
                                  ("content/post/315.md", text)):
                path = os.path.join(tmp, name)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
            subprocess.run(["hugo", "--source", tmp, "--cacheDir", os.path.join(tmp, "cache")],
                           check=True, capture_output=True)
            with open(os.path.join(tmp, "public", "post", "315", "index.html"), encoding="utf-8") as f:
                built = json.loads(f.read())
        self.assertEqual(built[0].rstrip("\n"), values["description"])
        self.assertEqual(built[1], values["product"])


class Template(unittest.TestCase):
    def test_every_heading_is_known_and_the_empty_template_does_nothing(self):
        headings = [line[3:].strip().lower() for line in TEMPLATE.split("\n") if line.startswith("## ")]
        self.assertEqual(headings, list(ef.HEADINGS))
        parsed = ef.parse_form(TEMPLATE)
        self.assertFalse(ef.is_filled(parsed))
        self.assertEqual({k: v for k, v in parsed.items() if v and k not in ("topics", "checklist")}, {})


if __name__ == "__main__":
    unittest.main()
