"""Episode pages name their guests and topics, each as a link to its own page."""

import json
import os
import re
import shutil
import tempfile
import unittest

from test_episode_pages import ROOT, Tree, build, write

# Front matter of the made-up episodes. The guests and their images are the real ones.
EPISODES = {
    1: 'guests: [{"marcogaido": "marco_gaido.jpg"}]\ntags: ["Intelligenza Artificiale", "Open source"]',
    2: 'guests: [{"senzafoto": ""}, {"fotomancante": "non_esiste.jpg"}]',
    3: 'tags: ["Open source"]',
    4: "",
}


@unittest.skipUnless(shutil.which("hugo"), "hugo is not installed")
class AboutBlockTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        content = os.path.join(cls.tmp.name, "content")
        for number, matter in EPISODES.items():
            write(os.path.join(content, "post", str(number), "index.md"),
                  f'---\ntitle: "Pointer[{number}]: prova"\ndate: 2020-01-0{number}\ntype: episode\n'
                  f"podcast: pointer{number}.mp3\n{matter}\n---\nNote.\n")
        # A guest who has a page but no data file and no picture.
        write(os.path.join(content, "page", "guests", "senzafoto", "senzafoto.md"),
              '---\ntitle: "Ada Senza Foto"\ntype: guests\nslug: guests/senzafoto\n'
              "layout: guestPage\n---\n")
        # The topic pages are made by this file.
        os.makedirs(os.path.join(content, "tags"))
        shutil.copy(os.path.join(ROOT, "content", "tags", "_content.gotmpl"),
                    os.path.join(content, "tags"))
        cls.public = build(cls.tmp.name)

    def page(self, number):
        return Tree(os.path.join(self.public, "p", f"pointer{number}-prova", "index.html")).root

    def links(self, number, cls):
        lists = self.page(number).find("ul", cls)
        return [(a.attrs["href"], a.text) for ul in lists for a in ul.find("a")]

    def labels(self, number):
        return [h.text for h in self.page(number).find("h2", "pp-about__label")]

    def test_guest_is_named_and_linked_with_the_photo(self):
        with open(os.path.join(ROOT, "data", "guests", "marcogaido.json"), encoding="utf-8") as handle:
            name = json.load(handle)["Name"]
        self.assertEqual(self.links(1, "pp-guests"), [("/guests/marcogaido", name)])
        (guests,) = self.page(1).find("ul", "pp-guests")
        (photo,) = guests.find("img")
        self.assertIn("marco_gaido", photo.attrs["src"])
        self.assertEqual(photo.attrs["alt"], "")  # the name is next to it

    def test_guests_without_a_picture_are_still_named_and_linked(self):
        self.assertEqual(self.links(2, "pp-guests"),
                         [("/guests/senzafoto", "Ada Senza Foto"),
                          ("/guests/fotomancante", "fotomancante")])
        (guests,) = self.page(2).find("ul", "pp-guests")
        self.assertEqual(guests.find("img"), [])

    def test_topics_link_to_their_pages(self):
        self.assertEqual(sorted(self.links(1, "pp-topics")),
                         [("/tags/intelligenza-artificiale/", "Intelligenza Artificiale"),
                          ("/tags/open-source/", "Open source")])
        for href, _ in self.links(1, "pp-topics"):
            self.assertTrue(os.path.isfile(os.path.join(self.public, href[1:], "index.html")), href)

    def test_headings_follow_what_the_episode_has(self):
        self.assertEqual(self.labels(1), ["Ospite", "Argomenti"])
        self.assertEqual(self.labels(2), ["Ospiti"])
        self.assertEqual(self.labels(3), ["Argomento"])
        self.assertEqual(self.page(4).find(cls="pp-about"), [])

    def test_the_block_comes_before_the_description_and_is_not_repeated(self):
        page = self.page(1)
        (section,) = page.find("section", "pp-episode")
        elements = [c for c in section.children if not isinstance(c, str)]
        self.assertEqual(elements[0].attrs.get("class"), "pp-about")
        self.assertEqual(page.find(cls="article-tags"), [])
        self.assertEqual(page.find(cls="guests-container"), [])


class GuestFrontMatterTest(unittest.TestCase):
    def test_every_guest_of_an_episode_has_a_page(self):
        posts = os.path.join(ROOT, "content", "post")
        seen = 0
        for folder in sorted(os.listdir(posts)):
            path = os.path.join(posts, folder, "index.md")
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8-sig") as handle:
                found = re.search(r"^guests:[ \t]*(\[.*\])[ \t]*$", handle.read(), re.M)
            for guest in json.loads(found.group(1)) if found else []:
                for slug in guest:
                    seen += 1
                    with self.subTest(episode=folder, guest=slug):
                        self.assertTrue(os.path.isfile(os.path.join(
                            ROOT, "content", "page", "guests", slug, slug + ".md")))
        self.assertGreater(seen, 100)


if __name__ == "__main__":
    unittest.main()
