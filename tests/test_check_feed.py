import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import check_site  # noqa: E402

FEED = ("<rss><channel><title>t</title><link>l</link><description>d</description><item>"
        "<title>e</title><guid>g</guid><pubDate>p</pubDate><enclosure url='u' LENGTH/>"
        "</item></channel></rss>")


def problems(length_attr):
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "index.xml"), "w") as f:
            f.write(FEED.replace("LENGTH", length_attr))
        return check_site.c2(d)


class EnclosureLengthTest(unittest.TestCase):
    def test_positive_length_passes(self):
        self.assertEqual(problems("length='10'"), [])

    def test_bad_lengths_fail(self):
        for attr in ("", "length=''", "length='0'", "length='-1'", "length='abc'"):
            with self.subTest(attr=attr):
                self.assertEqual(problems(attr), ["item 'e' missing or zero enclosure length"])


if __name__ == "__main__":
    unittest.main()
