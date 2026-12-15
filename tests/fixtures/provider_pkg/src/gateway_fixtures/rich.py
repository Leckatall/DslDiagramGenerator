"""Fixture ``rich_gateway``: the legacy gateway after its maintainer opts in
to C7. It declares ``content``, ``styles`` and ``passages``, puts the
subtitle under the title in its band and reads spacing and radius from the
request. This is the migration recipe G19 documents."""

from __future__ import annotations

from dataclasses import replace

from dsl_diagram.providers import (
    API_VERSION,
    CONTENT_GAP,
    Anchor,
    DrawLine,
    DrawRect,
    Paint,
    ProviderDescriptor,
    Side,
    TextBlock,
    TextRole,
    text_lines,
)

from . import legacy


def _band_text(request) -> TextBlock:
    """The title and subtitle as one block, for the legacy band arithmetic."""
    title, sub = request.title, request.content.get(TextRole.SUBTITLE)
    if sub is None:
        return title
    return replace(title, width=max(title.width, sub.width), height=title.height + CONTENT_GAP + sub.height)


class RichGateway(legacy.ElbowTransit):
    capabilities = frozenset({"content", "styles"})
    passages = frozenset({(Side.WEST, Side.SOUTH), (Side.SOUTH, Side.WEST)})

    def measure(self, request):
        return super().measure(replace(request, title=_band_text(request)))

    def paint(self, request):
        b, s, style = request.bounds, request.spacing, request.style
        band = legacy.band_height(_band_text(request), s)
        sub = request.content.get(TextRole.SUBTITLE)
        text = _band_text(request).height
        top = (band - text) // 2
        commands = [DrawRect(b, Paint.FILL, Paint.LINE, style.radius if style is not None else legacy.RADIUS),
                    *text_lines(request.title, b.width // 2, top, Anchor.MIDDLE)]
        if sub is not None:
            commands += text_lines(sub, b.width // 2, top + request.title.height + CONTENT_GAP, Anchor.MIDDLE)
        commands.append(DrawLine(((0, band), (b.width, band)), Paint.DIVIDER))
        return tuple(commands)


def register() -> ProviderDescriptor:
    return ProviderDescriptor(api=API_VERSION, providers={"transit": RichGateway()})
