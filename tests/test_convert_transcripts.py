"""Unit tests for scripts/convert_transcripts.py."""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "convert_transcripts.py"
spec = importlib.util.spec_from_file_location("convert_transcripts", SCRIPT)
converter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(converter)


def chunk(start, end, text, **extra):
    return dict(timestamp=[start, end], text=text, **extra)


class SegmentsTest(unittest.TestCase):
    def test_reads_chunks_because_speakers_can_stop_early(self):
        data = {
            "speakers": [chunk(0, 1, "uno", speaker="SPEAKER_00")],
            "chunks": [chunk(0, 1, "uno"), chunk(1, 2, "due")],
        }
        self.assertEqual(converter.segments(data), [[0, "uno"], [1, "due"]])

    def test_keeps_only_start_and_stripped_text(self):
        data = {"chunks": [chunk(2.0, 3.0, "  ciao  ", speaker="SPEAKER_02"), chunk(3, 4, "   ")]}
        self.assertEqual(converter.segments(data), [[2, "ciao"]])

    def test_rounds_start_times_to_a_tenth(self):
        data = {"chunks": [chunk(12.44, 18.0, "a"), chunk(19.0, 20.0, "b")]}
        out = converter.segments(data)
        self.assertEqual(out, [[12.4, "a"], [19, "b"]])
        self.assertIsInstance(out[1][0], int)

    def test_missing_start_takes_the_previous_end(self):
        data = {"chunks": [chunk(0, 5.5, "a"), chunk(None, 8, "b")]}
        self.assertEqual(converter.segments(data), [[0, "a"], [5.5, "b"]])

    def test_start_times_never_go_back(self):
        data = {"chunks": [chunk(10, 12, "a"), chunk(8, 9, "b"), chunk(11, 13, "c")]}
        self.assertEqual(converter.segments(data), [[10, "a"], [10, "b"], [11, "c"]])


class ConvertAllTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name, "source")
        self.posts = Path(tmp.name, "content", "post")
        self.source.mkdir()
        self.posts.mkdir(parents=True)

    def episode(self, folder, podcast):
        post = self.posts / folder
        post.mkdir()
        (post / "index.md").write_text('---\ntitle: "t"\npodcast: %s\n---\nbody\n' % podcast, encoding="utf-8")
        return post

    def transcript(self, folder, name, texts):
        path = self.source / folder
        path.mkdir()
        data = {"chunks": [chunk(i, i + 1, t) for i, t in enumerate(texts)]}
        (path / name).write_text(json.dumps(data), encoding="utf-8")

    def test_matches_the_mp3_name_ignoring_case_and_writes_compact_json(self):
        post = self.episode("3", "Pointer03.mp3")
        self.transcript("03", "pointer03.txt", ["perché", "sì"])
        report = converter.convert_all(self.source, self.posts)
        self.assertEqual((post / "transcript.json").read_text(encoding="utf-8"), '[[0,"perché"],[1,"sì"]]')
        self.assertEqual(report["written"], 1)

    def test_accepts_a_quoted_podcast_name(self):
        post = self.episode("1", '"Pointer1.mp3"')
        self.transcript("1", "pointer1.txt", ["a"])
        converter.convert_all(self.source, self.posts)
        self.assertTrue((post / "transcript.json").is_file())

    def test_reports_episodes_and_sources_without_a_match(self):
        post = self.episode("trailer", "trailer.mp3")
        self.transcript("9", "pointer9.txt", ["a"])
        report = converter.convert_all(self.source, self.posts)
        self.assertFalse((post / "transcript.json").exists())
        self.assertEqual(report["without_transcript"], ["trailer"])
        self.assertEqual(report["unused_sources"], ["9/pointer9.txt"])

    def test_never_deletes_a_transcript_missing_from_the_source_folder(self):
        old = self.episode("1", "pointer1.mp3")
        (old / "transcript.json").write_text('[[0,"old"]]', encoding="utf-8")
        self.episode("2", "pointer2.mp3")
        self.transcript("2", "pointer2.txt", ["new"])
        converter.convert_all(self.source, self.posts)
        self.assertEqual((old / "transcript.json").read_text(encoding="utf-8"), '[[0,"old"]]')


class CommandLineTest(unittest.TestCase):
    def test_the_source_folder_is_a_required_argument(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            converter.main([])
        self.assertNotEqual(stop.exception.code, 0)

    def test_fails_when_the_folder_has_no_transcripts(self):
        with tempfile.TemporaryDirectory() as empty, self.assertRaises(SystemExit) as stop:
            converter.main([empty])
        self.assertIn("No transcripts", str(stop.exception.code))


if __name__ == "__main__":
    unittest.main()
