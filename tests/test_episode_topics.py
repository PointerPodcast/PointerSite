"""The topics of new episodes: the boxes of the pull request form match data/topics.json,
and the episode check looks at `tags`.
"""
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_episodes as ce  # noqa: E402

NAMES = [t["name"] for t in json.loads(ce.read(os.path.join(ROOT, "data", "topics.json")))]


class Form(unittest.TestCase):
    def test_the_boxes_are_the_topics_of_the_site(self):
        template = ce.read(os.path.join(ROOT, ".github", "pull_request_template.md"))
        section = re.search(r"^## Argomenti\n(.*?)^## ", template, re.S | re.M).group(1)
        lines = re.sub(r"<!--.*?-->", "", section, flags=re.S).strip().split("\n")
        self.assertEqual(lines, ["- [ ] " + name for name in NAMES],
                         "update \"## Argomenti\" in the template to match data/topics.json")


class Check(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.write("data/topics.json", ce.read(os.path.join(ROOT, "data", "topics.json")))

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def check(self, tags):
        """The messages about topics for an episode with these front matter lines."""
        path = self.write("content/post/315/index.md", "---\ntitle: x\n%s\ntype: episode\n---\n" % tags)
        return [[m for m in found if "argomento" in m] for found in ce.check_file(path, self.root)]

    def test_no_topic_is_only_a_warning(self):
        for tags in ("", "tags:", "tags: []"):
            with self.subTest(tags):
                errors, warnings = self.check(tags)
                self.assertEqual(errors, [])
                self.assertIn("nessun argomento", warnings[0])

    def test_known_topics_are_accepted_however_the_list_is_written(self):
        for tags in ('tags: ["Privacy", "Serie TV, libri e musica"]', "tags: ['Privacy'] # nota",
                     'Tags:\n    - "Privacy"\n    - Serie TV, libri e musica', "tags:\n- Privacy # nota"):
            with self.subTest(tags):
                self.assertEqual(self.check(tags), [[], []])

    def test_every_name_in_the_list_is_accepted(self):
        self.assertEqual(self.check("tags: " + json.dumps(NAMES, ensure_ascii=False)), [[], []])

    def test_an_unknown_tag_is_an_error(self):
        for tags in ('tags: ["Privacy", "Cucina"]', "tags:\n  - Cucina", "tags: [Cucina]", 'tags: "Cucina"'):
            with self.subTest(tags):
                errors, warnings = self.check(tags)
                self.assertEqual(errors, ["tags: argomento che non è in data/topics.json: Cucina"])
                self.assertEqual(warnings, [])


if __name__ == "__main__":
    unittest.main()
