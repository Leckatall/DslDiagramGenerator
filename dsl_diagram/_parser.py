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
from .model import Code, Diagnostic, DiagramError, Direction, Span, Stage, Text

# ---------------------------------------------------------------------------
# Tokens and parsed statements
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
    """``id = kind "title"``."""

    id: _Token
    kind: _Token
    title: Text
    span: Span


@dataclass
class _Block:
    """A frame block, or the invisible root (no kind, title or spans)."""

    kind: _Token | None
    title: Text | None
    direction: Direction
    span: Span | None
    open_span: Span | None  # the "{" token
    children: list[_Decl | _Block] = field(default_factory=list)


@dataclass(frozen=True)
class _MessageStmt:
    """``source -> target "label" [kind] [via transit]``."""

    source: _Token
    target: _Token
    label: Text
    kind: _Token | None
    via: _Token | None
    span: Span


@dataclass(frozen=True)
class _PlacementStmt:
    """``child under anchor``."""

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


Statement: TypeAlias = _Decl | _Block | _MessageStmt | _PlacementStmt | _Token
"""One parsed line. A ``_Block`` opens a frame; a ``_Token`` is its closing ``}``."""


def _join(a: Span, b: Span) -> Span:
    return Span(a.source, a.line, a.column, b.end_line, b.end_column)


def _parse_error(code: Code, span: Span | None, message: str, fix: str) -> Diagnostic:
    return Diagnostic(code=code, message=message, stage=Stage.PARSE, span=span, fix=fix)


def _display(raw: str) -> str:
    return re.sub(" +", " ", raw).strip(" ")


class _LineError(Exception):
    def __init__(self, diagnostic: Diagnostic):
        self.diagnostic = diagnostic


_FORMS = ('Write one statement per line: id = kind "title", '
          'kind "title" [across|down] {, }, a -> b "label" [kind] [via t], '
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
        elif c == "-" and line.startswith("->", i):
            tokens.append(_Token(_ARROW, "->", line_span(source, number, i, i + 2)))
            i += 2
        elif c == '"':
            i = _string(line, i, number, source, tokens)
        elif c.isdigit():
            raise _syntax(line_span(source, number, i, i + 1),
                          "An ID starts with a letter or underscore.",
                          "Rename the ID so it begins with A-Z, a-z or _.")
        else:
            raise _syntax(line_span(source, number, i, i + 1),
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

    def end(self) -> None:
        token = self.peek()
        if token is not None:
            raise _syntax(token.span, "Unexpected token at end of statement.",
                          "Put one statement per line.")


def _statement(tokens: list[_Token]) -> Statement:
    span = _join(tokens[0].span, tokens[-1].span)
    cur = _Cursor(tokens, span)
    first = tokens[0]
    second = tokens[1] if len(tokens) > 1 else None
    if first.type == _RBRACE:
        cur.take(_RBRACE, "}")
        cur.end()
        return first
    if first.type != _ID:
        raise _syntax(first.span, "A statement starts with an ID, a kind or }.",
                      "Remove the leading punctuation.")
    if second is not None and second.type == _EQ:
        ident = cur.ident("an element ID")
        cur.take(_EQ, "=")
        kind = cur.ident("a kind")
        title = cur.take(_STR, "a quoted title")
        cur.end()
        return _Decl(ident, kind, title.text, span)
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
        return _MessageStmt(source, target, label.text, kind, via, span)
    if second is not None and second.type == _ID and second.value == "under":
        child = cur.ident("a child ID")
        cur.keyword("under")
        anchor = cur.ident("an anchor ID")
        cur.end()
        return _PlacementStmt(child, anchor, span)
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
        return _Block(kind, title.text, direction, span, brace.span)
    if first.value in RESERVED:
        raise _syntax(first.span, f"'{first.value}' is reserved.",
                      "Choose a different name.")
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
    if errors:
        raise DiagramError(errors)
    return Document(source, root, tuple(messages), tuple(placements))
