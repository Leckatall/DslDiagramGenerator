"""G06 · C4 scene identity: defaulted fields keep old constructors and
geometry, ``move`` keeps them, and ``geometry_key`` ignores paint."""

from __future__ import annotations

import dataclasses
import unittest
from pathlib import Path

from dsl_diagram._geometry import move
from dsl_diagram._scene import (
    Anchor,
    DrawLine,
    DrawPolygon,
    DrawRect,
    DrawText,
    Paint,
    Rect,
    RenderResult,
    Scene,
    SceneEdge,
    SceneFrame,
    SceneNode,
)
from dsl_diagram._strokes import Line
from test_layout import FLAT, OPENING, config, render


def repaint(scene: Scene) -> Scene:
    """Change every paint-only field and keep geometry."""

    def command(c):
        if isinstance(c, DrawRect):
            return dataclasses.replace(c, fill=Paint.HEADER, stroke=Paint.DIVIDER, dash=(3, 1))
        if isinstance(c, DrawLine):
            return dataclasses.replace(c, stroke=Paint.DIVIDER, dash=(5, 5))
        if isinstance(c, DrawPolygon):
            return dataclasses.replace(c, fill=Paint.INK)
        return dataclasses.replace(c, fill=Paint.LINE, role="label")

    return dataclasses.replace(
        scene,
        frames=tuple(dataclasses.replace(f, commands=tuple(map(command, f.commands)), style="x", look=1)
                     for f in scene.frames),
        nodes=tuple(dataclasses.replace(n, commands=tuple(map(command, n.commands)), kind="k", look=2)
                    for n in scene.nodes),
        edges=tuple(dataclasses.replace(e, label=tuple(map(command, e.label)), dash=(7, 4), backing=True,
                                        head_inner=((1.5, 2.25), (3.0, 4.0), (5.0, 6.0)), look=3)
                    for e in scene.edges),
        looks=("a look",),
        canvas="a canvas",
    )


class DefaultsTest(unittest.TestCase):
    """G06 · C4 defaults keep existing constructors and values."""

    def test_command_defaults(self):
        self.assertIsNone(DrawRect(Rect(0, 0, 10, 10)).width)
        self.assertIsNone(DrawLine(((0, 0), (5, 0))).width)
        text = DrawText(1, 2, "t", 3, 15, False, Anchor.START, Paint.INK)
        self.assertIsNone(text.role)
        self.assertEqual(
            [p.value for p in Paint],
            ["paper", "fill", "ink", "line", "none", "header", "divider"])

    def test_scene_record_defaults(self):
        frame = SceneFrame((), Rect(0, 0, 9, 9), ())
        node = SceneNode("a", None, "box", Rect(0, 0, 9, 9), ())
        edge = SceneEdge(1, "a", "b", ((0, 0), (0, 20)), ((0, 0), (0, 10)),
                         ((0, 20), (-5, 10), (5, 10)), (), Rect(0, 0, 0, 0))
        for item in (frame, node, edge):
            self.assertEqual((item.kind, item.style, item.look), ("", None, 0))
        self.assertEqual((edge.width, edge.head_inner, edge.backing, edge.radii),
                         (Line().width, None, False, ()))
        scene = Scene(10, 10, (frame,), (node,), (edge,))
        self.assertEqual((scene.looks, scene.canvas, scene.title, scene.key), ((), None, None, None))
        hash(scene)

    def test_render_result_defaults(self):
        scene = Scene(1, 1, (), (), ())
        result = RenderResult("<svg/>", scene)
        self.assertEqual((result.diagnostics, result.dependencies), ((), ()))
        result = RenderResult("<svg/>", scene, (), (Path("diagram.toml"),))
        self.assertEqual(result.dependencies, (Path("diagram.toml"),))
        hash(result)

    def test_pipeline_scene_fills_identity(self):
        scene = render(OPENING, config(693, True))
        self.assertEqual({(e.width, e.head_inner, e.backing) for e in scene.edges}, {(2, None, False)})
        self.assertEqual({n.style for n in scene.nodes}, {None})
        for item in (*scene.frames, *scene.nodes, *scene.edges):
            self.assertTrue(item.kind)
            self.assertLess(item.look, len(scene.looks))
        self.assertEqual(len(set(scene.looks)), len(scene.looks))
        self.assertIsNotNone(scene.canvas)
        roles = {c.role for n in scene.nodes for c in n.commands if isinstance(c, DrawText)}
        self.assertEqual(roles, {"title"})
        self.assertEqual({t.role for e in scene.edges for t in e.label}, {"label"})


class MoveTest(unittest.TestCase):
    """G06 · C4 ``move`` keeps every new field."""

    def test_move_keeps_fields(self):
        rect = DrawRect(Rect(1, 2, 30, 40), Paint.FILL, Paint.LINE, 4, (2, 2), width=3)
        self.assertEqual(move(rect, 10, 20), dataclasses.replace(rect, rect=Rect(11, 22, 30, 40)))
        line = DrawLine(((0, 0), (5, 0)), Paint.DIVIDER, width=0)
        self.assertEqual(move(line, 1, 1), dataclasses.replace(line, points=((1, 1), (6, 1))))
        text = DrawText(1, 2, "t", 3, 15, True, Anchor.END, Paint.INK, role="description")
        self.assertEqual(move(text, 5, 5), dataclasses.replace(text, x=6, y=7))


class GeometryKeyTest(unittest.TestCase):
    """G06 · C4 ``geometry_key`` compares geometry and ignores paint."""

    def test_paint_only_changes_keep_key(self):
        for text in (FLAT, OPENING):
            scene = render(text, config(693, True))
            painted = repaint(scene)
            self.assertNotEqual(painted, scene)
            self.assertEqual(painted.geometry_key(), scene.geometry_key())

    def test_geometric_changes_change_key(self):
        scene = render(FLAT, config(693, True))
        node = scene.nodes[0]
        edge = scene.edges[0]
        cases = (
            dataclasses.replace(scene, width=scene.width + 1),
            dataclasses.replace(scene, nodes=(dataclasses.replace(node, rect=node.rect.translate(1, 0)),
                                              *scene.nodes[1:])),
            dataclasses.replace(scene, edges=(dataclasses.replace(edge, width=3), *scene.edges[1:])),
            dataclasses.replace(scene, edges=(dataclasses.replace(edge, label_rect=edge.label_rect.translate(0, 1)),
                                              *scene.edges[1:])),
        )
        for changed in cases:
            self.assertNotEqual(changed.geometry_key(), scene.geometry_key())

    def test_repeat_renders_have_equal_keys(self):
        a, b = render(OPENING, config(693, True)), render(OPENING, config(693, True))
        self.assertEqual(a.geometry_key(), b.geometry_key())
        hash(a.geometry_key())


if __name__ == "__main__":
    unittest.main()
