import datetime
import os
import shutil
import subprocess
import tempfile
import unittest
import uuid
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PODCAST = "{https://podcastindex.org/namespace/1.0}"
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
# UUIDv5 namespace defined by the Podcast Index for <podcast:guid>.
GUID_NAMESPACE = uuid.UUID("ead4c236-bf58-58c6-a2c6-a6b28d128cb6")
# Real episodes that once had no duration.
DURATIONS = {"auguri_reti_unificate": "00:09:04", "pointer_evolve": "00:01:54"}


@unittest.skipUnless(shutil.which("hugo"), "hugo is not installed")
class ChannelTagsTest(unittest.TestCase):
    """Builds the feed with the real config.toml and without the theme."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "layouts"))
            shutil.copy(os.path.join(ROOT, "layouts", "rss.xml"), os.path.join(d, "layouts"))
            shutil.copytree(os.path.join(ROOT, "layouts", "partials", "description"),
                            os.path.join(d, "layouts", "partials", "description"))
            shutil.copytree(os.path.join(ROOT, "layouts", "partials", "episode"),
                            os.path.join(d, "layouts", "partials", "episode"))
            shutil.copytree(os.path.join(ROOT, "data"), os.path.join(d, "data"))
            with open(os.path.join(ROOT, "config.toml"), encoding="utf-8") as f:
                # The copy is not a git repository, where enableGitInfo makes Hugo stop.
                config = [line for line in f
                          if not line.startswith(("theme =", "enableGitInfo"))]
            with open(os.path.join(d, "config.toml"), "w", encoding="utf-8") as f:
                f.writelines(config)
            for name in DURATIONS:
                shutil.copytree(os.path.join(ROOT, "content", "post", name),
                                os.path.join(d, "content", "post", name))
            out = os.path.join(d, "public")
            subprocess.run(
                ["hugo", "--source", d, "--destination", out, "--cacheDir", os.path.join(d, "cache")],
                check=True, capture_output=True)
            cls.channel = ET.parse(os.path.join(out, "index.xml")).find("channel")

    def test_podcast_guid_is_derived_from_the_feed_url(self):
        expected = str(uuid.uuid5(GUID_NAMESPACE, "pointerpodcast.it/index.xml"))
        self.assertEqual(self.channel.findtext(PODCAST + "guid"), expected)

    def test_feed_is_locked(self):
        self.assertEqual(self.channel.findtext(PODCAST + "locked"), "yes")

    def test_copyright_ends_in_the_build_year(self):
        year = datetime.date.today().year
        self.assertEqual(self.channel.findtext("copyright"), f"© 2019-{year} PointerPodcast")

    def test_episodes_have_their_duration(self):
        found = {item.findtext("link").rstrip("/").rsplit("/", 1)[-1]: item.findtext(ITUNES + "duration")
                 for item in self.channel.findall("item")}
        self.assertCountEqual(found.values(), DURATIONS.values(), found)


if __name__ == "__main__":
    unittest.main()
