"""Verified wrap_px advice on WIDTH failures, driven with the synthetic
reference metrics. Real fonts and the CLI are checked in test_examples."""

from __future__ import annotations

import re
import unittest
from dataclasses import replace

from test_layout import FONTS, OPENING, registry
from test_layout import config as base_config

from dsl_diagram import _advice, language, layout, metrics
from dsl_diagram.model import Code, Diagnostic, DiagramError, Related, Span, Stage

raw_layout = layout._layout_once
ADVICE = re.compile(r"wrap_px = (\d+) \(now (\d+)\).* at (\d+) x (\d+) px")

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
        self.assertIn("every diagram in the project", after.fix)
        self.assertEqual(advised.exit_status, error.exit_status)
        found = ADVICE.search(after.fix)
        self.assertIsNotNone(found, after.fix)
        wrap_px, now, width, height = map(int, found.groups())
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

    def test_cause_is_preserved(self):
        cfg = config(691)
        error, diagram, reg = self.failure(OPENING, cfg)
        cause = RuntimeError("provider")
        error.__cause__ = cause
        advised = _advice.advise(error, diagram, cfg, FONTS, reg, raw_layout)
        self.assertIsNot(advised, error)
        self.assertIs(advised.__cause__, cause)


if __name__ == "__main__":
    unittest.main()
