"""Verified wrap_px advice on WIDTH failures, driven with the synthetic
reference metrics, plus the packaged starter through every Python and CLI
path with its own Lato faces. Reference fonts are checked in test_examples."""

from __future__ import annotations

import contextlib
import io
import re
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from test_layout import FONTS, OPENING, registry
from test_layout import config as base_config

from dsl_diagram import _advice, cli, language, layout, metrics, render, starter
from dsl_diagram.model import Code, Diagnostic, DiagramError, Related, Span, Stage

raw_layout = layout._layout_once
ADVICE = re.compile(r"wrap_px = (\d+) \(now (\d+)\)[^,]*, this diagram fits at (\d+) x (\d+) px")

TITLE_LIMITED = """a = component "Averyveryverylongunbreakabletitleforthisbox"
b = component "B"
a -> b "send the request to the next box now"
"""

UNBREAKABLE = """a = component "Averyveryverylongunbreakabletitleforthisbox"
b = component "B"
a -> b "go"
"""

BLOCKED = DiagramError(Diagnostic(Code.ROUTE, "blocked", Stage.LAYOUT, Span("t", 1, 1, 1, 2)))


def config(width: int = 693, numbered: bool = True, **extra):
    return replace(base_config(width), numbered=numbered, **extra)


class Recorder:
    """A try_layout that records each call."""

    def __init__(self, inner=raw_layout):
        self.inner, self.calls = inner, []

    def __call__(self, diagram, cfg, fonts, reg):
        self.calls.append((diagram, cfg, fonts, reg))
        return self.inner(diagram, cfg, fonts, reg)


def resolve(text: str, cfg):
    reg = registry()
    return language.resolve(language.parse(text, "t.diagram"), cfg, reg), reg


def width_diagnostic(error: DiagramError) -> Diagnostic:
    return next(d for d in error.diagnostics if d.code == Code.WIDTH)


class AdviceTests(unittest.TestCase):
    def failure(self, text: str, cfg):
        diagram, reg = resolve(text, cfg)
        with self.assertRaises(DiagramError) as caught:
            raw_layout(diagram, cfg, FONTS, reg)
        self.assertEqual(caught.exception.diagnostics[0].code, Code.WIDTH)
        return caught.exception, diagram, reg

    def breaks(self, diagram, cfg):
        return tuple(metrics.measure_label(m, cfg, FONTS).lines for m in diagram.messages)

    def test_other_codes_are_returned_unchanged(self):
        cfg = config()
        diagram, reg = resolve(OPENING, cfg)
        trial = Recorder()
        self.assertIs(_advice.advise(BLOCKED, diagram, cfg, FONTS, reg, trial), BLOCKED)
        self.assertEqual(trial.calls, [])

    def test_opening_691_suggestion_is_verified(self):
        cfg = config(691)
        error, diagram, reg = self.failure(OPENING, cfg)
        trial = Recorder()
        advised = _advice.advise(error, diagram, cfg, FONTS, reg, trial)
        before, after = width_diagnostic(error), width_diagnostic(advised)
        self.assertEqual((after.code, after.span, after.option, after.related),
                         (before.code, before.span, before.option, before.related))
        self.assertTrue(after.fix.startswith(before.fix))
        self.assertEqual(advised.exit_status, error.exit_status)
        found = ADVICE.search(after.fix)
        self.assertIsNotNone(found, after.fix)
        wrap_px, now, width, height = map(int, found.groups())
        self.assertIn("(now 112), this diagram", after.fix)
        self.assertTrue(after.fix.endswith(
            f"Use a wrap_px override of {wrap_px} to rewrap only this diagram."), after.fix)
        self.assertEqual(now, 112)
        self.assertLess(wrap_px, 112)
        self.assertLessEqual(width, 691)
        self.assertLessEqual(len(trial.calls), _advice.MAX_TRIALS)
        self.assertEqual(trial.calls[-1][1].wrap_px, wrap_px)
        scene = raw_layout(diagram, replace(cfg, wrap_px=wrap_px), FONTS, reg)
        self.assertEqual((scene.width, scene.height), (width, height))
        again = _advice.advise(error, diagram, cfg, FONTS, reg, raw_layout)
        self.assertEqual(str(again), str(advised))

    def test_trials_use_same_inputs_and_distinct_breaks(self):
        cfg = config(300)
        error, diagram, reg = self.failure(OPENING, cfg)
        trial = Recorder()
        self.assertIs(_advice.advise(error, diagram, cfg, FONTS, reg, trial), error)
        self.assertGreater(len(trial.calls), 0)
        self.assertLessEqual(len(trial.calls), _advice.MAX_TRIALS)
        seen = {self.breaks(diagram, cfg)}
        for got_diagram, got_cfg, got_fonts, got_reg in trial.calls:
            self.assertIs(got_diagram, diagram)
            self.assertIs(got_fonts, FONTS)
            self.assertIs(got_reg, reg)
            self.assertLess(got_cfg.wrap_px, cfg.wrap_px)
            self.assertEqual(replace(got_cfg, wrap_px=cfg.wrap_px), cfg)
            breaks = self.breaks(diagram, got_cfg)
            self.assertNotIn(breaks, seen)
            seen.add(breaks)

    def test_title_limited_trials_fail_and_keep_error(self):
        cfg = config(200, numbered=False)
        error, diagram, reg = self.failure(TITLE_LIMITED, cfg)
        trial = Recorder()
        self.assertIs(_advice.advise(error, diagram, cfg, FONTS, reg, trial), error)
        self.assertGreater(len(trial.calls), 0)
        self.assertLessEqual(len(trial.calls), _advice.MAX_TRIALS)

    def test_unbreakable_text_makes_no_trials(self):
        cfg = config(200, numbered=False)
        error, diagram, reg = self.failure(UNBREAKABLE, cfg)
        trial = Recorder()
        self.assertIs(_advice.advise(error, diagram, cfg, FONTS, reg, trial), error)
        self.assertEqual(trial.calls, [])

    def test_trial_errors_are_not_fits(self):
        cfg = config(691)
        error, diagram, reg = self.failure(OPENING, cfg)

        def blocked(*_args):
            raise BLOCKED

        trial = Recorder(blocked)
        self.assertIs(_advice.advise(error, diagram, cfg, FONTS, reg, trial), error)
        self.assertLessEqual(len(trial.calls), _advice.MAX_TRIALS)

    def test_oversized_trial_scene_is_not_a_fit(self):
        cfg = config(691)
        error, diagram, reg = self.failure(OPENING, cfg)
        wide = replace(raw_layout(diagram, config(), FONTS, reg), width=692)
        self.assertIs(_advice.advise(error, diagram, cfg, FONTS, reg, lambda *_: wide), error)

    def test_cited_labels_are_tried_first(self):
        cfg = config(691)
        diagram, _reg = resolve(OPENING, cfg)
        last = diagram.messages[-1]
        diagnostic = Diagnostic(Code.WIDTH, "too wide", Stage.LAYOUT, Span("t.diagram", 1, 1, 1, 2),
                                (Related(last.label.span, "label corridor"),))
        own = _advice.thresholds(last, cfg, FONTS)
        self.assertTrue(own)
        order = _advice.candidates(diagnostic, diagram, cfg, FONTS)
        self.assertEqual(order[:len(own)], own)
        self.assertEqual(len(order), len(set(order)))

    def test_thresholds_each_change_the_breaks(self):
        cfg = config()
        diagram, _reg = resolve(OPENING, cfg)
        for message in diagram.messages:
            with self.subTest(message=message.key):
                previous = metrics.measure_label(message, cfg, FONTS).lines
                found = _advice.thresholds(message, cfg, FONTS)
                self.assertEqual(found, sorted(found, reverse=True))
                for wrap_px in found:
                    lines = metrics.measure_label(message, replace(cfg, wrap_px=wrap_px), FONTS).lines
                    self.assertNotEqual(lines, previous)
                    self.assertGreaterEqual(len(lines), len(previous))
                    previous = lines

    def test_project_setting_is_cited_when_located(self):
        setting = Span("chess.toml", 8, 0, 8, 13)
        cfg = config(691, value_spans={"wrap_px": setting})
        error, diagram, reg = self.failure(OPENING, cfg)
        before = width_diagnostic(error).related
        after = width_diagnostic(_advice.advise(error, diagram, cfg, FONTS, reg, raw_layout)).related
        self.assertEqual(after, before + (Related(setting, "wrap_px 112 set here"),))
        fix = width_diagnostic(_advice.advise(error, diagram, cfg, FONTS, reg, raw_layout)).fix
        self.assertIn("(now 112) in chess.toml, this diagram", fix)
        self.assertIn("; chess.toml applies to every diagram in the project, "
                      "and only this one was checked.", fix)

    def test_known_host_names_only_its_own_spelling(self):
        setting = Span("chess.toml", 8, 0, 8, 13)
        for option, local in (("wrap_px", "wrap_px=105"), ("--wrap-px", "--wrap-px 105"),
                              (":wrap-px:", ":wrap-px: 105")):
            with self.subTest(option=option):
                cfg = config(691, value_spans={"wrap_px": setting},
                             host_options={"wrap_px": option})
                error, diagram, reg = self.failure(OPENING, cfg)
                fix = width_diagnostic(_advice.advise(error, diagram, cfg, FONTS, reg, raw_layout)).fix
                self.assertIn("wrap_px = 105 (now 112) in chess.toml, ", fix)
                self.assertIn(f"Use {local} to rewrap only this diagram; chess.toml applies", fix)
                for other in ("wrap_px=", "--wrap-px", ":wrap-px:"):
                    if not local.startswith(other):
                        self.assertNotIn(other, fix)

    def test_overridden_value_cites_its_option_not_the_project(self):
        setting = Span("chess.toml", 8, 0, 8, 13)
        for option in ("wrap_px", "--wrap-px", ":wrap-px:"):
            with self.subTest(option=option):
                cfg = config(691, wrap_px=110, value_spans={"wrap_px": setting},
                             overrides={"wrap_px": option}, host_options={"wrap_px": option})
                error, diagram, reg = self.failure(OPENING, cfg)
                before = width_diagnostic(error)
                after = width_diagnostic(_advice.advise(error, diagram, cfg, FONTS, reg, raw_layout))
                self.assertEqual(after.related, before.related)
                self.assertIn(f"(now 110) set by {option}, this diagram fits", after.fix)
                self.assertNotIn("chess.toml", after.fix)
                self.assertNotIn("every diagram", after.fix)
                self.assertNotIn("argument", after.fix)

    def test_local_override_spellings(self):
        self.assertEqual(
            [_advice.local_override(o, 98) for o in ("wrap_px", "--wrap-px", ":wrap-px:", None)],
            ["wrap_px=98", "--wrap-px 98", ":wrap-px: 98", "a wrap_px override of 98"])

    def test_cause_is_preserved(self):
        cfg = config(691)
        error, diagram, reg = self.failure(OPENING, cfg)
        cause = RuntimeError("provider")
        error.__cause__ = cause
        advised = _advice.advise(error, diagram, cfg, FONTS, reg, raw_layout)
        self.assertIsNot(advised, error)
        self.assertIs(advised.__cause__, cause)


class StarterAdviceTests(unittest.TestCase):
    """The bundled starter at a 360 px cap, with its packaged Lato faces."""

    def setUp(self):
        handle = tempfile.TemporaryDirectory(prefix="dsl advice ")
        self.addCleanup(handle.cleanup)
        self.project = Path(handle.name) / "starter"
        starter.create(self.project)
        self.source = self.project / starter.SOURCE
        self.text = self.source.read_text(encoding="utf-8")

    def draw(self, config=None, **options):
        return render(self.text, source=str(self.source), alt=starter.ALT,
                      config=config, **options)

    def width_error(self, **options):
        with self.assertRaises(DiagramError) as caught:
            self.draw(width=360, **options)
        return caught.exception, width_diagnostic(caught.exception)

    def test_advice_from_the_project_value(self):
        error, diagnostic = self.width_error()
        self.assertEqual(error.exit_status, 1)
        self.assertIn("wrap_px = 108 (now 120) in diagram.toml, this diagram fits at 340 x 256 px.",
                      diagnostic.fix)
        self.assertIn("Use wrap_px=108 to rewrap only this diagram; diagram.toml applies", diagnostic.fix)
        toml = self.project / "diagram.toml"
        self.assertIn(Related(Span(str(toml), 8, 11, 8, 14), "wrap_px 120 set here"),
                      diagnostic.related)

    def test_applying_the_advice_fits_and_matches_the_project_setting(self):
        sibling = self.draw()
        self.assertEqual((sibling.geometry.width, sibling.geometry.height), (382, 216))
        with mock.patch.object(_advice, "search", side_effect=AssertionError("advice on success")):
            local = self.draw(width=360, wrap_px=108)
        self.assertEqual((local.geometry.width, local.geometry.height), (340, 256))
        self.assertEqual(self.draw(), sibling)
        shared = self.project / "shared.toml"
        shared.write_text((self.project / "diagram.toml").read_text(encoding="utf-8")
                          .replace("wrap_px = 120", "wrap_px = 108"), encoding="utf-8")
        self.assertEqual(self.draw(shared, width=360).geometry, local.geometry)

    def test_advice_from_an_explicit_starting_override(self):
        _, diagnostic = self.width_error(wrap_px=118)
        self.assertIn("wrap_px = 108 (now 118) set by wrap_px, this diagram fits at 340 x 256 px.",
                      diagnostic.fix)
        self.assertTrue(diagnostic.fix.endswith("Use wrap_px=108 to rewrap only this diagram."))
        self.assertNotIn("diagram.toml", diagnostic.fix)
        self.assertNotIn(str(self.project / "diagram.toml"),
                         [r.span.source for r in diagnostic.related])

    def run_cli(self, *argv):
        out, err = io.TextIOWrapper(io.BytesIO(), encoding="utf-8"), io.StringIO()
        with mock.patch("sys.stdout", out), contextlib.redirect_stderr(err):
            status = cli.main([str(self.source), "--alt", starter.ALT, *argv])
        out.flush()
        return status, out.buffer.getvalue(), err.getvalue()

    def test_cli_names_its_flag_and_keeps_output_on_failure(self):
        target = self.project / "out.svg"
        target.write_text("old", encoding="utf-8")
        for argv, now in ((("--width", "360"), "(now 120) in diagram.toml,"),
                          (("--width", "360", "--wrap-px", "118"), "(now 118) set by --wrap-px,")):
            with self.subTest(argv=argv):
                status, out, err = self.run_cli(*argv, "-o", str(target))
                self.assertEqual((status, out), (1, b""))
                self.assertIn("wrap_px = 108 " + now, err)
                self.assertIn("Use --wrap-px 108 to rewrap only this diagram", err)
                self.assertNotIn("wrap_px=108", err)
                self.assertEqual(target.read_text(encoding="utf-8"), "old")
        status, out, err = self.run_cli("--width", "360", "--wrap-px", "108")
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(out.decode("utf-8"), self.draw(width=360, wrap_px=108).svg)


if __name__ == "__main__":
    unittest.main()
