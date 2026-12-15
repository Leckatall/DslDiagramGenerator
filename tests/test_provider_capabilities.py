"""C7 provider capability records stay API 1 compatible (G12)."""

from __future__ import annotations

import unittest

from dsl_diagram import model, providers
from dsl_diagram.providers import (
    CAPABILITIES,
    NO_CONTENT,
    Content,
    Measure,
    MeasureRequest,
    PaintRequest,
    Provider,
    Rect,
    RouteRequest,
    Side,
    SlotRequest,
    Spacing,
    Span,
    TextBlock,
    provider_capabilities,
    supported_passage,
)

SPAN = Span("t.diagram", 1, 1, 1, 2)
TITLE = TextBlock(("Edge",), (40,), 40, 20, 20, 16, True)
NOTE = TextBlock(("public",), (44,), 44, 20, 20, 15, False)


class Legacy:
    """An API 1 provider that declares nothing."""

    role = "node"

    def measure(self, request): ...
    def slots(self, request): ...
    def route(self, request): ...
    def paint(self, request): ...


class Rich(Legacy):
    capabilities = frozenset({"content", "styles", "from-a-newer-host"})
    passages = frozenset({(Side.WEST, Side.SOUTH)})


class PositionalRequests(unittest.TestCase):
    """Requests built the API 1 way get today's values for new fields."""

    def test_measure(self):
        request = MeasureRequest("gw", SPAN, TITLE, Spacing(), ())
        self.assertIs(request.content, NO_CONTENT)
        self.assertIsNone(request.style)

    def test_slots(self):
        request = SlotRequest("gw", SPAN, Measure(96, 60), ())
        self.assertIsNone(request.style)

    def test_route(self):
        request = RouteRequest("gw", SPAN, Rect(0, 0, 96, 60), {}, {})
        self.assertEqual(request.spacing, Spacing())
        self.assertEqual(request.forbidden, ())
        self.assertIsNone(request.style)

    def test_paint(self):
        request = PaintRequest("gw", SPAN, Rect(0, 0, 96, 60), TITLE)
        self.assertEqual(request.spacing, Spacing())
        self.assertIs(request.content, NO_CONTENT)
        self.assertIsNone(request.style)

    def test_new_fields_by_keyword(self):
        wide = Spacing(stroke=4)
        content = Content((("description", NOTE),))
        request = PaintRequest("gw", SPAN, Rect(0, 0, 96, 60), TITLE, spacing=wide, content=content)
        self.assertEqual(request.spacing.stroke, 4)
        self.assertEqual(request.content.get("description"), NOTE)


class ContentRecord(unittest.TestCase):
    def test_get_by_role_in_display_order(self):
        content = Content((("description", NOTE), ("type", TITLE)))
        self.assertEqual(content.get("description"), NOTE)
        self.assertEqual(content.get("type"), TITLE)
        self.assertIsNone(content.get("subtitle"))
        self.assertIsNone(NO_CONTENT.get("description"))

    def test_frozen_and_comparable(self):
        self.assertEqual(Content(), NO_CONTENT)
        self.assertEqual(hash(Content((("type", NOTE),))), hash(Content((("type", NOTE),))))
        with self.assertRaises(AttributeError):
            NO_CONTENT.blocks = ()  # type: ignore[misc]


class Capabilities(unittest.TestCase):
    def test_known_names(self):
        self.assertEqual(CAPABILITIES, frozenset({"content", "styles"}))

    def test_undeclared_is_empty(self):
        self.assertEqual(provider_capabilities(Legacy()), frozenset())

    def test_unknown_names_ignored(self):
        self.assertEqual(provider_capabilities(Rich()), frozenset({"content", "styles"}))

    def test_tuple_declaration(self):
        provider = Legacy()
        provider.capabilities = ("styles",)
        self.assertEqual(provider_capabilities(provider), frozenset({"styles"}))

    def test_malformed_counts_as_none(self):
        for value in ("content", 3, None, {"content": True}):
            with self.subTest(value=value):
                provider = Legacy()
                provider.capabilities = value
                self.assertEqual(provider_capabilities(provider), frozenset())

    def test_passages(self):
        self.assertIsNone(supported_passage(Legacy(), Side.WEST, Side.SOUTH))
        self.assertTrue(supported_passage(Rich(), Side.WEST, Side.SOUTH))
        self.assertFalse(supported_passage(Rich(), Side.SOUTH, Side.WEST))

    def test_attributes_are_not_protocol_members(self):
        self.assertIsInstance(Legacy(), Provider)
        self.assertIsInstance(Rich(), Provider)


class Exports(unittest.TestCase):
    def test_records_exported(self):
        for name in ("CAPABILITIES", "NO_CONTENT", "Content"):
            with self.subTest(name):
                self.assertIn(name, model.__all__)
                self.assertIn(name, providers.__all__)
                self.assertIs(getattr(model, name), getattr(providers, name))

    def test_helpers_exported_from_providers(self):
        for name in ("provider_capabilities", "supported_passage"):
            self.assertIn(name, providers.__all__)



class Discovery(unittest.TestCase):
    """Malformed C7 declarations fail at load; unknown names do not (G12)."""

    def problem(self, role="node", **attributes):
        from dsl_diagram._provider_discovery import descriptor_problem
        from dsl_diagram.model import ProviderDescriptor, Role

        provider = Legacy()
        provider.role = Role(role)
        for name, value in attributes.items():
            setattr(provider, name, value)
        return descriptor_problem(ProviderDescriptor(1, {"gateway": provider}))

    def test_valid_declarations(self):
        self.assertIsNone(self.problem())
        self.assertIsNone(self.problem(capabilities=frozenset({"content", "from-a-newer-host"})))
        self.assertIsNone(self.problem("transit", capabilities=("styles",),
                                       passages=frozenset({(Side.WEST, Side.SOUTH)})))

    def test_malformed_capabilities(self):
        for value in ("content", 3, {"content": True}, frozenset({1})):
            with self.subTest(value=value):
                self.assertIn("capabilities", self.problem(capabilities=value))

    def test_malformed_passages(self):
        self.assertIn("not a transit", self.problem(passages=frozenset({(Side.WEST, Side.SOUTH)})))
        for value in ("ws", frozenset({(Side.WEST, Side.WEST)}), frozenset({("west", "south")}),
                      frozenset({(Side.WEST,)})):
            with self.subTest(value=value):
                self.assertIn("passages", self.problem("transit", passages=value))


if __name__ == "__main__":
    unittest.main()
