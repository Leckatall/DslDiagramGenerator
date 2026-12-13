"""Stage 3: the page fits the painted drawing exactly (spec F). Expected
widths are derived by hand from measured boxes and labels."""

import dataclasses
import unittest

import test_frame_safety as fs
import test_layout as base

from dsl_diagram.model import Code, DiagramError, Fonts

CONSOLAS = Fonts(base._face("consola", False), base._face("consolab", True))
BUILD = (base.EXAMPLES / "build.diagram").read_text(encoding="utf-8")
PAIR = 'a = component "A"\nb = component "B"\na -> b "{}"\nb -> a "{}"\n'
LONG = "Publishes the current result"


def build_config(cap):
    kinds = {**base.KINDS, "job": "box", "artifact": "box"}
    return dataclasses.replace(base.config(cap), title_px=18, label_px=16, wrap_px=140, kinds=kinds)


def painted(scene):
    rects = [f.rect for f in scene.frames] + [n.rect for n in scene.nodes] + [e.label_rect for e in scene.edges]
    xs = [x for r in rects for x in (r.left, r.right)]
    xs += [x + s for e in scene.edges for x, _ in e.shaft for s in (-1, 1)] + [x for e in scene.edges for x, _ in e.head]
    return min(xs), max(xs)


class FittingTests(unittest.TestCase):
    def test_build_fits_180_with_unchanged_text(self):
        d, scene = fs.build(BUILD, build_config(180), CONSOLAS)
        fs.check(self, d, scene)
        self.assertEqual(scene.edge(1).label[0].text, 'emit "a<b"')
        centres = {2 * n.rect.left + n.rect.width for n in scene.nodes} | {2 * scene.edge(1).points[0][0]}
        self.assertEqual(len(centres), 1)
        # Label 88 + lane_text 8 left of the lane; half of the 114 px box to the right.
        self.assertEqual(scene.width, 96 + 57)

    def test_asymmetric_labels_on_both_sides(self):
        for first, second in (("go", LONG), (LONG, "go")):
            with self.subTest(first=first):
                d, scene = fs.build(PAIR.format(first, second))
                fs.check(self, d, scene)
                left, right = (scene.edge(k).label_rect.width for k in (1, 2))
                self.assertEqual(scene.width, max(48, 20 + left) + max(48, 20 + right))

    def test_tight_boundary_and_neighbouring_caps(self):
        cases = {
            "pair": (PAIR.format("go", LONG), base.config),
            "build": (BUILD, build_config),
            "bypass": ('a = component "A"\nb = component "B"\nc = component "C"\na -> c "skip"\n', base.config),
            "title": (('layer "A frame title much wider than its content" {\n    a = component "A"\n'
                      '    b = component "B"\n}\na -> b "go"\n'), base.config),
            "unbreakable": ('a = component "Anunbreakabletitlewiderthananycap"\n', base.config),
            "anchored": (('group "G" across {\n a = component "A"\n b = component "Bbbbbbbbbbbbbbbbbbbbbb"\n}\n'
                         'c = component "C"\nc under b\nb -> c "down"\n'), base.config),
        }
        for name, (text, cfg) in cases.items():
            fonts = CONSOLAS if name == "build" else base.FONTS
            with self.subTest(name=name):
                wide = fs.build(text, cfg(4000), fonts)[1]
                self.assertEqual(painted(wide), (0, wide.width))
                for cap in (wide.width, wide.width + 1):
                    self.assertEqual(fs.build(text, cfg(cap), fonts)[1], wide)
                with self.assertRaises(DiagramError) as caught:
                    fs.build(text, cfg(wide.width - 1), fonts)
                diag = caught.exception.diagnostics[0]
                self.assertEqual(diag.code, Code.WIDTH)
                self.assertIn(str(wide.width), diag.message)

    def test_opening_reference_boundary_is_retained(self):
        for cap in (692, 693):
            self.assertEqual(base.render(base.OPENING, base.config(cap, True)).width, 692)
        with self.assertRaises(DiagramError):
            base.render(base.OPENING, base.config(691, True))
        longer = base.OPENING.replace("Announces position", "Announces a new position")
        self.assertLessEqual(base.render(longer, base.config(691, True)).width, 691)


if __name__ == "__main__":
    unittest.main()
