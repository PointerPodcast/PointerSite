import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import add_podcast_bytes as apb  # noqa: E402

SIZES = {"a.mp3": 123}


def page(nl=b"\n", extra=b""):
    return nl.join([b"---", b'title: "x"', b"podcast: a.mp3", b"type: episode"]) + nl + extra + b"---" + nl + b"body" + nl


class AddBytesTest(unittest.TestCase):
    def test_inserts_after_podcast_line_and_changes_nothing_else(self):
        for nl in (b"\n", b"\r\n"):
            new, status = apb.add_bytes(page(nl), SIZES)
            self.assertEqual(status, "updated")
            self.assertEqual(new, page(nl).replace(b"a.mp3" + nl, b"a.mp3" + nl + b"podcast_bytes: 123" + nl))

    def test_is_idempotent(self):
        once, _ = apb.add_bytes(page(), SIZES)
        self.assertEqual(apb.add_bytes(once, SIZES), (once, "unchanged"))

    def test_corrects_a_wrong_value(self):
        new, status = apb.add_bytes(page(extra=b"podcast_bytes: 1\n"), SIZES)
        self.assertEqual(status, "updated")
        self.assertEqual(new.count(b"podcast_bytes"), 1)
        self.assertIn(b"podcast_bytes: 123\n", new)

    def test_quoted_filename(self):
        data = page().replace(b"a.mp3", b'"a.mp3"')
        self.assertIn(b"podcast_bytes: 123\n", apb.add_bytes(data, SIZES)[0])

    def test_reports_missing_size(self):
        data = page().replace(b"a.mp3", b"b.mp3")
        self.assertEqual(apb.add_bytes(data, SIZES), (data, "missing"))

    def test_episode_without_podcast_is_missing(self):
        data = page().replace(b"podcast: a.mp3\n", b"")
        self.assertEqual(apb.add_bytes(data, SIZES), (data, "missing"))

    def test_ignores_non_episodes_and_body_text(self):
        data = b"---\ntype: post\n---\ntype: episode\npodcast: a.mp3\n"
        self.assertEqual(apb.add_bytes(data, SIZES), (data, "skipped"))

    def test_main_rewrites_files_and_fails_on_missing(self):
        with tempfile.TemporaryDirectory() as d:
            sizes = os.path.join(d, "sizes.txt")
            with open(sizes, "w") as f:
                f.write("a.mp3 123\n")
            content = os.path.join(d, "content")
            os.mkdir(content)
            md = os.path.join(content, "e.md")
            with open(md, "wb") as f:
                f.write(page(b"\r\n"))
            self.assertEqual(apb.main([content, sizes]), 0)
            with open(md, "rb") as f:
                self.assertIn(b"podcast_bytes: 123\r\n", f.read())
            with open(md, "wb") as f:
                f.write(page().replace(b"a.mp3", b"b.mp3"))
            self.assertEqual(apb.main([content, sizes]), 1)


if __name__ == "__main__":
    unittest.main()
