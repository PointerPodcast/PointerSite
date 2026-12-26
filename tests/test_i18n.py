"""The Italian UI strings must cover every key of the theme's English file."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGLISH = os.path.join(ROOT, "themes", "hugo-theme-stack-podcast", "i18n", "en.yaml")
ITALIAN = os.path.join(ROOT, "i18n", "it.yaml")

LINE_RE = re.compile(r"^( *)([A-Za-z0-9_]+):(.*)$")
PLACEHOLDER_RE = re.compile(r"\{\{.*?\}\}|#[A-Z_]+")


def leaves(path):
    """Map 'a.b.other' to its value for the plain nested mappings used by i18n files."""
    result, stack = {}, []
    with open(path, encoding="utf-8") as f:
        for line in f:
            m = LINE_RE.match(line.rstrip("\n"))
            if not m:
                continue
            indent, key, value = len(m.group(1)), m.group(2), m.group(3).strip()
            while stack and stack[-1][0] >= indent:
                stack.pop()
            stack.append((indent, key))
            if value:
                result[".".join(k for _, k in stack)] = value.strip("\"'")
    return result


@unittest.skipUnless(os.path.isfile(ENGLISH), "the theme submodule is not checked out")
class ItalianStrings(unittest.TestCase):
    def test_same_keys_as_english(self):
        self.assertEqual(sorted(leaves(ITALIAN)), sorted(leaves(ENGLISH)))

    def test_same_placeholders_as_english(self):
        italian = leaves(ITALIAN)
        for key, value in leaves(ENGLISH).items():
            with self.subTest(key=key):
                self.assertEqual(sorted(PLACEHOLDER_RE.findall(italian.get(key, ""))),
                                 sorted(PLACEHOLDER_RE.findall(value)))


if __name__ == "__main__":
    unittest.main()
