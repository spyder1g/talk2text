"""Rule-based fallback + snippets. Run: py -3.14 -m unittest tests.test_formatter"""

import unittest

from app.formatter import apply_snippets, format_transcript, scrub_dashes


class Formatter(unittest.TestCase):
    def test_fillers_and_punctuation(self):
        self.assertEqual(format_transcript("um hello there comma how are you question mark"),
                         "Hello there, how are you?")

    def test_scratch_that(self):
        self.assertEqual(format_transcript("send it today. scratch that send it tomorrow"),
                         "Send it tomorrow")

    def test_new_paragraph(self):
        self.assertEqual(format_transcript("hi new paragraph thanks"), "Hi\n\nThanks")

    def test_dashes_never_survive(self):
        self.assertEqual(scrub_dashes("fast — and cheap"), "fast, and cheap")

    def test_very_casual(self):
        self.assertEqual(format_transcript("Sounds good. See you then.", "very_casual"),
                         "sounds good. see you then")


class Snippets(unittest.TestCase):
    S = [["my booking link", "https://cal.com/x/intro"]]

    def test_whole_dictation_is_trigger(self):
        self.assertEqual(apply_snippets("My booking link.", self.S), "https://cal.com/x/intro")

    def test_inline_trigger(self):
        self.assertEqual(apply_snippets("Here is my booking link, grab a slot.", self.S),
                         "Here is https://cal.com/x/intro, grab a slot.")

    def test_no_partial_word_match(self):
        self.assertEqual(apply_snippets("my booking linkage", self.S), "my booking linkage")


if __name__ == "__main__":
    unittest.main()
