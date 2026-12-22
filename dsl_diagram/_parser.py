"""DSL grammar: tokens, parsed statements and ``parse`` (spec A, K).

``parse`` turns source text into a ``Document``: the declaration tree plus
root-level messages and placements, with names still unresolved.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import TypeAlias, assert_never

from ._diagnostics import line_span
from ._lexical import ID_START, RESERVED, identifier_end
from .model import Code, Diagnostic, DiagramError, Direction, Related, Span, Stage, Text

# ---------------------------------------------------------------------------
# Tokens and parsed statements
# ---------------------------------------------------------------------------

_ID, _STR, _EQ, _ARROW, _LBRACE, _RBRACE = "id", "string", "=", "->", "{", "}"
_DASHED_ARROW = "-->"  # an ``_ARROW`` token value
_STYLE = "style"  # ``@name``: value is the name, span covers ``@name``


@dataclass(frozen=True)
class _Token:
    type: str
    value: str  # identifier text, decoded string or punctuation
    span: Span
    text: Text | None = None


@dataclass(frozen=True)
class _Decl:
    """``id = kind "title" ["s2" ["s3"]] [type "t"] [@style]``.

    ``extra`` holds the second and third strings uninterpreted; resolution
    gives them meaning by the kind's role. ``type_span`` covers the ``type``
    keyword and its string."""

    id: _Token
    kind: _Token
    title: Text
    span: Span
    extra: tuple[Text, ...] = ()
    type: Text | None = None
    type_span: Span | None = None
    style: _Token | None = None


@dataclass
class _Block:
    """A frame block, or the invisible root (no kind, title or spans)."""

    kind: _Token | None
    title: Text | None
    direction: Direction
    span: Span | None
    open_span: Span | None  # the "{" token
    children: list[_Decl | _Block] = field(default_factory=list)
    style: _Token | None = None


@dataclass(frozen=True)
class _MessageStmt:
    """``source -> target "label" [kind] [via transit] [@style]``, or ``-->``
    for a dashed line."""

    source: _Token
    target: _Token
    label: Text
    kind: _Token | None
    via: _Token | None
    span: Span
    style: _Token | None = None
    dashed: bool = False


@dataclass(frozen=True)
class _PlacementStmt:
    """``child under anchor``."""

    child: _Token
    anchor: _Token
    span: Span


@dataclass(frozen=True)
class _TitleStmt:
    """``title "text"``: the diagram's own title. With a ``{`` the line opens
    a frame of a kind called ``title`` instead."""

    text: Text
    span: Span


@dataclass(frozen=True)
class Document:
    """Parsed statements: the declaration tree plus root-level relations and
    the diagram's title."""

    source: str
    root: _Block
    messages: tuple[_MessageStmt, ...]
    placements: tuple[_PlacementStmt, ...]
    title: _TitleStmt | None = None


Statement: TypeAlias = _Decl | _Block | _MessageStmt | _PlacementStmt | _TitleStmt | _Token
"""One parsed line. A ``_Block`` opens a frame; a ``_Token`` is its closing ``}``."""


def _join(a: Span, b: Span) -> Span:
    return Span(a.source, a.line, a.column, b.end_line, b.end_column)


def _parse_error(code: Code, span: Span | None, message: str, fix: str,
                 related: tuple[Related, ...] = ()) -> Diagnostic:
    return Diagnostic(code=code, message=message, stage=Stage.PARSE, span=span, fix=fix,
                      related=related)


def _display(raw: str) -> str:
    return re.sub(" +", " ", raw).strip(" ")


class _LineError(Exception):
    def __init__(self, diagnostic: Diagnostic):
        self.diagnostic = diagnostic


_FORMS = ('Write one statement per line: '
          'id = kind "title" ["description"] ["type" | type "type"] [@style], '
          'kind "title" [across|down] [@style] {, }, '
          'a -> b "label" [kind] [via t] [@style] (--> for a dashed line), '
          'title "text", '
          "or child under anchor. Imports and code are not supported.")


def _syntax(span: Span, message: str, fix: str = "") -> _LineError:
    return _LineError(_parse_error(Code.SYNTAX, span, message, fix or _FORMS))


def _is_control(char: str) -> bool:
    return unicodedata.category(char) == "Cc"


def _tokenize(line: str, number: int, source: str) -> list[_Token]:
    tokens: list[_Token] = []
    i, n = 0, len(line)
    while i < n:
        c = line[i]
        if c in " \t":
            i += 1
        elif c in ID_START:
            j = identifier_end(line, i)
            tokens.append(_Token(_ID, line[i:j], line_span(source, number, i, j)))
            i = j
        elif c in "={}":
            tokens.append(_Token(c, c, line_span(source, number, i, i + 1)))
            i += 1
        elif c == "-" and line.startswith(_DASHED_ARROW, i):
            tokens.append(_Token(_ARROW, _DASHED_ARROW, line_span(source, number, i, i + 3)))
            i += 3
        elif c == "-" and line.startswith("->", i):
            tokens.append(_Token(_ARROW, "->", line_span(source, number, i, i + 2)))
            i += 2
        elif c == '"':
            i = _string(line, i, number, source, tokens)
        elif c == "@":
            if i + 1 >= n or line[i + 1] not in ID_START:
                raise _syntax(line_span(source, number, i, i + 1),
                              "Write the style name right after @, starting with a "
                              "letter or _.",
                              "Write @name with no space, e.g. @highlight.")
            j = identifier_end(line, i + 1)
            name = line[i + 1:j]
            if name in RESERVED:
                raise _syntax(line_span(source, number, i + 1, j),
                              f"'{name}' is reserved.", "Choose a different style name.")
            tokens.append(_Token(_STYLE, name, line_span(source, number, i, j)))
            i = j
        elif c.isdigit():
            raise _syntax(line_span(source, number, i, i + 1),
                          "An ID starts with a letter or underscore.",
                          "Rename the ID so it begins with A-Z, a-z or _.")
        else:
            raise _syntax(line_span(source, number, i, i + 1),
                          f"Unexpected character {c!r}.",
                          "Remove it; only IDs, strings, =, ->, -->, { and } "
                          "are allowed.")
    return tokens


def _string(line: str, start: int, number: int, source: str,
            tokens: list[_Token]) -> int:
    out: list[str] = []
    i, n = start + 1, len(line)
    while i < n:
        c = line[i]
        if c == '"':
            span = line_span(source, number, start, i + 1)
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
                raise _LineError(_parse_error(
                    Code.ESCAPE, line_span(source, number, i, i + 2 if nxt else i + 1),
                    "Only quote and backslash may be escaped.",
                    'Write \\" or \\\\, or remove the backslash.'))
            out.append(nxt)
            i += 2
            continue
        if _is_control(c):
            raise _syntax(line_span(source, number, i, i + 1),
                          f"Control character U+{ord(c):04X} in string.",
                          "Remove it; strings are single-line text.")
        out.append(c)
        i += 1
    raise _syntax(line_span(source, number, start, n),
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

    def is_(self, type_: str, value: str | None = None) -> bool:
        token = self.peek()
        return (token is not None and token.type == type_
                and (value is None or token.value == value))

    def style(self) -> _Token | None:
        """An optional trailing ``@name``; a second one is an error."""
        if not self.is_(_STYLE):
            return None
        style = self.take(_STYLE, "@style")
        if self.is_(_STYLE):
            raise _syntax(self.peek().span, "An item takes one style.",
                          "Keep one @name; define a combined style in the project.")
        return style

    def end(self) -> None:
        token = self.peek()
        if token is not None:
            raise _syntax(token.span, "Unexpected token at end of statement.",
                          "Put one statement per line.")


def _after_style(style: _Token) -> _LineError:
    return _syntax(style.span, f"Put @{style.value} after the strings.",
                   "Move the style to the end of the statement.")


def _declaration(cur: _Cursor, span: Span) -> _Decl:
    ident = cur.ident("an element ID")
    cur.take(_EQ, "=")
    kind = cur.ident("a kind")
    if cur.is_(_STYLE):
        raise _after_style(cur.peek())
    title = cur.take(_STR, "a quoted title")
    extra: list[_Token] = []
    while cur.is_(_STR):
        if len(extra) == 2:
            raise _syntax(cur.peek().span,
                          "A declaration takes at most a title, a description and a type.",
                          "Remove the extra string or join it to the description.")
        extra.append(cur.take(_STR, "a quoted string"))
    type_text = type_span = None
    if cur.is_(_ID, "type"):
        keyword = cur.take(_ID, "type")
        if len(extra) == 2:
            raise _LineError(_parse_error(
                Code.SYNTAX, keyword.span,
                "This declaration already has a type (third string).",
                "Remove the third string or the type keyword.",
                (Related(extra[1].span, "third string"),)))
        if not cur.is_(_STR):
            raise _syntax(keyword.span, "Expected a quoted type after type.",
                          'Write type "..." with the type in quotes.')
        string = cur.take(_STR, "a quoted type")
        type_text, type_span = string.text, _join(keyword.span, string.span)
        if cur.is_(_STR) or cur.is_(_ID, "type"):
            raise _syntax(cur.peek().span, "The type comes last, before any @style.",
                          "Remove the extra text after the type.")
    style = cur.style()
    token = cur.peek()
    if token is not None and style is not None and token.type in (_STR, _ID):
        raise _after_style(style)
    if token is not None and token.type == _ID:
        raise _syntax(token.span, "Only type or @style may follow the strings.",
                      'Write type "..." for a type, or @name for a style.')
    cur.end()
    return _Decl(ident, kind, title.text, span, tuple(t.text for t in extra),
                 type_text, type_span, style)


def _frame(cur: _Cursor, span: Span) -> _Block:
    kind = cur.ident("a frame kind")
    title = cur.take(_STR, "a quoted title")
    if cur.is_(_STR):
        raise _syntax(cur.peek().span, "A frame takes one title.",
                      "Remove the extra string; frames show only a heading.")
    direction = Direction.DOWN
    if cur.keyword("across"):
        direction = Direction.ACROSS
    elif cur.keyword("down"):
        direction = Direction.DOWN
    style = cur.style()
    if style is not None and (cur.is_(_ID, "across") or cur.is_(_ID, "down")):
        raise _syntax(cur.peek().span, f"Write the direction before @{style.value}.",
                      f'Write kind "title" {cur.peek().value} @{style.value} {{.')
    brace = cur.take(_LBRACE, "{")
    if cur.is_(_STYLE):
        name = cur.peek().value
        raise _syntax(cur.peek().span, f"Put @{name} before {{ on the frame line.",
                      f'Write kind "title" @{name} {{.')
    cur.end()
    return _Block(kind, title.text, direction, span, brace.span, style=style)


def _title(cur: _Cursor, span: Span) -> _TitleStmt:
    cur.keyword("title")
    text = cur.take(_STR, "a quoted title")
    token = cur.peek()
    if token is None:
        return _TitleStmt(text.text, span)
    if token.type == _STR:
        raise _syntax(token.span, "A title takes one string.",
                      "Remove the extra string or join it to the title.")
    if token.type == _STYLE:
        raise _syntax(token.span, "A title takes no style.",
                      "Remove the style; set the title's size, colour and font under "
                      "[title] in the project file.")
    raise _syntax(token.span, "Expected the end of a title.",
                  'Write title "text" alone on its line, or add { to open a frame of '
                  "kind title.")


def _message(cur: _Cursor, span: Span) -> _MessageStmt:
    source = cur.ident("a source ID")
    arrow = cur.take(_ARROW, "->")
    target = cur.ident("a target ID")
    label = cur.take(_STR, "a quoted label")
    if cur.is_(_STR):
        raise _syntax(cur.peek().span, "A relationship takes one label.",
                      "Remove the extra string or join it to the label.")
    kind = via = None
    token = cur.peek()
    if token is not None and token.type == _ID and token.value != "via":
        kind = cur.ident("a message kind")
    if cur.keyword("via"):
        via = cur.ident("a transit ID")
    style = cur.style()
    if style is not None and cur.is_(_ID):
        raise _syntax(cur.peek().span, f"Write kind and via before @{style.value}.",
                      f"Move @{style.value} to the end of the statement.")
    cur.end()
    return _MessageStmt(source, target, label.text, kind, via, span, style,
                        arrow.value == _DASHED_ARROW)


def _statement(tokens: list[_Token]) -> Statement:
    span = _join(tokens[0].span, tokens[-1].span)
    cur = _Cursor(tokens, span)
    first = tokens[0]
    second = tokens[1] if len(tokens) > 1 else None
    if first.type == _RBRACE:
        cur.take(_RBRACE, "}")
        cur.end()
        return first
    if first.type == _STYLE:
        raise _syntax(first.span, "A style follows the item it applies to.",
                      f"Move @{first.value} to the end of the item's line, or before "
                      "{ on a frame line.")
    if first.type != _ID:
        raise _syntax(first.span, "A statement starts with an ID, a kind or }.",
                      "Remove the leading punctuation.")
    if second is not None and second.type == _EQ:
        return _declaration(cur, span)
    if second is not None and second.type == _ARROW:
        return _message(cur, span)
    if second is not None and second.type == _ID and second.value == "under":
        child = cur.ident("a child ID")
        cur.keyword("under")
        anchor = cur.ident("an anchor ID")
        if cur.is_(_STYLE):
            raise _syntax(cur.peek().span, "Placements have no style.",
                          "Remove the style; style the items themselves.")
        cur.end()
        return _PlacementStmt(child, anchor, span)
    if second is not None and second.type == _STR:
        if first.value == "title" and all(token.type != _LBRACE for token in tokens):
            return _title(cur, span)
        return _frame(cur, span)
    if first.value in RESERVED:
        raise _syntax(first.span, f"'{first.value}' is reserved.",
                      "Choose a different name.")
    if first.value == "align":
        raise _syntax(first.span, "align is not supported.",
                      "Rewrite with under, across or down frames; see the align "
                      "rewrite table in the placement documentation.")
    raise _syntax(span, "Unrecognised statement.")


def parse(text: str, source: str) -> Document:
    """Parse UTF-8 source text (LF or CRLF). Raises DiagramError."""
    errors: list[Diagnostic] = []
    parsed: list[Statement] = []
    for number, line in enumerate(text.split("\n"), start=1):
        line = line.removesuffix("\r")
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
    title: _TitleStmt | None = None
    for item in parsed:
        if isinstance(item, _Decl):
            stack[-1].children.append(item)
        elif isinstance(item, _Block):
            stack[-1].children.append(item)
            stack.append(item)
        elif isinstance(item, _Token):  # the closing "}"
            if len(stack) == 1:
                errors.append(_parse_error(Code.SYNTAX, item.span,
                                           "Unmatched closing brace.",
                                           "Remove it or open a frame before it."))
                continue
            block = stack.pop()
            if not block.children:
                errors.append(_parse_error(Code.SYNTAX, block.span,
                                           "A frame must contain an element or frame.",
                                           "Add a child or remove the frame."))
        elif isinstance(item, _TitleStmt):
            if len(stack) > 1:
                errors.append(_parse_error(Code.SYNTAX, item.span,
                                           "A title must be at root level.",
                                           "Move it outside every frame, or add { to open a "
                                           "frame of kind title."))
            elif title is not None:
                errors.append(_parse_error(Code.SYNTAX, item.span,
                                           "A diagram has one title.",
                                           "Remove this title or join it to the first.",
                                           (Related(title.span, "first title"),)))
            else:
                title = item
        elif len(stack) > 1:
            form = "message" if isinstance(item, _MessageStmt) else "placement"
            errors.append(_parse_error(Code.SYNTAX, item.span,
                                       f"A {form} must be at root level.",
                                       "Move it outside every frame."))
        elif isinstance(item, _MessageStmt):
            messages.append(item)
        elif isinstance(item, _PlacementStmt):
            placements.append(item)
        else:
            assert_never(item)
    for block in stack[1:]:
        errors.append(_parse_error(Code.SYNTAX, block.open_span,
                                   "Unmatched opening brace.",
                                   "Close the frame with } on its own line."))
    if not parsed:
        errors.append(_parse_error(Code.SYNTAX, Span(source, 1, 1, 1, 1),
                                   "The diagram is empty.", "Declare an element."))
    if title is not None and not (root.children or messages or placements):
        errors.append(_parse_error(Code.SYNTAX, title.span,
                                   "The diagram has a title but no elements.",
                                   "Declare an element."))
    if errors:
        raise DiagramError(errors)
    return Document(source, root, tuple(messages), tuple(placements), title)
