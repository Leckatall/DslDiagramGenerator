"""Name resolution: kinds, references, ordinals and static placement checks
(spec B, K).

``resolve`` checks a parsed ``Document`` against a project and registry and
returns a ``ResolvedDiagram``.
"""

from __future__ import annotations

from typing import assert_never

from ._parser import Document, _Block, _Decl, _PlacementStmt, _Token
from ._placement import placement_issue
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
)

DEFAULT_MESSAGE_KIND = "call"


def _resolve_error(code: Code, span: Span | None, message: str, fix: str,
                   related: tuple[Related, ...] = ()) -> Diagnostic:
    return Diagnostic(code=code, message=message, stage=Stage.RESOLVE, span=span,
                      related=related, fix=fix)


def resolve(document: Document, config: ProjectConfig,
            providers: Registry) -> ResolvedDiagram:
    """Resolve kinds, references and ordinals. Raises DiagramError."""
    errors: list[Diagnostic] = []
    source = document.source

    def kind_role(alias: str, span: Span, wanted: tuple[Role, ...], what: str):
        if alias not in config.kinds:
            errors.append(_resolve_error(Code.KIND, span,
                                         f"Unknown {what} kind '{alias}'.",
                                         f"Map {alias} under [kinds] in "
                                         f"{config.path.name} or choose a known kind."))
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
            fix = {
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
            element = Element(ident, child.kind.value, name, role, child.title,
                              key, child.span, child.id.span, child.kind.span)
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
                     block.kind.span)

    root = build(document.root, ())

    def lookup(token: _Token) -> Element | None:
        if token.value not in declared:
            errors.append(_resolve_error(Code.UNKNOWN, token.span,
                                         f"No declaration for '{token.value}'.",
                                         "Declare it or correct the reference."))
            return None
        return elements.get(token.value)  # None if its kind failed

    messages: list[Message] = []
    for ordinal, stmt in enumerate(document.messages, start=1):
        src, dst = lookup(stmt.source), lookup(stmt.target)
        via = lookup(stmt.via) if stmt.via else None
        if stmt.kind is not None:
            found = kind_role(stmt.kind.value, stmt.kind.span, (Role.MESSAGE,), "message")
            kind = stmt.kind.value
        elif DEFAULT_MESSAGE_KIND in config.kinds:
            found = kind_role(DEFAULT_MESSAGE_KIND, stmt.span, (Role.MESSAGE,), "message")
            kind = DEFAULT_MESSAGE_KIND
        else:
            errors.append(_resolve_error(Code.KIND, stmt.span,
                                         "No kind given and 'call' is not mapped.",
                                         "Map call under [kinds] or name a message kind."))
            found, kind = None, DEFAULT_MESSAGE_KIND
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
            stmt.via.span if stmt.via else None))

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

    if errors:
        raise DiagramError(errors)
    return ResolvedDiagram(source, root, tuple(order), tuple(messages),
                           tuple(placements))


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
                    "Place a leaf or a down stack.", (Related(parsed_item.span, "frame"),))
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
