import io
import pathlib
import io
import contextlib
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import check_episodes as ce  # noqa: E402

GOOD = {
    "title": '"Pointer[315]: Prova"',
    "description": '"Una descrizione"',
    "date": "2020-01-01",
    "categories": "\n    - Podcast",
    "episode": "315",
    "podcast": "pointer315.mp3",
    "podcast_bytes": "1000",
    "type": "episode",
    "artwork": "pp315.png",
    "duration": "00:45:56",
}


def write(root, rel, text=""):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        write(self.root, "config.toml", '[params.podcast]\nhosting = "https://audio.example/"\n')
        write(self.root, "static/artworks/pp315.png")

    def episode(self, folder="315", body="Testo [link](https://example.org).\n", **over):
        fields = dict(GOOD, **over)
        fm = "".join("%s: %s\n" % (k, v) for k, v in fields.items() if v is not None)
        return write(self.root, "content/post/%s/index.md" % folder, "---\n%s---\n%s" % (fm, body))

    def check(self, path=None, probe=None, **kw):
        errors, warnings = ce.check_file(path or self.episode(**kw), self.root, probe)
        return " | ".join(errors), " | ".join(warnings)


class DescriptionAndVideo(Base):
    def test_youtube_is_optional(self):
        for value in (None, "", '""', "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                      "https://www.youtube.com/watch?app=desktop&v=dQw4w9WgXcQ&t=3s",
                      "https://youtu.be/dQw4w9WgXcQ?si=a", '"https://youtube.com/live/dQw4w9WgXcQ"'):
            with self.subTest(value):
                self.assertEqual(self.check(youtube=value), ("", ""))

    def test_a_youtube_link_that_is_not_a_video_is_refused(self):
        for value in ("https://www.youtube.com/@pointerpodcast", "https://vimeo.com/12345678901",
                      "youtu.be/dQw4w9WgXcQ", "https://youtu.be/corto"):
            with self.subTest(value):
                self.assertIn("youtube", self.check(youtube=value)[0])

    def test_a_description_in_paragraphs_is_read_as_written(self):
        path = self.episode(description="|\n  Uno.\n\n  # due, non è un commento\n  tre: quattro\n")
        self.assertEqual(ce.parse(ce.read(path))[0]["description"],
                         "Uno.\n\n# due, non è un commento\ntre: quattro")
        self.assertEqual(self.check(path), ("", ""))

    def test_an_empty_block_is_a_missing_description(self):
        for value in ("|", "|\n\n  \n", ">-"):
            with self.subTest(value):
                self.assertIn("description", self.check(description=value)[0])

    def test_example_and_placeholder_texts_are_refused(self):
        for value in ('|\n  Primo paragrafo.\n\n  Secondo paragrafo.\n\n  Terzo paragrafo.',
                      '|\n  Una descrizione vera.\n\n  Terzo paragrafo.',
                      '"Descrizione della puntata"', '"..."', '"TODO"'):
            with self.subTest(value):
                self.assertIn("description", self.check(description=value)[0])

    def test_the_archetype_as_it_comes_is_refused(self):
        archetype = ce.read(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                         "archetypes", "episode.md"))
        fields = ce.parse(archetype)[0]
        self.assertTrue(ce.description_problem(fields["description"]))


class Structure(Base):
    """Episode files hold the notes and `product`; the layouts add everything else."""

    def test_blocks_that_the_layouts_add_are_refused(self):
        for block in ("# Note Puntata", "## Supporta il PointerPodcast", "## Acquista il Prodotto della settimana",
                      "### Prodotto della settimana", "## I nostri contatti:", "I nostri contatti:",
                      "**Unisciti al nostro gruppo Telegram per discutere della puntata**: "
                      "[https://t.me/pointerpodcastgruppo](https://t.me/pointerpodcastgruppo)",
                      "- [Iscriviti ad Audible dal nostro link per 1 mese](https://amzn.to/4xWsNtI)",
                      "- [Fai acquisti partendo dalla nostra vetrina Amazon](https://amzn.to/3V9YYXo)"):
            with self.subTest(block):
                self.assertIn("da togliere", self.check(body="- nota\n\n%s\n" % block)[0])

    def test_ordinary_notes_are_accepted(self):
        body = ("- [Unitevi al nostro gruppo Telegram](https://t.me/pointerpodcastgruppo)\n\n"
                "### PointerPicks\n\n- [Contatti utili](https://example.org)\n\n```\n# Note Puntata\n```\n")
        self.assertEqual(self.check(body=body), ("", ""))

    def test_product_list(self):
        good = ('\n  - name: "Libro: il ritorno"\n    url: "https://example.org/#x"\n    note: "sconto #1"\n'
                '  - name: Cuffie\n    url: https://amzn.to/4cQOJww')
        for value in (None, "[]", good, '\n- name: Libro\n  url: https://example.org'):
            with self.subTest(value):
                self.assertEqual(self.check(product=value), ("", ""))

    def test_a_product_the_page_cannot_show_is_refused(self):
        for value in ("https://example.org", "Libro", "\n  - name: Libro", "\n  - url: https://example.org",
                      "\n  - name: Libro\n    url: example.org", "\n  - name: Libro\n    link: https://a.example",
                      '\n  - "[Libro](https://example.org)"'):
            with self.subTest(value):
                self.assertIn("product", self.check(product=value)[0])

    def test_the_archetype_has_no_standard_block(self):
        archetype = ce.read(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                         "archetypes", "episode.md"))
        fields, body = ce.parse(archetype)
        self.assertEqual(body.strip(), "")
        self.assertNotIn("product", fields)


class Fields(Base):
    def test_good_episode_is_clean(self):
        self.assertEqual(self.check(), ("", ""))

    def test_each_required_field(self):
        for name in ("title", "description", "date", "categories", "episode",
                     "podcast", "type", "artwork", "duration"):
            with self.subTest(name):
                self.assertIn(name, self.check(**{name: None})[0])

    def test_empty_values_and_unfinished_title(self):
        self.assertIn("description", self.check(description='""')[0])
        self.assertIn("title", self.check(title='"Pointer[315]: "')[0])

    def test_episode_must_be_integer(self):
        self.assertIn("episode", self.check(episode="abc")[0])
        self.assertIn("episode", self.check(episode="3.5")[0])

    def test_special_folders_do_not_need_a_number(self):
        errors, warnings = self.check(folder="pointer_evolve", episode=None)
        self.assertEqual(errors, "")
        self.assertIn("episode", warnings)

    def test_number_differing_from_folder_warns(self):
        errors, warnings = self.check(folder="316")
        self.assertEqual(errors, "")
        self.assertIn("316", warnings)

    def test_plain_post_in_special_folder_is_skipped(self):
        path = self.episode(folder="christmas", type="post", podcast=None, episode=None, duration=None)
        self.assertEqual(self.check(path)[0], "")

    def test_type_must_be_episode(self):
        self.assertIn("type", self.check(type="post")[0])

    def test_duration_format(self):
        for bad in ("45:56", "0:45:56", "00:99:00", "abc"):
            with self.subTest(bad):
                self.assertIn("duration", self.check(duration=bad)[0])
        self.assertEqual(self.check(duration='"01:00:00"')[0], "")

    def test_artwork(self):
        self.assertIn("artwork", self.check(artwork="manca.png")[0])
        self.assertIn("artwork", self.check(artwork="../../config.toml")[0])

    def test_podcast_bytes(self):
        for bad in (None, "", "0", "-3", "12MB"):
            with self.subTest(bad):
                self.assertIn("podcast_bytes", self.check(podcast_bytes=bad)[0])

    def test_hidden_episode_warns(self):
        self.assertIn("draft", self.check(draft="true")[1])
        self.assertIn("futuro", self.check(date="2999-01-01")[1])

    def test_trailing_yaml_comments_are_not_part_of_the_value(self):
        self.assertEqual(self.check(podcast_bytes="1000 # byte", duration="00:45:56 # HH:MM:SS",
                                    artwork='"pp315.png" # copertina', type="episode\t# tipo"), ("", ""))
        self.assertIn("description", self.check(description='"" # da scrivere')[0])

    def test_hash_inside_a_quoted_value_is_kept(self):
        fields = ce.parse('---\ntitle: "C# e \\"F#\\" #1" # x\nartwork: a#b.png\n---\n')[0]
        self.assertEqual(fields["title"], 'C# e \\"F#\\" #1')
        self.assertEqual(fields["artwork"], "a#b.png")

    def test_invalid_date(self):
        self.assertIn("date", self.check(date="domani")[0])

    def test_missing_front_matter(self):
        path = write(self.root, "content/post/315/index.md", "solo testo")
        self.assertIn("front matter", self.check(path)[0])

    def test_symlink_is_rejected(self):
        path = os.path.join(self.root, "content/post/315/index.md")
        os.makedirs(os.path.dirname(path))
        os.symlink(os.path.join(self.root, "config.toml"), path)
        self.assertIn("symlink", self.check(path)[0])


class Guests(Base):
    def guest(self):
        write(self.root, "content/page/guests/mariorossi/mariorossi.md")
        write(self.root, "data/guests/mariorossi.json", "{}")
        write(self.root, "static/guest_images/mario_rossi.jpg")

    def test_known_guest_on_one_line_or_many(self):
        self.guest()
        one = '[{"mariorossi": "mario_rossi.jpg"}]'
        many = '\n    [\n        { "mariorossi": "mario_rossi.jpg" },\n    ]'
        for value in (one, many):
            self.assertEqual(self.check(guests=value), ("", ""))

    def test_missing_page_and_image(self):
        errors = self.check(guests='[{"nessuno": "nessuno.jpg"}]')[0]
        self.assertIn("content/page/guests/nessuno", errors)
        self.assertIn("static/guest_images/nessuno.jpg", errors)

    def test_missing_data_file_warns(self):
        self.guest()
        os.remove(os.path.join(self.root, "data/guests/mariorossi.json"))
        self.assertIn("data/guests", self.check(guests='[{"mariorossi": "mario_rossi.jpg"}]')[1])

    def test_unreadable_guest_list(self):
        self.assertIn("guests", self.check(guests="mariorossi")[0])


class Links(unittest.TestCase):
    def test_bad_links(self):
        for text in ("[a]()", "[a]( )", "[a][http://x.it]", "[a][https://x.it]",
                     "![i]()", "[a](https://x.it"):
            with self.subTest(text):
                self.assertEqual(len(ce.link_problems(text)), 1)

    def test_good_links(self):
        for text in ("[a](https://x.it)", "[a](https://it.wikipedia.org/wiki/A_(b))",
                     "[a][rif]", "`[a]()`", "```\n[a]()\n```", "Pointer[315]: titolo",
                     "[https://t.me/x](https://t.me/x)", "[[1]](https://x.it)"):
            with self.subTest(text):
                self.assertEqual(ce.link_problems(text), [])


class Audio(Base):
    def test_unreachable_is_only_a_warning(self):
        def opener(request, timeout):
            raise urllib.error.URLError("boom")
        errors, warnings = self.check(probe=lambda url: ce.probe_audio(url, opener))
        self.assertEqual(errors, "")
        self.assertIn("https://audio.example/pointer315.mp3", warnings)

    def test_size_mismatch_warns(self):
        self.assertIn("999", self.check(probe=lambda url: (None, 999))[1])
        self.assertEqual(self.check(probe=lambda url: (None, 1000)), ("", ""))


class CommandLine(Base):
    def run_main(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = ce.main(["--root", self.root, "--offline"] + list(args))
        return code, out.getvalue()

    def test_exit_code_and_report(self):
        good = self.episode()
        self.assertEqual(self.run_main(good)[0], 0)
        report = os.path.join(self.root, "report.md")
        bad = self.episode(folder="316", duration="x")
        code, out = self.run_main("--report", report, bad)
        self.assertEqual(code, 1)
        self.assertIn("duration", out)
        with open(report, encoding="utf-8") as f:
            self.assertIn("content/post/316/index.md", f.read())

    def test_report_neutralises_markdown_from_the_pull_request(self):
        report = os.path.join(self.root, "report.md")
        self.run_main("--report", report, self.episode(artwork="`@someone`.png"))
        with open(report, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("``@someone", text)
        self.assertEqual(text.count("`") % 2, 0)

    def test_no_files(self):
        self.assertEqual(self.run_main()[0], 0)

    def test_an_old_episode_without_description_only_warns(self):
        def git(*args):
            subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@example.com",
                            "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)

        def write(folder, text):
            path = pathlib.Path(self.root, "content", "post", folder, "index.md")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

        git("init", "-q")
        write("1", "---\ntitle: a\ndescription:\n---\n")
        write("2", "---\ntitle: b\ndescription: testo\n---\n")
        git("add", "-A")
        git("commit", "-qm", "base")
        write("1", "---\ntitle: a2\ndescription:\n---\n")
        write("2", "---\ntitle: b2\ndescription:\n---\n")
        write("3", "---\ntitle: c\ndescription:\n---\n")
        git("add", "-A")
        git("commit", "-qm", "change")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ce.main(["--changed-since", "HEAD^1", "--offline", "--root", self.root])
        lines = [line for line in out.getvalue().splitlines() if "description" in line]
        self.assertEqual([line.split()[0] for line in lines], ["WARN", "ERROR", "ERROR"])

    def test_changed_files_from_git(self):
        def git(*args):
            subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@t",
                            "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"] + list(args),
                           check=True, capture_output=True)
        git("init", "-q")
        self.episode(folder="1")
        self.episode(folder="2")
        write(self.root, "content/post/3/index.md", "x")
        self.episode(folder="4")
        git("add", "-A")
        git("commit", "-qm", "base")
        self.episode(folder="1", body="cambiato\n")
        self.episode(folder="2", body="anche questo\n")
        write(self.root, "content/post/2/stats $(id).png", "img")
        write(self.root, "content/post/4/transcript.json", "[]")
        os.remove(os.path.join(self.root, "content/post/3/index.md"))
        write(self.root, "content/post/città/index.md", "---\n---\n")
        write(self.root, "content/post/_index.md", "---\ntitle: Post\n---\n")
        git("add", "-A")
        git("commit", "-qm", "change")
        found = [os.path.relpath(p, self.root) for p in ce.changed_episodes(self.root, "HEAD^1")]
        self.assertEqual(found, ["content/post/1/index.md", "content/post/2/index.md",
                                 "content/post/città/index.md"])


if __name__ == "__main__":
    unittest.main()
