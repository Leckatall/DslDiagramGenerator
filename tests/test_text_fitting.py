"""G04 text records: defaulted glyph, face and block fields."""

from __future__ import annotations

import unittest
from pathlib import Path

import reference_fonts

from dsl_diagram import metrics
from dsl_diagram.model import FontMetrics, Fonts, Glyph, TextBlock

LATO_REGULAR = reference_fonts.LATO / "Lato-Regular.ttf"
LATO_BOLD = reference_fonts.LATO / "Lato-Bold.ttf"


def face(bold: bool = False) -> FontMetrics:
    return FontMetrics(Path("f.ttf"), "F", bold, "", 1000, 800, -200, 800, -200,
                       {ord("a"): Glyph(500, 0, 500)})


class Records(unittest.TestCase):
    def test_glyph_positional_and_y_bounds(self):
        self.assertEqual(Glyph(500, 1, 499), Glyph(500, 1, 499, 0, 0))
        self.assertEqual(Glyph(500, 1, 499, -10, 700).y_max, 700)

    def test_fs_type_defaults_to_installable(self):
        self.assertEqual(face().fs_type, 0)

    def test_block_api1_positional(self):
        title = TextBlock(("T",), (9,), 9, 20, 20, 16, True)
        label = TextBlock(("x",), (9,), 9, 20, 20, 15, False)
        self.assertEqual((title.role, title.family, title.weight, title.baseline), (None, "", 700, None))
        self.assertEqual(label.weight, 400)
        self.assertEqual(title, TextBlock(("T",), (9,), 9, 20, 20, 16, True, weight=700))
        self.assertEqual(hash(title), hash(TextBlock(("T",), (9,), 9, 20, 20, 16, True)))

    def test_block_new_fields_by_keyword(self):
        block = TextBlock(("Build",), (40,), 40, 22, 22, 17, True,
                          role="title", family="Lato", weight=700, baseline=17)
        self.assertEqual((block.role, block.family, block.baseline), ("title", "Lato", 17))

    def test_fonts_faces_default_to_the_pair(self):
        regular, bold = face(), face(True)
        fonts = Fonts(regular, bold)
        self.assertEqual(dict(fonts.faces), {})
        self.assertIs(fonts.face(), regular)
        self.assertIs(fonts.face("default", 700), bold)
        with self.assertRaises(KeyError):
            fonts.face("mono")

    def test_fonts_faces_by_key_and_weight(self):
        mono = face()
        fonts = Fonts(face(), face(True), {("mono", 400): mono})
        self.assertIs(fonts.face("mono", 400), mono)
        with self.assertRaises(TypeError):
            fonts.faces[("mono", 700)] = mono  # type: ignore[index]


@unittest.skipUnless(LATO_REGULAR.is_file() and LATO_BOLD.is_file(), "Lato faces not provisioned")
class LoadedFace(unittest.TestCase):
    def test_fs_type_read_from_os2(self):
        from fontTools.ttLib import TTFont

        loaded = metrics.load_face(LATO_REGULAR, family="Lato", bold=False)
        self.assertEqual(loaded.fs_type, TTFont(LATO_REGULAR)["OS/2"].fsType)

    def test_glyph_ink_bounds(self):
        loaded = metrics.load_face(LATO_REGULAR, family="Lato", bold=False)
        a, acute, ring, space = (loaded.glyphs[ord(c)] for c in "aÁǺ ")
        self.assertGreater(acute.y_max, a.y_max)
        self.assertGreater(ring.y_max, loaded.y_max)  # outside the face's ink ranges
        self.assertLess(loaded.glyphs[ord("g")].y_min, 0)
        self.assertEqual((space.y_min, space.y_max), (0, 0))


if __name__ == "__main__":
    unittest.main()
