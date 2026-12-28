"""The guest of episode 49 has a profile under the slug the episode uses."""
import glob
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import check_episodes  # noqa: E402


class GulliProfileTest(unittest.TestCase):
    def test_episode_49_has_no_guest_warning(self):
        path = os.path.join(ROOT, "content", "post", "49", "index.md")
        errors, warnings = check_episodes.check_file(path, ROOT)
        self.assertEqual([m for m in errors + warnings if m.startswith("guests:")], [])

    def test_listed_once_with_matching_file_name_and_url(self):
        # The guest list shows every file in data/guests, so a second file
        # for the same person would show them twice.
        found = []
        for path in glob.glob(os.path.join(ROOT, "data", "guests", "*.json")):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if data["Name"] == "Antonio Gulli":
                found.append((os.path.basename(path), data["url"]))
        self.assertEqual(found, [("antoniogulli.json", "antoniogulli")])


if __name__ == "__main__":
    unittest.main()
