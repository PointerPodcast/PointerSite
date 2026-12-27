import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import split_descriptions as split


class SplitParagraphsTest(unittest.TestCase):
    def check(self, text, *expected):
        self.assertEqual(split.split_paragraphs(text)[0], list(expected))

    def test_emoji_after_a_sentence_opens_a_paragraph(self):
        self.check("🤖 Uno. Due! 📝 Tre? 👀 Quattro",
                   "🤖 Uno. Due!", "📝 Tre?", "👀 Quattro")

    def test_no_space_between_full_stop_and_emoji(self):
        self.check("Fine.🤖 Non male", "Fine.", "🤖 Non male")

    def test_closing_bracket_after_the_full_stop(self):
        self.check("Libri. (Cit.) 🥷🏻 Nonostante", "Libri. (Cit.)", "🥷🏻 Nonostante")

    def test_emoji_sequences_are_not_cut(self):
        self.check("A. 👨🏻‍💻 B. 🏄‍♂️  C. ⚡️D. 🇮🇹 E",
                   "A.", "👨🏻‍💻 B.", "🏄‍♂️  C.", "⚡️D.", "🇮🇹 E")

    def test_emoji_in_the_middle_of_a_sentence_stays(self):
        self.check("Mangiamo la pizza 🍕! Parlare di nerd 🤓) che bello",
                   "Mangiamo la pizza 🍕! Parlare di nerd 🤓) che bello")
        self.check("Tanto 😁 per cambiare", "Tanto 😁 per cambiare")

    def test_emoji_closing_a_paragraph_stays(self):
        self.check("Grazie a tutti! 😄", "Grazie a tutti! 😄")
        self.check("Ciao ascoltatori 😄! 🤖 L'argomento",
                   "Ciao ascoltatori 😄!", "🤖 L'argomento")

    def test_missing_punctuation_before_a_capitalised_sentence(self):
        self.check("Ha fatto il resto 👾 Luca ci racconta", "Ha fatto il resto", "👾 Luca ci racconta")

    def test_brand_names_may_start_in_lowercase(self):
        self.check("Da xAI.  🤖 xAI è un'azienda", "Da xAI.", "🤖 xAI è un'azienda")

    def test_adjacent_emoji_open_one_paragraph(self):
        self.check("Fine. 🦣 🦋 Torniamo", "Fine.", "🦣 🦋 Torniamo")

    def test_adjacent_emoji_without_punctuation(self):
        self.check("È terrificante 😨 🍿 Visto che", "È terrificante 😨", "🍿 Visto che")

    def test_colon_introducing_a_list(self):
        self.check("🔥 In questo episodio: 🐍 Python", "🔥 In questo episodio:", "🐍 Python")

    def test_existing_line_breaks_are_kept(self):
        self.check("Uno.\n \nDue. 🤔 Tre.\n", "Uno.", "Due.", "🤔 Tre.")

    def test_text_without_emoji_is_one_paragraph(self):
        self.check("Uno. Due! Tre? Quattro: Cinque", "Uno. Due! Tre? Quattro: Cinque")

    def test_doubtful_places_are_reported(self):
        self.assertTrue(split.split_paragraphs("Il resto 👾 Luca ci racconta")[1])
        self.assertTrue(split.split_paragraphs("Fine. 🦣 🦋 Torniamo")[1])
        self.assertFalse(split.split_paragraphs("Fine. 🦋 Torniamo")[1])


FRONT_MATTER = """---
title: "Pointer[1]: Prova"
description: {value}
date: 2026-01-01
---
Testo con 🤖. 🤖 non si tocca.
"""


class RewriteTest(unittest.TestCase):
    def rewrite(self, value):
        return split.rewrite(FRONT_MATTER.format(value=value))[0]

    def test_only_the_description_changes(self):
        self.assertEqual(self.rewrite('"🤖 Uno \\"due\\". 📝 Tre"'),
                         FRONT_MATTER.format(value='|\n  🤖 Uno "due".\n\n  📝 Tre'))

    def test_single_quoted_value(self):
        self.assertIn("|\n  🤖 L'uno.\n\n  📝 Due\ndate:", self.rewrite("'🤖 L''uno. 📝 Due'"))

    def test_multi_line_quoted_value_and_escapes(self):
        self.assertIn("|\n  Uno due.\n\n  Tre.\n\n  🤔 Quattro\ndate:",
                      self.rewrite('"Uno\ndue.\n\nTre. \\n 🤔 Quattro\n"'))

    def test_without_emoji_nothing_changes(self):
        for value in ('"Uno. Due"', '"Uno.\n\nDue"', '""', ""):
            source = FRONT_MATTER.format(value=value)
            self.assertEqual(split.rewrite(source)[0], source)

    def test_one_paragraph_is_left_alone(self):
        source = FRONT_MATTER.format(value='"🤖 Uno solo 😄"')
        self.assertEqual(split.rewrite(source)[0], source)

    def test_running_twice_changes_nothing_more(self):
        once = self.rewrite('"🤖 Uno. 📝 Due"')
        self.assertEqual(split.rewrite(once)[0], once)


if __name__ == "__main__":
    unittest.main()
