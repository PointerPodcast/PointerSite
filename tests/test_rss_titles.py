import os
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = "baseURL = 'https://example.org/'\n[params.podcast]\nhosting = 'https://example.org/'\n"


@unittest.skipUnless(shutil.which("hugo"), "hugo is not installed")
class ItemTitleTest(unittest.TestCase):
    def test_only_the_first_character_is_upper_cased(self):
        titles = {
            "pointer[1]: the iPhone and macOS": "Pointer[1]: the iPhone and macOS",
            "èpisode about gRPC": "Èpisode about gRPC",
            "Already Capitalised: a DevOps story": "Already Capitalised: a DevOps story",
        }
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "layouts"))
            os.makedirs(os.path.join(d, "content", "episode"))
            shutil.copy(os.path.join(ROOT, "layouts", "rss.xml"), os.path.join(d, "layouts"))
            shutil.copytree(os.path.join(ROOT, "layouts", "partials", "description"),
                            os.path.join(d, "layouts", "partials", "description"))
            shutil.copytree(os.path.join(ROOT, "layouts", "partials", "episode"),
                            os.path.join(d, "layouts", "partials", "episode"))
            shutil.copytree(os.path.join(ROOT, "data"), os.path.join(d, "data"))
            with open(os.path.join(d, "hugo.toml"), "w", encoding="utf-8") as f:
                f.write(CONFIG)
            for number, title in enumerate(titles, start=1):
                path = os.path.join(d, "content", "episode", f"{number}.md")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(f"---\ntitle: '{title}'\ndate: 2020-01-0{number}\n---\n")
            out = os.path.join(d, "public")
            subprocess.run(
                ["hugo", "--source", d, "--destination", out, "--cacheDir", os.path.join(d, "cache")],
                check=True, capture_output=True)
            feed = ET.parse(os.path.join(out, "index.xml"))
        found = [title.text for title in feed.findall("channel/item/title")]
        self.assertCountEqual(found, titles.values())


if __name__ == "__main__":
    unittest.main()
