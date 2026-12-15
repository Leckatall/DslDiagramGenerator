"""C10 language contract (G01): the theming fixture resolves to exactly the
values in the plan's expected table, light / dark, through the real
built-in registry."""

from __future__ import annotations

import unittest
from pathlib import Path

from dsl_diagram._style import (
    ColourMode,
    ContrastCheck,
    HeadStyle,
    ModeColour,
    TextRole,
)
from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.providers import load_registry

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "theming"

PAPER = ModeColour("#ffffff", "#11151b")
FILL = ModeColour("#eef2f7", "#1e2631")
INK = ModeColour("#1b2430", "#e8edf4")
LINE = ModeColour("#4a5a70", "#9fb3cc")
NONE = ModeColour("none", "none")
JOB_FILL = ModeColour("#e3effc", "#17304d")
JOB_STROKE = ModeColour("#2f6db5", "#7fb0ec")
ARTIFACT_FILL = ModeColour("#fdf0dc", "#3a2a14")
ARTIFACT_STROKE = ModeColour("#a86a1c", "#e0a75a")
HIGHLIGHT = ModeColour("#c0392b", "#ff8a7a")
GROUP_TEXT = ModeColour("#4b3a80", "#c9bdf0")


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config(FIXTURE / "pipeline.toml")
        cls.registry = load_registry((), cls.config)

    def resolved(self, name: str):
        path = FIXTURE / name
        text = path.read_text(encoding="utf-8")
        return resolve(parse(text, name), self.config, self.registry)

    def test_project_defaults(self):
        config = self.config
        self.assertEqual(config.mode, ColourMode.AUTO)
        self.assertIsNone(config.font_delivery)
        self.assertEqual(config.contrast_check, ContrastCheck.WARN)
        self.assertEqual(list(config.fonts), ["default"])
        self.assertEqual(config.fonts["default"].family, "Lato")
        self.assertEqual(config.files, (config.path, config.regular, config.bold))

    def test_styled(self):
        d = self.resolved("styled.diagram")
        s = d.styles
        self.assertEqual(s.canvas.background, PAPER)
        self.assertEqual(s.canvas.surface, PAPER)

        build = s.frames[(0,)]
        self.assertEqual(build.stroke, ModeColour("#7a63b3", "#a28cd8"))
        self.assertEqual(build.dash, (6, 3))
        self.assertEqual(build.fill, PAPER)
        self.assertEqual(build.text(TextRole.HEADING).colour, ModeColour("#4b3a80", "#d9ccff"))
        self.assertEqual((build.stroke_width, build.radius, build.content_wrap_px), (2, 8, None))

        compile_ = s.elements["compile"]
        self.assertEqual(compile_.fill, JOB_FILL)
        self.assertEqual(compile_.stroke, JOB_STROKE)
        self.assertEqual(compile_.stroke_width, 1)
        self.assertEqual(compile_.text(TextRole.DESCRIPTION).colour, GROUP_TEXT)
        self.assertEqual(compile_.text(TextRole.TYPE).colour, INK)
        self.assertEqual(compile_.content_wrap_px, 150)
        self.assertEqual(d.element("compile").description.raw, "Build the distributable")
        self.assertEqual(d.element("compile").type.raw, "CI job")

        output = s.elements["output"]
        self.assertEqual(output.fill, ARTIFACT_FILL)
        self.assertEqual(output.stroke, HIGHLIGHT)
        self.assertEqual(output.stroke_width, 3)
        self.assertEqual(output.radius, 0)

        edge = s.messages[1]
        self.assertEqual((edge.stroke, edge.head), (HIGHLIGHT, HIGHLIGHT))
        self.assertEqual((edge.stroke_width, edge.head_size, edge.label_padding), (3, 12, 0))
        self.assertEqual(edge.dash, ())
        self.assertEqual(edge.head_style, HeadStyle.FILLED)
        self.assertEqual(edge.label.colour, GROUP_TEXT)
        self.assertEqual(edge.label_backing, PAPER)

    def test_plain(self):
        s = self.resolved("plain.diagram").styles
        package = s.frames[(0,)]
        self.assertEqual((package.fill, package.stroke, package.dash, package.radius,
                          package.stroke_width), (PAPER, LINE, (4, 4), 8, 2))
        fetch, bundle = s.elements["fetch"], s.elements["bundle"]
        self.assertEqual((fetch.fill, fetch.stroke, fetch.stroke_width, fetch.radius),
                         (JOB_FILL, JOB_STROKE, 2, 8))
        self.assertEqual((bundle.fill, bundle.stroke, bundle.stroke_width, bundle.radius),
                         (ARTIFACT_FILL, ARTIFACT_STROKE, 2, 0))
        edge = s.messages[1]
        self.assertEqual((edge.stroke, edge.head, edge.label.colour), (LINE, LINE, INK))
        self.assertEqual(edge.label_backing, PAPER)

    def test_sources_cite_winning_values(self):
        s = self.resolved("styled.diagram").styles
        spans = self.config.value_spans
        output = s.elements["output"]
        self.assertEqual(output.sources["stroke_width"], spans["styles.highlight.stroke_width"])
        self.assertEqual(output.sources["radius"], spans["kind_styles.artifact.radius"])
        self.assertEqual(output.sources["stroke"], spans["styles.highlight.stroke"])
        self.assertEqual(output.sources["dark.stroke"], spans["styles.highlight.dark.stroke"])
        self.assertNotIn("content_wrap_px", output.sources)
        self.assertEqual(s.messages[1].sources["head_size"], spans["styles.highlight.head_size"])

    def test_text_fallbacks(self):
        s = self.resolved("styled.diagram").styles
        title = s.elements["compile"].text(TextRole.TITLE)
        self.assertEqual((title.font, title.size_px, title.weight), ("default", 16, 700))
        description = s.elements["compile"].text(TextRole.DESCRIPTION)
        self.assertEqual((description.size_px, description.weight), (14, 400))
        label = s.messages[1].label
        self.assertEqual((label.size_px, label.weight, label.font), (14, 400, "default"))
        self.assertEqual([r for r, _ in s.elements["compile"].texts],
                         [TextRole.TITLE, TextRole.DESCRIPTION, TextRole.TYPE])

    def test_deterministic_and_frozen(self):
        a, b = self.resolved("styled.diagram"), self.resolved("styled.diagram")
        self.assertEqual(a.styles, b.styles)
        with self.assertRaises(TypeError):
            a.styles.elements["x"] = a.styles.elements["compile"]
        self.assertEqual(hash(a.styles.elements["compile"]), hash(b.styles.elements["compile"]))


if __name__ == "__main__":
    unittest.main()
