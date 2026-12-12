"""DSL grammar, resolution and TOML project loading (spec A, B, G, K).

``parse`` turns source text into a private ``Document``; ``resolve`` checks it
against a project and registry and returns a ``ResolvedDiagram``;
``load_config`` reads and validates a closed TOML project.
"""

from __future__ import annotations

import re
import tomllib
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .model import (
    Code,
    Diagnostic,
    DiagramError,
    Direction,
    Element,
    Frame,
    FrameKey,
    Message,
    Palette,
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

__all__ = ["Document", "parse", "resolve", "load_config", "RESERVED"]

RESERVED = frozenset({"via", "under", "across", "down"})
DEFAULT_MESSAGE_KIND = "call"

_ID_START = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_")
_ID_CHARS = _ID_START | set("0123456789")
_ID_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")

# ---------------------------------------------------------------------------
# Tokens and private document
# ---------------------------------------------------------------------------

_ID, _STR, _EQ, _ARROW, _LBRACE, _RBRACE = "id", "string", "=", "->", "{", "}"


@dataclass(frozen=True)
class _Token:
    type: str
    value: str  # identifier text, decoded string or punctuation
    span: Span
    text: Text | None = None


@dataclass(frozen=True)
class _Decl:
    id: _Token
    kind: _Token
    title: Text
    span: Span


@dataclass
class _Block:
    kind: _Token | None
    title: Text | None
    direction: Direction
    span: Span | None
    open_span: Span | None  # the "{" token
    children: list = field(default_factory=list)  # _Decl | _Block


@dataclass(frozen=True)
class _MessageStmt:
    source: _Token
    target: _Token
    label: Text
    kind: _Token | None
    via: _Token | None
    span: Span


@dataclass(frozen=True)
class _PlacementStmt:
    child: _Token
    anchor: _Token
    span: Span


@dataclass(frozen=True)
class Document:
    """Parsed statements: the declaration tree plus root-level relations."""

    source: str
    root: _Block
    messages: tuple[_MessageStmt, ...]
    placements: tuple[_PlacementStmt, ...]


def _span(source: str, line: int, start: int, end: int) -> Span:
    """Span over 0-based ``start``..``end`` code points of ``line``."""
    return Span(source, line, start + 1, line, end + 1)


def _join(a: Span, b: Span) -> Span:
    return Span(a.source, a.line, a.column, b.end_line, b.end_column)


def _diag(code: Code, stage: Stage, span: Span | None, message: str,
          fix: str = "", related: tuple[Related, ...] = (),
          option: str | None = None) -> Diagnostic:
    return Diagnostic(code=code, message=message, stage=stage, span=span,
                      related=related, fix=fix, option=option)


def _display(raw: str) -> str:
    return re.sub(" +", " ", raw).strip(" ")


class _LineError(Exception):
    def __init__(self, diagnostic: Diagnostic):
        self.diagnostic = diagnostic


_FORMS = ('Write one statement per line: id = kind "title", '
          'kind "title" [across|down] {, }, a -> b "label" [kind] [via t], '
          "or child under anchor. Imports and code are not supported.")


def _syntax(span: Span, message: str, fix: str = "") -> _LineError:
    return _LineError(_diag(Code.SYNTAX, Stage.PARSE, span, message,
                            fix or _FORMS))


def _is_control(char: str) -> bool:
    return unicodedata.category(char) == "Cc"


def _tokenize(line: str, number: int, source: str) -> list[_Token]:
    tokens: list[_Token] = []
    i, n = 0, len(line)
    while i < n:
        c = line[i]
        if c in " \t":
            i += 1
        elif c in _ID_START:
            j = i + 1
            while j < n and line[j] in _ID_CHARS:
                j += 1
            tokens.append(_Token(_ID, line[i:j], _span(source, number, i, j)))
            i = j
        elif c in "={}":
            tokens.append(_Token(c, c, _span(source, number, i, i + 1)))
            i += 1
        elif c == "-" and line.startswith("->", i):
            tokens.append(_Token(_ARROW, "->", _span(source, number, i, i + 2)))
            i += 2
        elif c == '"':
            i = _string(line, i, number, source, tokens)
        elif c.isdigit():
            raise _syntax(_span(source, number, i, i + 1),
                          "An ID starts with a letter or underscore.",
                          "Rename the ID so it begins with A-Z, a-z or _.")
        else:
            raise _syntax(_span(source, number, i, i + 1),
                          f"Unexpected character {c!r}.",
                          "Remove it; only IDs, strings, =, ->, { and } "
                          "are allowed.")
    return tokens


def _string(line: str, start: int, number: int, source: str,
            tokens: list[_Token]) -> int:
    out: list[str] = []
    i, n = start + 1, len(line)
    while i < n:
        c = line[i]
        if c == '"':
            span = _span(source, number, start, i + 1)
            raw = "".join(out)
            display = _display(raw)
            if not display:
                raise _syntax(span, "Strings must not be blank.",
                              "Write a visible title or label.")
            text = Text(raw=raw, display=display, span=span)
            tokens.append(_Token(_STR, raw, span, text))
            return i + 1
        if c == "\\":
            nxt = line[i + 1] if i + 1 < n else ""
            if nxt not in ('"', "\\"):
                raise _LineError(_diag(
                    Code.ESCAPE, Stage.PARSE, _span(source, number, i, i + 2 if nxt else i + 1),
                    "Only quote and backslash may be escaped.",
                    'Write \\" or \\\\, or remove the backslash.'))
            out.append(nxt)
            i += 2
            continue
        if _is_control(c):
            raise _syntax(_span(source, number, i, i + 1),
                          f"Control character U+{ord(c):04X} in string.",
                          "Remove it; strings are single-line text.")
        out.append(c)
        i += 1
    raise _syntax(_span(source, number, start, n),
                  "Unterminated string.",
                  "Close the string with a double quote on the same line.")


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------


class _Cursor:
    def __init__(self, tokens: list[_Token], statement: Span):
        self.tokens, self.i, self.statement = tokens, 0, statement

    def peek(self) -> _Token | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def take(self, type_: str, what: str) -> _Token:
        token = self.peek()
        if token is None:
            raise _syntax(self.statement,
                          f"Incomplete statement: expected {what}.",
                          f"Add {what} to complete the statement. {_FORMS}")
        if token.type != type_:
            raise _syntax(token.span, f"Expected {what}.",
                          f"Replace this token with {what}.")
        self.i += 1
        return token

    def ident(self, what: str) -> _Token:
        token = self.take(_ID, what)
        if token.value in RESERVED:
            raise _syntax(token.span, f"'{token.value}' is reserved.",
                          "Choose a different name.")
        return token

    def keyword(self, word: str) -> bool:
        token = self.peek()
        if token is not None and token.type == _ID and token.value == word:
            self.i += 1
            return True
        return False

    def end(self) -> None:
        token = self.peek()
        if token is not None:
            raise _syntax(token.span, "Unexpected token at end of statement.",
                          "Put one statement per line.")


def _statement(tokens: list[_Token]):
    span = _join(tokens[0].span, tokens[-1].span)
    cur = _Cursor(tokens, span)
    first = tokens[0]
    second = tokens[1] if len(tokens) > 1 else None
    if first.type == _RBRACE:
        cur.take(_RBRACE, "}")
        cur.end()
        return "close", first
    if first.type != _ID:
        raise _syntax(first.span, "A statement starts with an ID, a kind or }.",
                      "Remove the leading punctuation.")
    if second is not None and second.type == _EQ:
        ident = cur.ident("an element ID")
        cur.take(_EQ, "=")
        kind = cur.ident("a kind")
        title = cur.take(_STR, "a quoted title")
        cur.end()
        return "element", _Decl(ident, kind, title.text, span)
    if second is not None and second.type == _ARROW:
        source = cur.ident("a source ID")
        cur.take(_ARROW, "->")
        target = cur.ident("a target ID")
        label = cur.take(_STR, "a quoted label")
        kind = via = None
        token = cur.peek()
        if token is not None and token.type == _ID and token.value != "via":
            kind = cur.ident("a message kind")
        if cur.keyword("via"):
            via = cur.ident("a transit ID")
        cur.end()
        return "message", _MessageStmt(source, target, label.text, kind, via, span)
    if second is not None and second.type == _ID and second.value == "under":
        child = cur.ident("a child ID")
        cur.keyword("under")
        anchor = cur.ident("an anchor ID")
        cur.end()
        return "placement", _PlacementStmt(child, anchor, span)
    if second is not None and second.type == _STR:
        kind = cur.ident("a frame kind")
        title = cur.take(_STR, "a quoted title")
        direction = Direction.DOWN
        if cur.keyword("across"):
            direction = Direction.ACROSS
        elif cur.keyword("down"):
            direction = Direction.DOWN
        brace = cur.take(_LBRACE, "{")
        cur.end()
        return "open", _Block(kind, title.text, direction, span, brace.span)
    if first.value in RESERVED:
        raise _syntax(first.span, f"'{first.value}' is reserved.",
                      "Choose a different name.")
    raise _syntax(span, "Unrecognised statement.")


def parse(text: str, source: str) -> Document:
    """Parse UTF-8 source text (LF or CRLF). Raises DiagramError."""
    errors: list[Diagnostic] = []
    parsed: list[tuple[str, object]] = []
    for number, line in enumerate(text.split("\n"), start=1):
        if line.endswith("\r"):
            line = line[:-1]
        try:
            tokens = _tokenize(line, number, source)
            if tokens:
                parsed.append(_statement(tokens))
        except _LineError as error:
            errors.append(error.diagnostic)
    if errors:
        raise DiagramError(errors)

    root = _Block(None, None, Direction.DOWN, None, None)
    stack = [root]
    messages: list[_MessageStmt] = []
    placements: list[_PlacementStmt] = []
    for form, item in parsed:
        if form == "element":
            stack[-1].children.append(item)
        elif form == "open":
            stack[-1].children.append(item)
            stack.append(item)
        elif form == "close":
            if len(stack) == 1:
                errors.append(_diag(Code.SYNTAX, Stage.PARSE, item.span,
                                    "Unmatched closing brace.",
                                    "Remove it or open a frame before it."))
                continue
            block = stack.pop()
            if not block.children:
                errors.append(_diag(Code.SYNTAX, Stage.PARSE, block.span,
                                    "A frame must contain an element or frame.",
                                    "Add a child or remove the frame."))
        else:
            if len(stack) > 1:
                errors.append(_diag(Code.SYNTAX, Stage.PARSE, item.span,
                                    f"A {form} must be at root level.",
                                    "Move it outside every frame."))
                continue
            (messages if form == "message" else placements).append(item)
    for block in stack[1:]:
        errors.append(_diag(Code.SYNTAX, Stage.PARSE, block.open_span,
                            "Unmatched opening brace.",
                            "Close the frame with } on its own line."))
    if not parsed:
        errors.append(_diag(Code.SYNTAX, Stage.PARSE, Span(source, 1, 1, 1, 1),
                            "The diagram is empty.", "Declare an element."))
    if errors:
        raise DiagramError(errors)
    return Document(source, root, tuple(messages), tuple(placements))


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------


def _first_leaf(item) -> _Decl:
    while isinstance(item, _Block):
        item = item.children[0]
    return item


def resolve(document: Document, config: ProjectConfig,
            providers: Registry) -> ResolvedDiagram:
    """Resolve kinds, references and ordinals. Raises DiagramError."""
    errors: list[Diagnostic] = []
    source = document.source

    def kind_role(token: _Token, wanted: tuple[Role, ...], what: str):
        alias = token.value
        if alias not in config.kinds:
            errors.append(_diag(Code.KIND, Stage.RESOLVE, token.span,
                                f"Unknown {what} kind '{alias}'.",
                                f"Map {alias} under [kinds] in "
                                f"{config.path.name} or choose a known kind."))
            return None
        name = config.kinds[alias]
        provider = providers.get(name)
        if provider is None:
            errors.append(_diag(
                Code.PROVIDER, Stage.PROVIDER,
                config.value_spans.get(f"kinds.{alias}"),
                f"Kind '{alias}' maps to unregistered provider '{name}'.",
                "Enable the installed entry or remove the mapping.",
                (Related(token.span, f"{alias} used here"),)))
            return None
        role = provider.role
        if role not in wanted:
            fix = {
                Role.CONTAINER: "A frame must open a block.",
                Role.MESSAGE: "A message kind belongs after a message label.",
            }.get(role, "An element must be declared as ID = kind \"title\".")
            errors.append(_diag(Code.ROLE, Stage.RESOLVE, token.span,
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
                errors.append(_diag(Code.DUPLICATE, Stage.RESOLVE, child.id.span,
                                    f"'{ident}' is already declared.",
                                    "Choose a fresh ID.",
                                    (Related(first.span, "previous declaration"),)))
            else:
                declared[ident] = child
                top_index[ident] = top
            found = kind_role(child.kind, (Role.NODE, Role.TRANSIT), "element")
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
        found = kind_role(block.kind, (Role.CONTAINER,), "frame")
        return Frame(key, block.direction, tuple(children), block.kind.value,
                     found[0] if found else None, block.title, block.span,
                     block.kind.span)

    root = build(document.root, ())

    def lookup(token: _Token) -> Element | None:
        if token.value not in declared:
            errors.append(_diag(Code.UNKNOWN, Stage.RESOLVE, token.span,
                                f"No declaration for '{token.value}'.",
                                "Declare it or correct the reference."))
            return None
        return elements.get(token.value)  # None if its kind failed

    messages: list[Message] = []
    for ordinal, stmt in enumerate(document.messages, start=1):
        src, dst = lookup(stmt.source), lookup(stmt.target)
        via = lookup(stmt.via) if stmt.via else None
        if stmt.kind is not None:
            found = kind_role(stmt.kind, (Role.MESSAGE,), "message")
            kind = stmt.kind.value
        elif DEFAULT_MESSAGE_KIND in config.kinds:
            found = kind_role(_Token(_ID, DEFAULT_MESSAGE_KIND, stmt.span),
                              (Role.MESSAGE,), "message")
            kind = DEFAULT_MESSAGE_KIND
        else:
            errors.append(_diag(Code.KIND, Stage.RESOLVE, stmt.span,
                                "No kind given and 'call' is not mapped.",
                                "Map call under [kinds] or name a message kind."))
            found, kind = None, DEFAULT_MESSAGE_KIND
        if stmt.source.value == stmt.target.value and stmt.source.value in declared:
            errors.append(_diag(Code.ENDPOINT, Stage.RESOLVE, stmt.target.span,
                                "Self edges are unsupported.",
                                "Choose a different destination."))
        else:
            for token, element in ((stmt.source, src), (stmt.target, dst)):
                if element is not None and element.role is Role.TRANSIT:
                    errors.append(_diag(
                        Code.ENDPOINT, Stage.RESOLVE, token.span,
                        f"'{token.value}' is a transit, not an ordinary node.",
                        f"Use {token.value} as a transit with via and supply "
                        "an ordinary endpoint.",
                        (Related(element.span, "declared here"),)))
        if via is not None and via.role is not Role.TRANSIT:
            errors.append(_diag(Code.TRANSIT, Stage.RESOLVE, stmt.via.span,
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
            _check_placement(stmt, document, declared, top_index, anchored, errors)
        placements.append(Placement(stmt.child.value, stmt.anchor.value,
                                    stmt.span, stmt.child.span, stmt.anchor.span))

    if errors:
        raise DiagramError(errors)
    return ResolvedDiagram(source, root, tuple(order), tuple(messages),
                           tuple(placements))


def _check_placement(stmt, document, declared, top_index, anchored, errors):
    child, anchor = stmt.child.value, stmt.anchor.value
    item_index = top_index[child]
    item = document.root.children[item_index]
    anchor_decl = declared[anchor]

    def fail(message: str, fix: str, related: tuple[Related, ...]) -> None:
        errors.append(_diag(Code.PLACEMENT, Stage.RESOLVE, stmt.span, message,
                            fix, related))

    if isinstance(item, _Block) and item.direction is not Direction.DOWN:
        fail(f"'{child}' is inside an across frame.",
             "Place a leaf or a down stack.", (Related(item.span, "frame"),))
    elif _first_leaf(item) is not declared[child]:
        fail(f"'{child}' is not the first leaf of its root item.",
             "Anchor the first element of the root item instead.",
             (Related(declared[child].span, f"{child} declared here"),))
    elif top_index[anchor] >= item_index:
        fail("The anchor must be in an earlier root item.",
             f"Anchor {child} to an element declared before its root item.",
             (Related(anchor_decl.span, f"{anchor} declared here"),))
    elif item_index in anchored:
        fail(f"'{child}''s root item already has an anchor.",
             "Remove one of the placements.",
             (Related(anchored[item_index].span, "first placement"),))
    else:
        anchored[item_index] = stmt


# ---------------------------------------------------------------------------
# Project configuration
# ---------------------------------------------------------------------------

_INT_KEYS = ("width", "title_px", "label_px", "wrap_px")
_STR_KEYS = ("font", "regular", "bold")
_SCALARS = ("width", "numbered", "font", "regular", "bold",
            "title_px", "label_px", "wrap_px")
_PALETTE = ("paper", "fill", "ink", "line")
_TABLES = ("kinds", "light", "dark")
_COLOUR = re.compile(r"#[0-9A-Fa-f]{6}\Z")
_HEADER = re.compile(r"\s*\[\s*([A-Za-z0-9_.\-]+)\s*\]")
_KEYLINE = re.compile(r"(\s*)([A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*)\s*=\s*")
_TOML_AT = re.compile(r"at line (\d+), column (\d+)")


def _scan_toml(text: str, source: str, errors: list[Diagnostic]):
    """Locate keys and values by dotted name; report duplicate keys."""
    keys: dict[str, Span] = {}
    values: dict[str, Span] = {}
    table = ""
    for number, line in enumerate(text.split("\n"), start=1):
        line = line.rstrip("\r")
        header = _HEADER.match(line)
        if header:
            table = header.group(1)
            name = table
            span = _span(source, number, header.start(1), header.end(1))
        else:
            match = _KEYLINE.match(line)
            if not match:
                continue
            name = f"{table}.{match.group(2)}" if table else match.group(2)
            span = _span(source, number, len(match.group(1)), len(line.rstrip()))
            start = match.end()
            rest = line[start:]
            if rest.startswith('"'):
                close = rest.find('"', 1)
                end = start + close if close > 0 else len(line)
                values[name] = _span(source, number, start + 1, end)
            else:
                value = rest.split("#", 1)[0].rstrip()
                values[name] = _span(source, number, start, start + len(value))
        if name in keys:
            errors.append(_diag(Code.CONFIG, Stage.CONFIG,
                                Span(source, number, 1, number, span.end_column),
                                f"Duplicate key '{name}'.",
                                "Remove the repeated entry.",
                                (Related(keys[name], "first definition"),)))
        else:
            keys[name] = span
    return keys, values


def load_config(path: Path) -> ProjectConfig:
    """Read and validate a closed TOML project. Raises DiagramError (CONFIG)."""
    path = Path(path)
    source = str(path)
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise DiagramError(_diag(Code.CONFIG, Stage.CONFIG, None,
                                 f"Cannot read project file {source}: {error}",
                                 "Create the file or select a readable path.",
                                 option="config")) from error
    errors: list[Diagnostic] = []
    keys, values = _scan_toml(text, source, errors)
    if errors:
        raise DiagramError(errors)
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        at = _TOML_AT.search(str(error))
        line, column = (int(at.group(1)), int(at.group(2))) if at else (1, 1)
        raise DiagramError(_diag(Code.CONFIG, Stage.CONFIG,
                                 Span(source, line, column, line, column + 1),
                                 f"Invalid TOML: {error}",
                                 "Correct the TOML syntax.")) from error

    file_start = Span(source, 1, 1, 1, 1)

    def where(name: str) -> Span:
        while name:
            if name in keys:
                return keys[name]
            name = name.rpartition(".")[0]
        return file_start

    def bad(name: str, message: str, fix: str) -> None:
        errors.append(_diag(Code.CONFIG, Stage.CONFIG, where(name), message, fix))

    for key in data:
        if key not in _SCALARS and key not in _TABLES:
            bad(key, f"Unknown key '{key}'.", "Remove it; the schema is closed.")
    for key in _SCALARS + _TABLES:
        if key not in data:
            bad("", f"Missing required key '{key}'.", f"Add {key}.")
    for key in _INT_KEYS:
        value = data.get(key)
        if key in data and (type(value) is not int or value <= 0):
            bad(key, f"'{key}' must be a positive integer.",
                f"Set {key} to a whole number above 0.")
    if "numbered" in data and type(data["numbered"]) is not bool:
        bad("numbered", "'numbered' must be true or false.", "Use a Boolean.")
    for key in _STR_KEYS:
        value = data.get(key)
        if key in data and (not isinstance(value, str) or not value.strip()):
            bad(key, f"'{key}' must be a nonblank string.", f"Quote a value for {key}.")

    kinds = data.get("kinds")
    if "kinds" in data:
        if not isinstance(kinds, dict) or not kinds:
            bad("kinds", "[kinds] must be a nonempty table.",
                "Map at least one alias to a provider.")
        else:
            for alias, name in kinds.items():
                dotted = f"kinds.{alias}"
                if not _ID_RE.match(alias) or alias in RESERVED:
                    bad(dotted, f"Kind alias '{alias}' is not a valid DSL ID.",
                        "Use letters, digits and underscores, not a reserved word.")
                if not isinstance(name, str) or not name.strip():
                    bad(dotted, f"Kind '{alias}' must name a provider.",
                        'Write a provider name such as "box".')
    palettes = {}
    for table in ("light", "dark"):
        palette = data.get(table)
        if table not in data:
            continue
        if not isinstance(palette, dict):
            bad(table, f"[{table}] must be a table.", "Supply paper, fill, ink and line.")
            continue
        for key in palette:
            if key not in _PALETTE:
                bad(f"{table}.{key}", f"Unknown palette key '{key}'.",
                    "Use exactly paper, fill, ink and line.")
        for key in _PALETTE:
            value = palette.get(key)
            if key not in palette:
                bad(table, f"[{table}] lacks '{key}'.", f"Add {key} = \"#RRGGBB\".")
            elif not isinstance(value, str) or not _COLOUR.match(value):
                bad(f"{table}.{key}", f"'{table}.{key}' must be #RRGGBB.",
                    "Write six hexadecimal digits after #.")
        palettes[table] = palette

    if errors:
        raise DiagramError(errors)
    base = path.parent
    return ProjectConfig(
        path=path,
        width=data["width"],
        numbered=data["numbered"],
        font=data["font"],
        regular=base / data["regular"],
        bold=base / data["bold"],
        title_px=data["title_px"],
        label_px=data["label_px"],
        wrap_px=data["wrap_px"],
        kinds=dict(kinds),
        light=Palette(**{k: palettes["light"][k] for k in _PALETTE}),
        dark=Palette(**{k: palettes["dark"][k] for k in _PALETTE}),
        key_spans=keys,
        value_spans=values,
    )
