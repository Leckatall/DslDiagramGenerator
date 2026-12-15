"""Tests for metrics, providers and the elbow transit against the reference
profiles in docs/examples. No reference font files are committed: profile
faces are built from metrics.json. Font loading runs on the packaged Lato
pair; reference-face checks run per family when reference_fonts finds them."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import reference_fonts

from dsl_diagram import elbow, metrics, providers
from dsl_diagram.model import (
    Code,
    DiagramError,
    DrawLine,
    DrawPolygon,
    DrawRect,
    DrawText,
    FontMetrics,
    Fonts,
    Glyph,
    Incident,
    Insets,
    Measure,
    MeasureRequest,
    Message,
    PaintRequest,
    Palette,
    Passage,
    PassageCandidate,
    ProjectConfig,
    ProviderDescriptor,
    Rect,
    Role,
    RouteConflict,
    RouteRequest,
    Side,
    SlotRequest,
    SlotUse,
    Spacing,
    Span,
    Text,
)

EXAMPLES = Path(__file__).resolve().parent.parent / "docs" / "examples"
FONT_DIR = EXAMPLES / "fonts"  # placeholder paths; real faces come from reference_fonts
LATO_REGULAR = reference_fonts.LATO / "Lato-Regular.ttf"
LATO_BOLD = reference_fonts.LATO / "Lato-Bold.ttf"
PROFILE = json.loads((EXAMPLES / "metrics.json").read_text(encoding="utf-8"))
CODES = [*range(0x20, 0x7F), 0x2192]
PALETTE = Palette("#ffffff", "#eeeeee", "#000000", "#333333")


def profile_face(name: str, family: str, bold: bool, drop: str = "", ink: dict | None = None) -> FontMetrics:
    entry = PROFILE[name]
    em = entry["em"]
    glyphs = {
        c: Glyph(a, 0, a)
        for c, a in zip(CODES, entry["advances"])
        if chr(c) not in drop
    }
    glyphs.update(ink or {})
    return FontMetrics(Path(f"{name}.ttf"), family, bold, entry["sha256"], em,
                       em * 4 // 5, em * 4 // 5 - em, em * 4 // 5, em * 4 // 5 - em, glyphs)


def span(line=1, column=1, end=None, source="test.diagram") -> Span:
    return Span(source, line, column, line, end or column + 1)


def config(**changes) -> ProjectConfig:
    values = {
        "path": EXAMPLES / "chess.toml", "width": 693, "numbered": True, "font": "Arial",
        "regular": FONT_DIR / "arial.ttf", "bold": FONT_DIR / "arialbd.ttf",
        "title_px": 16, "label_px": 15, "wrap_px": 112,
        "kinds": {"layer": "frame", "group": "frame", "component": "box",
               "port": "elbow.transit", "call": "solid", "notification": "dashed"},
        "light": PALETTE, "dark": PALETTE,
        "key_spans": {"regular": span(4, 1, 8, "chess.toml"), "bold": span(5, 1, 5, "chess.toml"),
                   "font": span(3, 1, 5, "chess.toml")},
        "value_spans": {"kinds.port": span(14, 8, 23, "chess.toml")},
    }
    values.update(changes)
    return ProjectConfig(**values)


ARIAL = Fonts(profile_face("arial", "Arial", False), profile_face("arialbd", "Arial", True))
CONSOLAS = Fonts(profile_face("consola", "Consolas", False), profile_face("consolab", "Consolas", True))
BUILD = config(font="Consolas", title_px=18, label_px=16, wrap_px=140, numbered=False)


def text(value: str, line=1, column=1) -> Text:
    raw = value
    source_len = len(value) + value.count('"') + value.count("\\") + 2
    return Text(raw, " ".join(raw.split(" ")).strip(), span(line, column, column + source_len))


def message(key: int, label: str, line=1, column=12) -> Message:
    s = span(line, 1, 40)
    return Message(key, "a", "b", text(label, line, column), "call", "solid", s, s, s)


class WrapTests(unittest.TestCase):
    """Reference label rectangles from docs/examples/README.md."""

    def label(self, key, value, cfg=None, fonts=ARIAL):
        return metrics.measure_label(message(key, value), cfg or config(), fonts)

    def test_opening_labels(self):
        cases = {
            1: ("Announces position change", ("1. Announces", "position change"), 106),
            2: ("explore(position)", ("2. explore", "(position)"), 66),
            3: ("explore(position)", ("3. explore", "(position)"), 66),
            4: ("explored(position)", ("4. explored", "(position)"), 75),
            5: ("resultReady(position)", ("5. resultReady", "(position)"), 97),
            6: ("Publishes current result", ("6. Publishes", "current result"), 88),
            7: ("Updates move table", ("7. Updates", "move table"), 74),
        }
        for key, (value, lines, width) in cases.items():
            with self.subTest(key=key):
                block = self.label(key, value)
                self.assertEqual(block.lines, lines)
                self.assertEqual(block.width, width)
                self.assertEqual((block.height, block.line_height), (40, 20))

    def test_longer_message_wraps_to_three_lines(self):
        block = self.label(1, "Announces a new position change")
        self.assertEqual(block.lines, ("1. Announces a", "new position", "change"))
        self.assertEqual((block.width, block.height), (105, 60))

    def test_indivisible_fragment_sets_its_own_minimum(self):
        block = self.label(4, "positionChanged")
        self.assertEqual(block.lines, ("4. positionChanged",))
        self.assertEqual(block.width, 130)

    def test_number_binds_to_first_fragment(self):
        block = self.label(9, "x(y)", config(wrap_px=1))
        self.assertEqual(block.lines, ("9. x", "(y)"))

    def test_paren_after_non_letter_is_not_a_break(self):
        self.assertEqual(metrics.wrap("", "a 1(b)", 1, len), ("a", "1(b)"))

    def test_wrap_streams_fragments(self):
        measured: list[str] = []

        def measure(s):
            measured.append(s)
            return len(s)

        lines = metrics.wrap("", " ".join(["word"] * 50), 9, measure)
        self.assertEqual(lines, ("word word",) * 25)
        self.assertEqual(len(measured), 49)  # one per fragment after the first
        self.assertTrue(all(len(s) <= 14 for s in measured))

    def test_unnumbered_build_label_is_literal(self):
        block = metrics.measure_label(message(1, 'emit "a<b"'), BUILD, CONSOLAS)
        self.assertEqual((block.lines, block.width, block.height), (('emit "a<b"',), 88, 20))

    def test_title_is_one_bold_line(self):
        block = metrics.measure_title(text("ExplorerSession"), config(), ARIAL)
        self.assertEqual(len(block.lines), 1)
        self.assertTrue(block.bold)
        self.assertEqual(block.height, 20)


class OverhangTests(unittest.TestCase):
    def test_overhang_rounds_once_with_the_line(self):
        # 129.796875 px of advances plus 26 units at 16/2048 = 130 exactly.
        em, size = 2048, 16
        face = FontMetrics(Path("f.ttf"), "F", True, "", em, 1638, -410, 1638, -410,
                           {ord("a"): Glyph(16614, 0, 16614 + 26)})
        self.assertEqual(face.width("a", size), 130)  # 129.796875 rounds up alone
        self.assertEqual(metrics.line_width(face, "a", size), 130)

    def test_left_and_right_overhang_are_reserved(self):
        face = FontMetrics(Path("f.ttf"), "F", False, "", 1000, 800, -200, 800, -200,
                           {ord("a"): Glyph(1000, -100, 1100)})
        self.assertEqual(metrics.line_width(face, "a", 10), 12)

    def test_tall_ink_enlarges_line_height(self):
        face = FontMetrics(Path("f.ttf"), "F", False, "", 1000, 800, -200, 1500, -500,
                           {ord("a"): Glyph(500, 0, 500)})
        self.assertEqual(metrics.line_height(face, 15), 30)


class GlyphTests(unittest.TestCase):
    def test_missing_arrow_reports_its_column(self):
        fonts = Fonts(profile_face("arial", "Arial", False, drop="→"), ARIAL.bold)
        msg = message(6, "changed → rebuild", line=11, column=12)
        with self.assertRaises(DiagramError) as caught:
            metrics.measure_label(msg, config(), fonts)
        diag = caught.exception.diagnostics[0]
        self.assertEqual(diag.code, Code.GLYPH)
        self.assertEqual((diag.span.line, diag.span.column), (11, 21))
        self.assertIn("U+2192", diag.message)
        self.assertIn("arial", diag.message)

    def test_escapes_shift_the_reported_column(self):
        fonts = Fonts(profile_face("arial", "Arial", False, drop="→"), ARIAL.bold)
        with self.assertRaises(DiagramError) as caught:
            metrics.measure_label(message(1, '"q"→', column=5), config(), fonts)
        # Source `"\"q\"→"`: opening quote at 5, then 2 + 1 + 2 columns.
        self.assertEqual(caught.exception.diagnostics[0].span.column, 5 + 1 + 5)

    def test_missing_prefix_digit_is_a_glyph_error(self):
        fonts = Fonts(profile_face("arial", "Arial", False, drop="7"), ARIAL.bold)
        with self.assertRaises(DiagramError) as caught:
            metrics.measure_label(message(7, "ok"), config(), fonts)
        self.assertEqual(caught.exception.diagnostics[0].code, Code.GLYPH)

    def test_combining_and_rtl_are_unsupported(self):
        for value in ("é", "א"):
            with self.subTest(value=value), self.assertRaises(DiagramError) as caught:
                metrics.measure_title(text(value), config(), ARIAL)
            self.assertEqual(caught.exception.diagnostics[0].code, Code.GLYPH)


class FontLoadingTests(unittest.TestCase):
    def test_missing_faces_report_font_at_config_keys(self):
        cfg = config(regular=Path("missing/regular.ttf"), bold=Path("missing/bold.ttf"))
        with self.assertRaises(DiagramError) as caught:
            metrics.load_fonts(cfg)
        diags = caught.exception.diagnostics
        self.assertEqual([d.code for d in diags], [Code.FONT, Code.FONT])
        self.assertEqual([(d.span.line, d.span.column) for d in diags], [(4, 1), (5, 1)])
        self.assertIn("regular.ttf", diags[0].message)
        self.assertEqual(caught.exception.exit_status, 2)

    def reference(self, family, regular, bold, cfg):
        directory = reference_fonts.locate(family)
        cfg = replace(cfg, regular=directory / f"{regular}.ttf", bold=directory / f"{bold}.ttf")
        fonts = metrics.load_fonts(cfg)
        for face, name in ((fonts.regular, regular), (fonts.bold, bold)):
            self.assertEqual(face.sha256, PROFILE[name]["sha256"])
            self.assertEqual(face.units_per_em, PROFILE[name]["em"])
            self.assertEqual([face.glyphs[c].advance for c in CODES], PROFILE[name]["advances"])
        return cfg, fonts

    def test_real_faces_match_recorded_profile(self):
        cfg, fonts = self.reference("Arial", "arial", "arialbd", config())
        self.assertEqual(metrics.measure_title(text("OpeningExplorer"), cfg, fonts).width, 130)
        block = metrics.measure_label(message(1, "Announces position change"), cfg, fonts)
        self.assertEqual((block.lines, block.width, block.height), (("1. Announces", "position change"), 106, 40))

    def test_real_consolas_faces_match_recorded_profile(self):
        cfg, fonts = self.reference("Consolas", "consola", "consolab", BUILD)
        block = metrics.measure_label(message(1, 'emit "a<b"'), cfg, fonts)
        self.assertEqual((block.lines, block.width), (('emit "a<b"',), 88))

    def test_packaged_lato_pair_loads(self):
        fonts = metrics.load_fonts(config(font="Lato", regular=LATO_REGULAR, bold=LATO_BOLD))
        self.assertEqual((fonts.regular.family, fonts.regular.bold, fonts.bold.bold), ("Lato", False, True))
        self.assertEqual(fonts.regular.sha256, hashlib.sha256(LATO_REGULAR.read_bytes()).hexdigest())

    def test_parse_is_cached_by_content_and_failures_are_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.ttf"
            bad.write_bytes(b"not a font")
            before = metrics._parse_face.cache_info().currsize
            for _ in range(2):
                with self.assertRaises(metrics._FaceError):
                    metrics.load_face(bad, family="Lato", bold=False)
            self.assertEqual(metrics._parse_face.cache_info().currsize, before)
            face = Path(tmp) / "face.ttf"
            face.write_bytes(LATO_REGULAR.read_bytes())
            first = metrics.load_face(face, family="Lato", bold=False)
            self.assertIs(metrics.load_face(face, family="Lato", bold=False), first)
            face.write_bytes(LATO_BOLD.read_bytes())  # replaced file is reparsed
            self.assertTrue(metrics.load_face(face, family="Lato", bold=True).bold)
            with self.assertRaises(metrics._FaceError):
                metrics.load_face(face, family="Lato", bold=False)

    def test_wrong_family_is_rejected(self):
        cfg = config(font="Helvetica", regular=LATO_REGULAR, bold=LATO_BOLD)
        with self.assertRaises(DiagramError) as caught:
            metrics.load_fonts(cfg)
        diags = caught.exception.diagnostics
        self.assertEqual([d.code for d in diags], [Code.FONT, Code.FONT])
        self.assertIn("family is 'Lato', expected 'Helvetica'", diags[0].message)
        self.assertEqual(caught.exception.exit_status, 2)


def write_faces(directory: Path, *names: str, content=None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for name in names:
        (directory / f"{name}.ttf").write_bytes(content or name.encode())
    return directory


FAKE_RECORDS = {name: hashlib.sha256(name.encode()).hexdigest() for name in reference_fonts.RECORDS}
ALL_FACES = ("arial", "arialbd", "consola", "consolab")


class FontDiscoveryTests(unittest.TestCase):
    """reference_fonts precedence and matching, with synthetic faces and records."""

    def setUp(self):
        handle = tempfile.TemporaryDirectory()
        self.addCleanup(handle.cleanup)
        self.root = Path(handle.name)
        self.default = self.root / "examples"
        self.windir = self.root / "windows"

    def locate(self, *families, **environ):
        return reference_fonts.locate(*families, environ=environ, records=FAKE_RECORDS, default=self.default)

    def unavailable(self, *families, **environ):
        with self.assertRaises(reference_fonts.Unavailable) as caught:
            self.locate(*families, **environ)
        self.assertIsInstance(caught.exception, unittest.SkipTest)
        return str(caught.exception)

    def test_recorded_faces_are_the_two_reference_families(self):
        self.assertEqual(set(reference_fonts.RECORDS), set(ALL_FACES))
        self.assertEqual(reference_fonts.FAMILIES, {"Arial": ALL_FACES[:2], "Consolas": ALL_FACES[2:]})

    def test_default_directory_before_windows_fonts(self):
        write_faces(self.default, *ALL_FACES)
        write_faces(self.windir / "Fonts", *ALL_FACES)
        self.assertEqual(self.locate("Arial", "Consolas", WINDIR=str(self.windir)), self.default.resolve())

    def test_windows_fonts_when_default_is_partial(self):
        write_faces(self.default, "arial", "consola", "consolab")
        write_faces(self.windir / "Fonts", "arial", "arialbd")
        self.assertEqual(self.locate("Arial", WINDIR=str(self.windir)), (self.windir / "Fonts").resolve())
        self.assertEqual(self.locate("Consolas", WINDIR=str(self.windir)), self.default.resolve())

    def test_faces_are_not_mixed_across_directories(self):
        write_faces(self.default, "arial")
        write_faces(self.windir / "Fonts", "arialbd")
        reason = self.unavailable("Arial", WINDIR=str(self.windir))
        self.assertIn(f"docs/examples/fonts ({self.default}): arialbd.ttf is missing", reason)
        self.assertIn(f"Windows Fonts ({self.windir / 'Fonts'}): arial.ttf is missing", reason)
        self.assertIn("Set DSL_DIAGRAM_FONTS", reason)

    def test_explicit_directory_is_authoritative(self):
        write_faces(self.default, *ALL_FACES)
        write_faces(self.windir / "Fonts", *ALL_FACES)
        empty = self.root / "empty"
        empty.mkdir()
        environ = {"WINDIR": str(self.windir), reference_fonts.ENV: str(empty)}
        for family in ("Arial", "Consolas"):
            with self.subTest(family=family):
                reason = self.unavailable(family, **environ)
                self.assertIn(f"DSL_DIAGRAM_FONTS ({empty}):", reason)
                self.assertNotIn("Windows Fonts", reason)
                self.assertNotIn("docs/examples/fonts", reason)
        chosen = write_faces(self.root / "chosen", *ALL_FACES)
        environ[reference_fonts.ENV] = str(chosen)
        self.assertEqual(self.locate("Arial", "Consolas", **environ), chosen.resolve())

    def test_empty_variable_means_unset(self):
        write_faces(self.default, "arial", "arialbd")
        self.assertEqual(self.locate("Arial", **{reference_fonts.ENV: ""}), self.default.resolve())

    def test_without_windir_only_the_default_is_tried(self):
        reason = self.unavailable("Consolas")
        self.assertNotIn("Windows Fonts", reason)
        self.assertIn("consola.ttf is missing, consolab.ttf is missing", reason)

    def test_mismatched_face_is_reported(self):
        write_faces(self.default, "arial", "arialbd")
        (self.default / "arialbd.ttf").write_bytes(b"other build")
        reason = self.unavailable("Arial")
        self.assertIn("arialbd.ttf differs from the recorded sha256", reason)
        self.assertNotIn("arial.ttf", reason.split(":", 1)[1].split(".", 1)[0])

    def test_missing_family_affects_only_its_cases(self):
        write_faces(self.default, "consola", "consolab")
        self.assertEqual(self.locate("Consolas"), self.default.resolve())
        self.assertIn("Arial reference faces not found", self.unavailable("Arial"))
        self.assertIn("Arial and Consolas", self.unavailable("Arial", "Consolas"))

    def test_replaced_face_is_rehashed(self):
        write_faces(self.default, "arial", "arialbd")
        self.assertEqual(self.locate("Arial"), self.default.resolve())
        face = self.default / "arial.ttf"
        stat = face.stat()
        face.write_bytes(b"ARIAL")  # same size, timestamp restored below
        os.utime(face, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertIn("arial.ttf differs", self.unavailable("Arial"))


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


class FakeEntryPoint:
    def __init__(self, name, target, value=None, group=providers.GROUP, dist=None):
        self.name, self.group = name, group
        self.value = value or f"fake:{name}"
        self._target = target
        self.dist = None if dist is None else type("Dist", (), {"name": dist})()

    def load(self):
        if isinstance(self._target, BaseException):
            raise self._target
        return self._target


def eps(*items):
    return lambda: list(items)


class RegistryTests(unittest.TestCase):
    def test_builtins_and_elbow(self):
        reg = providers.load_registry(["elbow"], config(), entry_points=eps(FakeEntryPoint("elbow", elbow.register)))
        self.assertEqual(set(reg), {"box", "frame", "solid", "dashed", "elbow.transit"})
        self.assertIs(reg["elbow.transit"].role, Role.TRANSIT)
        self.assertEqual(reg["dashed"].dash, providers.NOTICE_DASH)
        self.assertEqual(reg["solid"].dash, ())

    def test_second_name_for_same_provider(self):
        reg = providers.load_registry(
            ["elbow", "turn"], config(),
            entry_points=eps(FakeEntryPoint("elbow", elbow.register), FakeEntryPoint("turn", elbow.register)),
        )
        self.assertIn("turn.transit", reg)

    def test_unenabled_alias_points_at_toml_value(self):
        with self.assertRaises(DiagramError) as caught:
            providers.load_registry([], config(), entry_points=eps())
        diag = caught.exception.diagnostics[0]
        self.assertEqual((diag.code, diag.span.line, diag.span.column), (Code.PROVIDER, 14, 8))
        self.assertIn("elbow", diag.fix)

    def assert_provider_failure(self, names, *entries, contains=""):
        with self.assertRaises(DiagramError) as caught:
            providers.load_registry(names, config(), option="--provider", entry_points=eps(*entries))
        diag = caught.exception.diagnostics[0]
        self.assertEqual(diag.code, Code.PROVIDER)
        self.assertEqual(diag.option, "--provider")
        self.assertIsNone(diag.span)
        self.assertIn(contains, diag.message)
        self.assertEqual(caught.exception.exit_status, 2)
        return caught.exception

    def test_missing_entry(self):
        self.assert_provider_failure(["elbow"], contains="no installed entry point")

    def test_ambiguous_entry(self):
        self.assert_provider_failure(
            ["elbow"],
            FakeEntryPoint("elbow", elbow.register, "pkg_a:register"),
            FakeEntryPoint("elbow", elbow.register, "pkg_b:register"),
            contains="ambiguous",
        )

    def test_incompatible_api(self):
        descriptor = ProviderDescriptor(api=2, providers={"transit": elbow.ElbowTransit()})
        self.assert_provider_failure(["elbow"], FakeEntryPoint("elbow", descriptor), contains="API 2")

    def test_load_failure_preserves_cause(self):
        boom = ImportError("no module")
        error = self.assert_provider_failure(["elbow"], FakeEntryPoint("elbow", boom), contains="failed to load")
        self.assertIs(error.__cause__, boom)

    def test_two_distributions_with_identical_value_are_ambiguous(self):
        error = self.assert_provider_failure(
            ["elbow"],
            FakeEntryPoint("elbow", elbow.register, "dsl_diagram.elbow:register", dist="diagram-elbow"),
            FakeEntryPoint("elbow", elbow.register, "dsl_diagram.elbow:register", dist="elbow-fork"),
            contains="ambiguous",
        )
        self.assertIn("elbow-fork", error.diagnostics[0].message)

    def test_same_distribution_discovered_twice_is_one_entry(self):
        reg = providers.load_registry(["elbow"], config(), entry_points=eps(
            FakeEntryPoint("elbow", elbow.register, "dsl_diagram.elbow:register", dist="diagram-elbow"),
            FakeEntryPoint("elbow", elbow.register, "dsl_diagram.elbow:register", dist="diagram-elbow"),
        ))
        self.assertIn("elbow.transit", reg)

    def test_duplicate_allowlist_entry(self):
        self.assert_provider_failure(["elbow", "elbow"], FakeEntryPoint("elbow", elbow.register), contains="more than once")

    def test_invalid_provider_object(self):
        descriptor = ProviderDescriptor(api=1, providers={"transit": object()})
        self.assert_provider_failure(["elbow"], FakeEntryPoint("elbow", descriptor), contains="role")

    def test_other_group_is_ignored(self):
        self.assert_provider_failure(["elbow"], FakeEntryPoint("elbow", elbow.register, group="other"),
                                     contains="no installed")


# ---------------------------------------------------------------------------
# Built-in providers and validation helpers
# ---------------------------------------------------------------------------


def title(width=130, height=20):
    from dsl_diagram.model import TextBlock
    return TextBlock(("T",), (width,), width, height, height, 16, True)


def label(width, lines=2):
    from dsl_diagram.model import TextBlock
    return TextBlock(("x",) * lines, (width,) * lines, width, 20 * lines, 20, 15, False)


class BuiltinTests(unittest.TestCase):
    def measure(self, provider, t):
        return provider.measure(MeasureRequest("x", span(), t, Spacing(), ()))

    def test_box_minimum_is_even(self):
        m = self.measure(providers.BoxProvider(), title(121))
        self.assertEqual((m.min_width, m.min_height), (146, 60))
        self.assertEqual(self.measure(providers.BoxProvider(), title(10)).min_width, 96)

    def test_frame_padding_and_header(self):
        m = self.measure(providers.FrameProvider(), title(40))
        self.assertEqual(m.padding, Insets(40, 16, 16, 16))
        self.assertEqual(m.min_width, 72)

    def test_box_paint_matches_reference_baseline(self):
        cmds = providers.BoxProvider().paint(PaintRequest("results", span(), Rect(0, 0, 152, 232), title()))
        rect, label_ = cmds
        self.assertEqual(rect.rect, Rect(0, 0, 152, 232))
        self.assertEqual((label_.x, label_.y), (76, 122))  # 298 - 176 in opening.svg
        providers.check_commands("box", cmds, Rect(0, 0, 152, 232), span())

    def test_frame_title_baseline(self):
        cmds = providers.FrameProvider().paint(PaintRequest("", span(), Rect(0, 0, 648, 440), title(30)))
        self.assertEqual((cmds[1].x, cmds[1].y), (16, 26))
        self.assertEqual(cmds[0].dash, providers.FRAME_DASH)

    def test_call_wraps_exception_with_cause(self):
        class Broken:
            role = Role.TRANSIT

            def route(self, request):
                raise RuntimeError("boom")

        where = span(21, 1, 40, "opening.diagram")
        with self.assertRaises(DiagramError) as caught:
            providers.call("elbow.transit", Broken(), "route", None, where, element="port")
        diag = caught.exception.diagnostics[0]
        self.assertEqual((diag.code, diag.span), (Code.PLUGIN, where))
        self.assertIn("elbow.transit", diag.message)
        self.assertIn("route", diag.message)
        self.assertIsInstance(caught.exception.__cause__, RuntimeError)
        self.assertEqual(caught.exception.exit_status, 1)

    def test_out_of_bounds_route_is_plugin(self):
        bad = (Passage(3, (PassageCandidate(((0, 128), (138, 128), (138, 300))),)),)
        with self.assertRaises(DiagramError) as caught:
            providers.check_route("elbow.transit", bad, Rect(0, 0, 154, 232), span(21))
        self.assertEqual(caught.exception.diagnostics[0].code, Code.PLUGIN)

    def test_diagonal_route_is_plugin(self):
        bad = (Passage(3, (PassageCandidate(((0, 0), (10, 10))),)),)
        with self.assertRaises(DiagramError):
            providers.check_route("p", bad, Rect(0, 0, 154, 232), span())

    def test_conflict_passes_validation(self):
        conflict = RouteConflict((3,), "blocked", Side.WEST)
        self.assertIs(providers.check_route("p", conflict, Rect(0, 0, 10, 10), span()), conflict)

    def test_paint_rejects_heads_and_overflow(self):
        bounds = Rect(0, 0, 100, 60)
        for cmd in (DrawPolygon(((0, 0), (5, 5), (0, 10))), DrawRect(Rect(0, 0, 101, 60)),
                    DrawLine(((0, 0), (0, 61))), DrawText(95, 30, "wide", 20, 16)):
            with self.subTest(cmd=cmd), self.assertRaises(DiagramError):
                providers.check_commands("p", (cmd,), bounds, span())

    def test_measure_check_rejects_region_outside(self):
        with self.assertRaises(DiagramError):
            providers.check_measure("p", Measure(10, 10, protected=(Rect(0, 0, 11, 10),)), span())


# ---------------------------------------------------------------------------
# Elbow (spec I, J) — reference: port at (496,176)-(650,408)
# ---------------------------------------------------------------------------

E3 = Incident(3, Side.WEST, Side.SOUTH, label(66))
E4 = Incident(4, Side.SOUTH, Side.WEST, label(75))
PORT = elbow.ElbowTransit()


def port_measure(*incidents):
    return PORT.measure(MeasureRequest("port", span(7), title(130), Spacing(), incidents))


class ElbowTests(unittest.TestCase):
    def test_measure(self):
        m = port_measure(E3, E4)
        self.assertEqual((m.min_width, m.min_height), (154, 128))
        self.assertEqual(m.protected, (Rect(0, 0, 154, 40),))
        self.assertEqual(m.corridors[0].pocket, Rect(8, 48, 66, 40))
        self.assertIsNone(m.corridors[1].pocket)
        self.assertEqual([(x.edge, x.side) for x in m.external_labels], [(4, Side.WEST)])
        providers.check_measure("elbow.transit", m, span())

    def test_longer_outbound_label_grows_pocket_width(self):
        long = Incident(3, Side.WEST, Side.SOUTH, label(200))
        self.assertEqual(port_measure(long, E4).min_width, 8 + 200 + 8 + 16)

    def test_slots_pair_west_top_down_with_south_right_to_left(self):
        m = port_measure(E3, E4)
        plan = PORT.slots(SlotRequest("port", span(7), m, (E3, E4)))
        by = {s.name: s for s in plan.slots}
        # G10/D21: outer turns stay the preferred (high) ends; ranges reach inward
        self.assertEqual((by["e3.south.exit"].low, by["e3.south.exit"].high), (82, 138))  # pocket right + 8
        self.assertEqual((by["e4.south.entry"].low, by["e4.south.entry"].high), (16, 114))
        self.assertEqual(by["e3.west.entry"].use, SlotUse.ENTRY)
        self.assertEqual(by["e4.west.exit"].low, 112)

    def route(self, labels=None, forbidden=None, slots=None):
        if forbidden is None:
            forbidden = (Rect(0, 0, 154, 40),)
        slots = slots or {"e3.west.entry": 128, "e3.south.exit": 138, "e4.west.exit": 144, "e4.south.entry": 114}
        labels = {3: Rect(8, 80, 66, 40)} if labels is None else labels
        return PORT.route(RouteRequest("port", span(7), Rect(0, 0, 154, 232), slots, labels, forbidden))

    def test_route_matches_reference_trace(self):
        result = self.route()
        providers.check_route("elbow.transit", result, Rect(0, 0, 154, 232), span())
        e3, e4 = result
        # Absolute (496,304)->(634,304)->(634,408) and (610,408)->(610,320)->(496,320).
        self.assertEqual(e3.candidates[0].points, ((0, 128), (138, 128), (138, 232)))
        self.assertEqual(e3.candidates[0].label, Rect(8, 80, 66, 40))
        self.assertEqual(e4.candidates[0].points, ((114, 232), (114, 144), (0, 144)))
        self.assertIsNone(e4.candidates[0].label)

    def test_crossing_order_is_a_conflict(self):
        result = self.route(slots={"e3.west.entry": 144, "e3.south.exit": 138,
                                   "e4.west.exit": 128, "e4.south.entry": 114})
        self.assertIsInstance(result, RouteConflict)
        self.assertEqual(result.edges, (3, 4))

    def test_pocket_past_turn_reports_needed_width(self):
        result = self.route(labels={3: Rect(8, 80, 130, 40)})
        self.assertIsInstance(result, RouteConflict)
        self.assertEqual((result.side, result.needed_width), (Side.WEST, 8))

    def test_divider_collision(self):
        result = self.route(labels={3: Rect(8, 30, 66, 40)}, slots={"e3.west.entry": 78, "e3.south.exit": 138})
        self.assertIsInstance(result, RouteConflict)

    def test_unsupported_sides_raise_for_plugin_wrapping(self):
        bad = Incident(5, Side.NORTH, Side.SOUTH, label(10))
        with self.assertRaises(DiagramError) as caught:
            providers.call("elbow.transit", PORT, "measure",
                           MeasureRequest("port", span(7), title(), Spacing(), (bad,)), span(7))
        self.assertEqual(caught.exception.diagnostics[0].code, Code.PLUGIN)

    def test_paint_divider_and_title(self):
        bounds = Rect(0, 0, 154, 232)
        cmds = PORT.paint(PaintRequest("port", span(7), bounds, title()))
        providers.check_commands("elbow.transit", cmds, bounds, span())
        self.assertEqual(cmds[1].y, 26)  # 202 - 176
        self.assertEqual(cmds[2].points, ((0, 40), (154, 40)))  # divider y 216

    def test_register_descriptor(self):
        d = elbow.register()
        self.assertEqual(d.api, 1)
        self.assertEqual(set(d.providers), {"transit"})


if __name__ == "__main__":
    unittest.main()
