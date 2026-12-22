"""Name resolution: kinds, references, ordinals and static placement checks
(spec B, K).

``resolve`` checks a parsed ``Document`` against a project and registry and
returns a ``ResolvedDiagram``.
"""

from __future__ import annotations

import difflib
from typing import assert_never

from ._diagram import DiagramKey, KeyEntry, StyleRef
from ._key import entry_form, matches
from ._parser import Document, _Block, _Decl, _KeyEntry, _PlacementStmt, _Token
from ._placement import placement_issue
from ._provider_api import provider_capabilities
from ._style_resolution import (
    check_styles,
    check_theme,
    contributes,
    resolve_styles,
    setting_span,
)
from .model import (
    Code,
    Diagnostic,
    DiagramError,
    Direction,
    Element,
    Frame,
    FrameKey,
    Message,
    Placement,
    ProjectConfig,
    Registry,
    Related,
    ResolvedDiagram,
    Role,
    Span,
    Stage,
    Text,
)

DEFAULT_MESSAGE_KIND = "call"


def _resolve_error(code: Code, span: Span | None, message: str, fix: str,
                   related: tuple[Related, ...] = ()) -> Diagnostic:
    return Diagnostic(code=code, message=message, stage=Stage.RESOLVE, span=span,
                      related=related, fix=fix)


def resolve(document: Document, config: ProjectConfig,
            providers: Registry) -> ResolvedDiagram:
    """Resolve kinds, references, ordinals, content fields and styles.
    Raises DiagramError. Registry-dependent theme errors (CONFIG) are
    reported alone, before name resolution."""
    errors: list[Diagnostic] = check_theme(config, providers)
    if errors:
        raise DiagramError(errors)
    source = document.source
    styles = config.theme.styles

    def style_ref(token: _Token | None, role: Role | None) -> StyleRef | None:
        if token is None:
            return None
        name = token.value
        rule = styles.get(name)
        if rule is None:
            close = difflib.get_close_matches(name, list(styles), n=1)
            hint = f" Did you mean '{close[0]}'?" if close else ""
            errors.append(_resolve_error(
                Code.UNKNOWN, token.span, f"No style '{name}'.{hint}",
                f"Define it under [styles.{name}] in {config.path.name} or correct "
                "the name."))
        elif role is not None and not contributes(rule, role):
            errors.append(_resolve_error(
                Code.KIND, token.span,
                f"Style '{name}' sets no property that applies to a {role.value}.",
                f"Add {role.value} keys to [styles.{name}] or remove @{name}.",
                (Related(setting_span(config, f"styles.{name}"), "style defined here"),)))
        return StyleRef(name, token.span)

    def content(decl: _Decl, alias: str, name: str, role: Role
                ) -> tuple[Text | None, Text | None, Text | None]:
        """Assign the extra strings by role: (description, type, subtitle)."""
        extra = decl.extra
        if role is Role.NODE:
            fields = (extra[0] if extra else None,
                      extra[1] if len(extra) > 1 else decl.type, None)
        else:
            stray = (extra[1].span if len(extra) > 1 else decl.type_span)
            if stray is not None:
                errors.append(_resolve_error(
                    Code.ROLE, stray,
                    f"Kind '{alias}' is a transit: write a title and an optional "
                    "subtitle.",
                    "Remove the type, or map the kind to a node provider.",
                    (Related(decl.kind.span, f"{alias} used here"),)))
            fields = (None, None, extra[0] if extra else None)
        shown = next((text for text in fields if text is not None), None)
        if shown is not None and "content" not in provider_capabilities(providers[name]):
            errors.append(_resolve_error(
                Code.KIND, shown.span,
                f"Kind '{alias}' uses provider '{name}', which shows only a title.",
                f'Remove "{shown.display}" or map \'{alias}\' to a provider with '
                "content support."))
        return fields

    def kind_role(alias: str, span: Span, wanted: tuple[Role, ...], what: str,
                  fix: str = ""):
        """``(provider name, role)`` of ``alias``, or None with its error.
        ``fix`` replaces the advice for a role that does not belong."""
        if alias not in config.kinds:
            errors.append(_resolve_error(Code.KIND, span,
                                         f"Unknown {what} kind '{alias}'.",
                                         f"Map {alias} under [kinds] in "
                                         f"{config.path.name} or choose a known kind."
                                         + (' A message\'s result is written returns "text", '
                                            "straight after its label." if alias == "returns" else "")))
            return None
        name = config.kinds[alias]
        provider = providers.get(name)
        if provider is None:
            errors.append(Diagnostic(
                code=Code.PROVIDER, stage=Stage.PROVIDER,
                span=config.value_spans.get(f"kinds.{alias}"),
                message=f"Kind '{alias}' maps to unregistered provider '{name}'.",
                fix="Enable the installed entry or remove the mapping.",
                related=(Related(span, f"{alias} used here"),)))
            return None
        role = provider.role
        if role not in wanted:
            fix = fix or {
                Role.CONTAINER: "A frame must open a block.",
                Role.MESSAGE: "A message kind belongs after a message label.",
            }.get(role, "An element must be declared as ID = kind \"title\".")
            errors.append(_resolve_error(Code.ROLE, span,
                                         f"Kind '{alias}' has role {role.value}, "
                                         f"expected {' or '.join(r.value for r in wanted)}.",
                                         fix))
            return None
        return name, role

    declared: dict[str, _Decl] = {}
    elements: dict[str, Element] = {}
    order: list[Element] = []
    top_index: dict[str, int] = {}

    def build(block: _Block, key: FrameKey) -> Frame:
        children = []
        for index, child in enumerate(block.children):
            child_key = key + (index,)
            if isinstance(child, _Block):
                children.append(build(child, child_key))
                continue
            ident = child.id.value
            if key == ():
                top = index
            else:
                top = key[0]
            if ident in declared:
                first = declared[ident]
                errors.append(_resolve_error(Code.DUPLICATE, child.id.span,
                                             f"'{ident}' is already declared.",
                                             "Choose a fresh ID.",
                                             (Related(first.span, "previous declaration"),)))
            else:
                declared[ident] = child
                top_index[ident] = top
            found = kind_role(child.kind.value, child.kind.span,
                              (Role.NODE, Role.TRANSIT), "element")
            name, role = found if found else ("", Role.NODE)
            fields = (content(child, child.kind.value, name, role) if found
                      else (None, None, None))
            element = Element(ident, child.kind.value, name, role, child.title,
                              key, child.span, child.id.span, child.kind.span,
                              *fields, style_ref(child.style, role if found else None))
            if found and ident not in elements and declared[ident] is child:
                elements[ident] = element
            children.append(element)
            if declared[ident] is child:
                order.append(element)
        if key == ():
            return Frame((), Direction.DOWN, tuple(children))
        found = kind_role(block.kind.value, block.kind.span, (Role.CONTAINER,), "frame")
        return Frame(key, block.direction, tuple(children), block.kind.value,
                     found[0] if found else None, block.title, block.span,
                     block.kind.span,
                     style_ref(block.style, Role.CONTAINER if found else None))

    root = build(document.root, ())

    def lookup(token: _Token) -> Element | None:
        if token.value not in declared:
            errors.append(_resolve_error(Code.UNKNOWN, token.span,
                                         f"No declaration for '{token.value}'.",
                                         "Declare it or correct the reference."))
            return None
        return elements.get(token.value)  # None if its kind failed

    def message_kind(token: _Token | None, span: Span, fix: str = ""):
        """The kind a message or key entry names, or the default, with its
        ``kind_role``. ``span`` locates the statement and ``fix`` replaces
        the advice for a wrong role."""
        if token is not None:
            return token.value, kind_role(token.value, token.span, (Role.MESSAGE,), "message", fix)
        if DEFAULT_MESSAGE_KIND in config.kinds:
            return DEFAULT_MESSAGE_KIND, kind_role(DEFAULT_MESSAGE_KIND, span, (Role.MESSAGE,),
                                                   "message", fix)
        errors.append(_resolve_error(Code.KIND, span,
                                     "No kind given and 'call' is not mapped.",
                                     "Map call under [kinds] or name a message kind."))
        return DEFAULT_MESSAGE_KIND, None

    messages: list[Message] = []
    for ordinal, stmt in enumerate(document.messages, start=1):
        src, dst = lookup(stmt.source), lookup(stmt.target)
        via = lookup(stmt.via) if stmt.via else None
        kind, found = message_kind(stmt.kind, stmt.span)
        if stmt.source.value == stmt.target.value and stmt.source.value in declared:
            errors.append(_resolve_error(Code.ENDPOINT, stmt.target.span,
                                         "Self edges are unsupported.",
                                         "Choose a different destination."))
        else:
            for token, element in ((stmt.source, src), (stmt.target, dst)):
                if element is not None and element.role is Role.TRANSIT:
                    errors.append(_resolve_error(
                        Code.ENDPOINT, token.span,
                        f"'{token.value}' is a transit, not an ordinary node.",
                        f"Use {token.value} as a transit with via and supply "
                        "an ordinary endpoint.",
                        (Related(element.span, "declared here"),)))
        if via is not None and via.role is not Role.TRANSIT:
            errors.append(_resolve_error(Code.TRANSIT, stmt.via.span,
                                         f"'{stmt.via.value}' does not expose a passage.",
                                         "The via target must be a transit kind.",
                                         (Related(via.span, "declared here"),)))
        messages.append(Message(
            ordinal, stmt.source.value, stmt.target.value, stmt.label, kind,
            found[0] if found else "", stmt.span, stmt.source.span,
            stmt.target.span, stmt.kind.span if stmt.kind else None,
            stmt.via.value if stmt.via else None,
            stmt.via.span if stmt.via else None,
            style_ref(stmt.style, Role.MESSAGE if found else None),
            stmt.dashed, stmt.result))

    placements: list[Placement] = []
    anchored: dict[int, _PlacementStmt] = {}
    for stmt in document.placements:
        child_known = stmt.child.value in declared
        anchor_known = stmt.anchor.value in declared
        lookup(stmt.child)
        lookup(stmt.anchor)
        if child_known and anchor_known:
            problem = _check_placement(stmt, document, root, declared, top_index, anchored)
            if problem is not None:
                errors.append(problem)
        placements.append(Placement(stmt.child.value, stmt.anchor.value,
                                    stmt.span, stmt.child.span, stmt.anchor.span))

    def key_entry(entry: _KeyEntry) -> KeyEntry:
        if entry.arrow is not None:
            kind, found = message_kind(
                entry.kind, entry.span,
                "Remove the arrow to show a shape, or name a message kind." if entry.kind else
                "Name a message kind after the arrow, or map call to a message provider under "
                "[kinds].")
        else:
            kind = entry.kind.value
            found = kind_role(kind, entry.kind.span, (Role.NODE, Role.TRANSIT, Role.CONTAINER), "item",
                              f'Write -> {kind} "label" to show a line.')
        role = found[1] if found else Role.MESSAGE
        return KeyEntry(kind, role, entry.label, entry.span,
                        entry.arrow is not None and entry.arrow.value == "-->",
                        style_ref(entry.style, role if found else None),
                        entry.kind.span if entry.kind else None)

    key = None
    if document.key is not None:
        key = DiagramKey(tuple(map(key_entry, document.key.entries)), document.key.span)
    if errors:
        raise DiagramError(errors)
    title = document.title.text if document.title is not None else None
    diagram = ResolvedDiagram(source, root, tuple(order), tuple(messages),
                              tuple(placements), title=title, key=key)
    if key is not None:
        errors = _check_key(key, diagram)
        if errors:
            raise DiagramError(errors)
    resolved = resolve_styles(diagram, config, providers)
    errors = check_styles(diagram, resolved, config, providers)
    if errors:
        raise DiagramError(errors)
    return ResolvedDiagram(source, root, tuple(order), tuple(messages),
                           tuple(placements), resolved, title, key)


def _check_key(key: DiagramKey, diagram: ResolvedDiagram) -> list[Diagnostic]:
    """Entries that repeat another one or stand for nothing drawn."""
    errors: list[Diagnostic] = []
    seen: dict[tuple, KeyEntry] = {}
    for entry in key.entries:
        name = entry.style.name if entry.style else None
        first = seen.setdefault((entry.kind, entry.dashed, name), entry)
        if first is not entry:
            errors.append(_resolve_error(Code.DUPLICATE, entry.span,
                                         "The key already has an entry for these items.",
                                         "Remove one of the two entries.",
                                         (Related(first.span, "first entry"),)))
        elif not matches(entry, diagram):
            near = next(iter(matches(entry, diagram, exact=False)), None)
            errors.append(_resolve_error(
                Code.UNKNOWN, entry.span, "This key entry matches nothing in the diagram.",
                f'Write {entry_form(near)} "label" to match the {entry.kind} cited here, or remove '
                "the entry." if near is not None else "Remove the entry or correct its kind.",
                (Related(near.span, f"a {entry.kind} drawn here"),) if near is not None else ()))
    return errors


def _check_placement(stmt: _PlacementStmt, document: Document, root: Frame,
                     declared: dict[str, _Decl], top_index: dict[str, int],
                     anchored: dict[int, _PlacementStmt]) -> Diagnostic | None:
    """Check one placement between declared IDs; record its root item as
    anchored when it holds, else return the PLACEMENT diagnostic.

    ``top_index`` gives each ID's root item from its first declaration;
    ``root`` is the frame built from ``document``, item for item."""
    child, anchor = stmt.child.value, stmt.anchor.value
    item_index = top_index[child]
    parsed_item = document.root.children[item_index]

    def fail(message: str, fix: str, related: tuple[Related, ...]) -> Diagnostic:
        return _resolve_error(Code.PLACEMENT, stmt.span, message, fix, related)

    if isinstance(parsed_item, _Block) and parsed_item.direction is not Direction.DOWN:
        return fail(f"'{child}' is inside an across frame.",
                    "Anchor a down wrapper or leave it unanchored.",
                    (Related(parsed_item.span, "frame"),))
    issue = placement_issue(root.children[item_index], child, item_index,
                            top_index[anchor], anchored=item_index in anchored)
    if issue is None:
        anchored[item_index] = stmt
        return None
    if issue == "first_leaf":
        return fail(f"'{child}' is not the first leaf of its root item.",
                    "Anchor the first element of the root item instead.",
                    (Related(declared[child].span, f"{child} declared here"),))
    if issue == "earlier":
        return fail("The anchor must be in an earlier root item.",
                    f"Anchor {child} to an element declared before its root item.",
                    (Related(declared[anchor].span, f"{anchor} declared here"),))
    if issue == "anchored":
        return fail(f"'{child}''s root item already has an anchor.",
                    "Remove one of the placements.",
                    (Related(anchored[item_index].span, "first placement"),))
    assert_never(issue)
