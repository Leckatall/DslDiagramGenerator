"""G15 task 1: XML text helpers and deterministic numbers (_xml.py)."""

import math
import unittest
from fractions import Fraction

from dsl_diagram._xml import check_text, escape, number, xml_char_ok


class EscapeTest(unittest.TestCase):
    def test_escapes_once_for_text_and_attributes(self):
        self.assertEqual(escape("a<b & \"c\" 'd' >"),
                         "a&lt;b &amp; &quot;c&quot; &#39;d&#39; &gt;")
        self.assertEqual(escape("&amp;"), "&amp;amp;")

    def test_keeps_bidi_and_astral_characters_literally(self):
        self.assertEqual(escape("\u202e\U0001F600]]>"), "\u202e\U0001F600]]&gt;")

    def test_rejects_characters_xml_cannot_hold(self):
        with self.assertRaisesRegex(ValueError, "U\\+0000"):
            check_text("a\x00b", "label")
        with self.assertRaises(TypeError):
            escape(3)  # type: ignore[arg-type]
        self.assertFalse(xml_char_ok("\x00"))


class NumberTest(unittest.TestCase):
    def test_formats_ints_halves_and_hundredths(self):
        cases = [(3, "3"), (-4, "-4"), (0, "0"), (Fraction(5, 2), "2.5"),
                 (Fraction(-1, 2), "-0.5"), (12.25, "12.25"), (7.1, "7.1"),
                 (2.0, "2"), (Fraction(301, 100), "3.01")]
        for value, text in cases:
            with self.subTest(value=value):
                self.assertEqual(number(value), text)

    def test_rejects_bool_nonfinite_and_inexact(self):
        for bad in (True, math.nan, math.inf, Fraction(1, 3), 0.001, "1", None):
            with self.subTest(bad=bad), self.assertRaises((TypeError, ValueError)):
                number(bad)


if __name__ == "__main__":
    unittest.main()
