"""DSL grammar: tokens, parsed statements and ``parse`` (spec A, K).

``parse`` turns source text into a ``Document``: the declaration tree plus
root-level messages and placements, with names still unresolved.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field, replace
from typing import TypeAlias, assert_never

from ._diagnostics import line_span
from ._lexical import ID_START, RESERVED, identifier_end
from .model import (
    Code,
    Diagnostic,
    DiagramError,
    Direction,
    KeyGroup,
    Related,
    Span,
    Stage,
    Text,
)

# ---------------------------------------------------------------------------
# Tokens and parsed statements
# ---------------------------------------------------------------------------

_ID, _STR, _EQ, _ARROW, _LBRACE, _RBRACE = "id", "string", "=", "->", "{", "}"
_RETURNS = "returns"  # gives a message's result when a string follows it
_DASHED = frozenset({"-->", "--"})  # ``_ARROW`` token values, as below
_HEADLESS = frozenset({"-", "--"})
_ARROWS = frozenset({"->"}) | _DASHED | _HEADLESS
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
    """``source -> target "label" [returns "result"] [kind] [via transit]
    [@style]``, or ``-->`` for a dashed line, ``-`` or ``--`` for one without
    a head."""

    source: _Token
    target: _Token
    label: Text
    kind: _Token | None
    via: _Token | None
    span: Span
    style: _Token | None = None
    dashed: bool = False
    result: Text | None = None
    headless: bool = False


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
class _KeyEntry:
    """``-> [kind] [@style] "label"``, the same with ``-->``, ``-`` or ``--``, or
    ``kind [@style] "label"`` for a shape (no ``arrow``). Text has neither:
    ``"note"``, or ``"term" "meaning"`` with the meaning as its label."""

    label: Text
    span: Span
    arrow: _Token | None = None
    kind: _Token | None = None
    style: _Token | None = None
    term: Text | None = None

    @property
    def dashed(self) -> bool:
        return self.arrow is not None and self.arrow.value in _DASHED

    @property
    def headless(self) -> bool:
        return self.arrow is not None and self.arrow.value in _HEADLESS


@dataclass(frozen=True)
class _KeyBlock:
    """``key {``, its entries and the closing ``}``. ``span`` covers the
    opening line, ``open_span`` and ``close_span`` the braces. ``groups`` says
    which of the ``entries`` stand in ``"heading" [across|down] {``, ``}``."""

    span: Span
    open_span: Span
    close_span: Span
    entries: tuple[_KeyEntry, ...]
    groups: tuple[KeyGroup, ...] = ()


@dataclass(frozen=True)
class Document:
    """Parsed statements: the declaration tree plus root-level relations, the
    diagram's title and its key."""

    source: str
    root: _Block
    messages: tuple[_MessageStmt, ...]
    placements: tuple[_PlacementStmt, ...]
    title: _TitleStmt | None = None
    key: _KeyBlock | None = None


Statement: TypeAlias = (_Decl | _Block | _MessageStmt | _PlacementStmt | _TitleStmt | _KeyBlock
                        | _Token)
"""One parsed line, or a whole key. A ``_Block`` opens a frame; a ``_Token`` is
its closing ``}``."""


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
          'a -> b "label" [returns "result"] [kind] [via t] [@style] (--> for a dashed line, '
          '- or -- for one without a head), '
          'title "text", key { with its entries, '
          "or child under anchor. Imports and code are not supported.")


def _syntax(span: Span, message: str, fix: str = "") -> _LineError:
    return _LineError(_parse_error(Code.SYNTAX, span, message, fix or _FORMS))


def _is_control(char: str) -> bool:
    return unicodedata.category(char) == "Cc"


def _joined(left: _Token, right: _Token) -> bool:
    """True when no space separates two tokens that are neighbours."""
    return left.span.end_column == right.span.column


def _hyphenated(tokens: list[_Token], at: int, tail: str = "") -> _LineError:
    """The error for a name written with a hyphen, the token ``at``. The fix
    spells the whole name with _, up to a space or an arrow with a head;
    ``tail`` is what follows the last token."""
    def named(token: _Token) -> bool:
        return token.type in (_ID, _STYLE) or token.type == _ARROW and token.value in _HEADLESS

    start = end = at
    while start and named(tokens[start - 1]) and _joined(tokens[start - 1], tokens[start]):
        start -= 1
    while end + 1 < len(tokens) and named(tokens[end + 1]) and _joined(tokens[end], tokens[end + 1]):
        end += 1
    words = [token.value for token in tokens[start:end + 1] if token.type != _ARROW]
    name = "_".join([*words, tail] if tail else words)
    return _syntax(tokens[at].span, "An ID, kind or style name cannot contain a hyphen.",
                   f"Write {name} instead. A line between two elements is written a - b \"label\".")


def _uneven_line(tokens: list[_Token]) -> int | None:
    """The place of the line in ``a -b`` and ``a- b``: a hyphen inside a name
    has no space on either side."""
    form = [token.type for token in tokens]
    if (form[:3] == [_ID, _ARROW, _ID] and _EQ not in form and _LBRACE not in form
            and _joined(tokens[0], tokens[1]) != _joined(tokens[1], tokens[2])):
        return 1
    return None


def _check_hyphens(tokens: list[_Token], line_at: int | None) -> None:
    """Raise _LineError for a ``-`` or ``--`` that was meant as part of a name:
    it touches one, and is not the line expected at ``line_at``."""
    for at, token in enumerate(tokens):
        if token.type != _ARROW or token.value not in _HEADLESS or at == line_at:
            continue
        around = [other for other in (at - 1, at + 1) if 0 <= other < len(tokens)
                  and tokens[other].type in (_ID, _STYLE)]
        if any(_joined(tokens[min(at, other)], tokens[max(at, other)]) for other in around):
            raise _hyphenated(tokens, at)


def _tokenize(line: str, number: int, source: str, tokens: list[_Token]) -> None:
    """Append the tokens of ``line``. Raises _LineError at the first that is
    malformed; the ones before it stay in ``tokens``."""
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
        elif c == "-" and (arrow := _arrow_at(line, i)) is not None:
            tokens.append(_Token(_ARROW, arrow, line_span(source, number, i, i + len(arrow))))
            i += len(arrow)
        elif c == ">" and tokens and tokens[-1].type == _ARROW and tokens[-1].value in _HEADLESS:
            raise _syntax(tokens[-1].span, "An arrow is written without a space.",
                          f"Write {tokens[-1].value}> as one word.")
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
            if (len(tokens) > 1 and tokens[-1].value in _HEADLESS and tokens[-1].type == _ARROW
                    and tokens[-1].span.end_column == i + 1 and tokens[-2].type in (_ID, _STYLE)
                    and _joined(tokens[-2], tokens[-1])):
                raise _hyphenated(tokens, len(tokens) - 1, line[i:identifier_end(line, i)])
            raise _syntax(line_span(source, number, i, i + 1),
                          "An ID starts with a letter or underscore.",
                          "Rename the ID so it begins with A-Z, a-z or _.")
        else:
            raise _syntax(line_span(source, number, i, i + 1),
                          f"Unexpected character {c!r}.",
                          "Remove it; only IDs, strings, =, ->, -->, -, --, { and } "
                          "are allowed.")


def _arrow_at(line: str, start: int) -> str | None:
    """The arrow or line at ``line[start]``, a hyphen. None when the hyphens
    there are too many, or follow another arrow without a space."""
    end = start
    while line.startswith("-", end):
        end += 1
    end += line.startswith(">", end)
    if line[max(0, start - 1):start] in ("-", ">"):
        return None
    return line[start:end] if line[start:end] in _ARROWS else None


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

    def result(self) -> _Token | None:
        """An optional ``returns "text"``, giving the string. Without one
        after it, ``returns`` is an ordinary name."""
        found = self.tokens[self.i:self.i + 2]
        if [t.type for t in found] != [_ID, _STR] or found[0].value != _RETURNS:
            return None
        self.i += 2
        return found[1]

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


_ONE_RESULT = ("A message takes one result.", "Keep one returns \"text\" after the label.")
_LATE_RESULT = ("Put the result straight after the label.",
                'Write a -> b "label" returns "result", then any kind, via and @style.')


def _message(cur: _Cursor, span: Span) -> _MessageStmt:
    source = cur.ident("a source ID")
    arrow = cur.take(_ARROW, "->")
    target = cur.ident("a target ID")
    label = cur.take(_STR, "a quoted label")
    result = cur.result()
    if cur.is_(_STR):
        raise (_syntax(cur.peek().span, "A relationship takes one label.",
                       "Remove the extra string or join it to the label.") if result is None else
               _syntax(cur.peek().span, *_ONE_RESULT))

    def no_result_here() -> None:
        token = cur.peek()
        if cur.result() is not None:
            raise _syntax(token.span, *(_LATE_RESULT if result is None else _ONE_RESULT))

    no_result_here()
    kind = via = None
    token = cur.peek()
    if token is not None and token.type == _ID and token.value != "via":
        kind = cur.ident("a message kind")
        no_result_here()
    if cur.keyword("via"):
        via = cur.ident("a transit ID")
        no_result_here()
    style = cur.style()
    no_result_here()
    if style is not None and cur.is_(_ID):
        raise _syntax(cur.peek().span, f"Write kind and via before @{style.value}.",
                      f"Move @{style.value} to the end of the statement.")
    cur.end()
    return _MessageStmt(source, target, label.text, kind, via, span, style,
                        arrow.value in _DASHED, result.text if result else None,
                        arrow.value in _HEADLESS)


def _statement(tokens: list[_Token]) -> Statement:
    span = _join(tokens[0].span, tokens[-1].span)
    cur = _Cursor(tokens, span)
    first = tokens[0]
    second = tokens[1] if len(tokens) > 1 else None
    form = [token.type for token in tokens]
    labelled = form[:4] == [_ID, _ARROW, _ID, _STR] and _LBRACE not in form
    _check_hyphens(tokens, 1 if labelled else _uneven_line(tokens))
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


# ---------------------------------------------------------------------------
# The key
# ---------------------------------------------------------------------------

_KEY_FORMS = ('Write -> [kind] [@style] "label" for a line (or start it with -->, - or --), '
              'kind [@style] "label" for a shape, "text" for a note or "term" "meaning" '
              'for a term.')
_KEY_GROUP = 'Write "Heading" { alone on its line (or "Heading" down {), then one entry per line, then }.'
_KEY_OPENER = "Write key { alone on its line, then one entry per line, then }."


def _opens_key(tokens: list[_Token]) -> bool:
    """True for ``key {`` and for a malformed attempt at it. ``key`` as an ID
    or as a frame's kind is not one."""
    if len(tokens) < 2 or (tokens[0].type, tokens[0].value) != (_ID, "key"):
        return False
    second = tokens[1]
    return (second.type not in (_STR, _EQ, _ARROW) and second.value != "under"
            and any(token.type == _LBRACE for token in tokens))


def _check_opener(tokens: list[_Token]) -> None:
    """Raise _LineError when more than ``key {`` stands on its line."""
    if tokens[1].type != _LBRACE:
        raise _syntax(tokens[1].span, "A key takes no name, direction or style.", _KEY_OPENER)
    if len(tokens) > 2:
        raise _syntax(tokens[2].span, "Expected the end of the line after key {.", _KEY_OPENER)


class _KeyReader:
    """The lines of one key. ``errors`` are kept apart from the document's:
    when the closing ``}`` is missing, the lines after it were never entries
    and only the open brace is reported, or a group opened inside another,
    which shows where a ``}`` may be missing. A line that is not ``whole`` ended at
    a malformed token, already reported: only its braces count."""

    def __init__(self, tokens: list[_Token]):
        self.span = _join(tokens[0].span, tokens[-1].span)
        self.open_span = next(token.span for token in tokens if token.type == _LBRACE)
        ends = [token.span for token in tokens if token.type == _RBRACE]
        unclosed = sum(token.type == _LBRACE for token in tokens) - len(ends)
        self.close_span: Span | None = ends[-1] if unclosed <= 0 else None
        self.entries: list[_KeyEntry] = []
        self.groups: list[KeyGroup] = []
        self.group: KeyGroup | None = None  # the open one; its ``stop`` is not known yet
        self.nested: Diagnostic | None = None
        self.errors: list[Diagnostic] = []
        self.depth = max(0, unclosed - 1)  # open braces of a misplaced block

    def read(self, tokens: list[_Token], whole: bool) -> None:
        """Take one line. Raises _LineError."""
        first = tokens[0]
        blocks = any(token.type == _LBRACE for token in tokens)
        opens = blocks and tokens[-1].type != _RBRACE
        ends = [token for token in tokens if token.type == _RBRACE]
        closes = bool(ends) and (ends[0] is first or not blocks)
        if self.depth:
            self.depth += opens - closes
        elif closes:
            what = self._close(ends)
            if whole and ends[0] is not first:
                raise _syntax(ends[0].span, f"The closing }} of a {what} goes on its own line.",
                              "Move it to the next line.")
            if whole:
                cur = _Cursor(tokens, first.span)
                cur.take(_RBRACE, "}")
                cur.end()
        elif blocks and first.type == _STR and self.group is None:
            self._open(tokens, opens, whole)
        elif blocks:
            self.depth += opens
            if not whole:
                return
            span = _join(first.span, tokens[-1].span)
            if first.type != _STR:
                raise _syntax(span, "A key holds entries only.",
                              'To group entries, write "Heading" { without a kind. Move any other block '
                              "outside the key, or close the key with } before it.")
            error = _LineError(_parse_error(
                Code.SYNTAX, span, "A group of the key cannot hold another group.",
                "Close the first group with } on its own line before this one.",
                (Related(self.group.span, "first group"),)))
            self.nested = self.nested or error.diagnostic
            raise error
        elif whole:
            self.entries.append(_key_entry(tokens))

    def _open(self, tokens: list[_Token], opens: bool, whole: bool) -> None:
        """Take the opening line of a group. A malformed one that leaves its
        brace open opens it too, so that the braces stay paired."""
        span = _join(tokens[0].span, tokens[-1].span)
        down = len(tokens) > 1 and (tokens[1].type, tokens[1].value) == (_ID, "down")
        if opens:
            at = len(self.entries)
            self.group = KeyGroup(tokens[0].text, Direction.DOWN if down else Direction.ACROSS, at, at, span)
        if not whole:
            return
        cur = _Cursor(tokens, span)
        cur.take(_STR, "a quoted heading")
        if not cur.keyword("across"):
            cur.keyword("down")
        token = cur.peek()
        if token.type == _STR:
            raise _syntax(token.span, "A group of the key takes one heading.",
                          "Remove the extra string or join it to the heading.")
        if token.type == _STYLE:
            raise _syntax(token.span, "A group of the key takes no style.", "Remove the style.")
        if token.type != _LBRACE:
            raise _syntax(token.span, "Expected across, down or { after the heading.", _KEY_GROUP)
        cur.take(_LBRACE, "{")
        if cur.peek() is not None:
            raise _syntax(cur.peek().span, "Expected the end of the line after {.", _KEY_GROUP)

    def _close(self, ends: list[_Token]) -> str:
        """Close the open group, or the key when there is none. A second }
        on the line closes the key as well. Returns what the first closed."""
        what = "key" if self.group is None else "group"
        if self.group is not None:
            self.groups.append(replace(self.group, stop=len(self.entries)))
            self.group, ends = None, ends[1:]
        if ends:
            self.close_span = ends[0].span
        return what

    def unclosed(self) -> Diagnostic:
        """The error for a key whose } is missing."""
        grouped = self.groups or self.group is not None
        return self.nested or _parse_error(
            Code.SYNTAX, self.open_span, "Unmatched opening brace.",
            "Close the key with } on its own line" + (", after the } of its last group." if grouped else "."))

    def block(self) -> _KeyBlock:
        return _KeyBlock(self.span, self.open_span, self.close_span, tuple(self.entries),
                         tuple(self.groups))


def _key_entry(tokens: list[_Token]) -> _KeyEntry:
    span = _join(tokens[0].span, tokens[-1].span)
    cur = _Cursor(tokens, span)
    first = tokens[0]
    _check_hyphens(tokens, 0 if first.type == _ARROW else _uneven_line(tokens))
    if first.type == _ID and len(tokens) > 1 and tokens[1].type == _ARROW:
        raise _syntax(first.span, "A key entry names no elements.",
                      f'Write only the arrow, its kind and style: {tokens[1].value} "label".')
    if first.type == _ID and len(tokens) > 1 and tokens[1].type == _EQ:
        raise _syntax(first.span, "A key entry names no elements.",
                      'Declare elements outside the key; write kind "label" here.')
    if first.type == _STR:
        return _text_entry(cur, span)
    if first.type == _STYLE and len(tokens) > 1 and tokens[1].type == _STR:
        raise _syntax(first.span, *_PLAIN_TEXT)
    arrow = kind = None
    if first.type == _ARROW:
        arrow = cur.take(_ARROW, "an arrow")
    elif first.type != _ID:
        raise _syntax(first.span, "A key entry starts with an arrow, a kind or a quoted text.", _KEY_FORMS)
    if cur.is_(_ID):
        kind = cur.ident("a kind")
    style = cur.style()
    token = cur.peek()
    if token is None:
        raise _syntax(span, "A key entry needs a quoted label.", _KEY_FORMS)
    if token.type == _ID and style is not None and kind is None:
        raise _syntax(token.span, f"Write the kind before @{style.value}.", _KEY_FORMS)
    if token.type != _STR:
        raise _syntax(token.span, "Expected a quoted label.", _KEY_FORMS)
    label = cur.take(_STR, "a quoted label")
    token = cur.peek()
    if token is not None and token.type == _STR:
        raise _syntax(token.span, "A key entry takes one label.",
                      "Remove the extra string or join it to the label.")
    if token is not None and token.type == _STYLE:
        raise _syntax(token.span, f"Put @{token.value} before the label.",
                      f'Write @{token.value} "label".')
    if token is not None and token.type == _ID:
        raise _syntax(token.span, "Write the kind before the label.",
                      f'Write {token.value} "label", with any arrow first.')
    cur.end()
    return _KeyEntry(label.text, span, arrow, kind, style)


_PLAIN_TEXT = ("A note or a term takes no style.",
               "Remove the style, or write an arrow or a kind before it to show a sample.")


def _text_entry(cur: _Cursor, span: Span) -> _KeyEntry:
    """``"note"`` or ``"term" "meaning"``."""
    texts = [cur.take(_STR, "a quoted text").text]
    if cur.is_(_STR):
        texts.append(cur.take(_STR, "a quoted meaning").text)
    token = cur.peek()
    if token is None:
        return _KeyEntry(texts[-1], span, term=texts[0] if len(texts) > 1 else None)
    if token.type == _STR:
        raise _syntax(token.span, "A key entry takes at most two texts, a term and its meaning.",
                      "Remove the extra string or join it to the meaning.")
    if token.type == _STYLE:
        raise _syntax(token.span, *_PLAIN_TEXT)
    if token.type == _ID and token.value in ("across", "down"):
        raise _syntax(token.span, f"Expected {{ after {token.value}.",
                      f'Write "Heading" {token.value} {{ to open a group.')
    if token.type == _ID:
        raise _syntax(token.span, "Write the kind before the label.",
                      f'Write {token.value} "label", with any arrow first.')
    if token.type == _ARROW:
        raise _syntax(token.span, "Write the arrow before the label.", f'Write {token.value} "label".')
    raise _syntax(token.span, "Expected the end of the entry.", _KEY_FORMS)


def parse(text: str, source: str) -> Document:
    """Parse UTF-8 source text (LF or CRLF). Raises DiagramError."""
    errors: list[Diagnostic] = []
    parsed: list[Statement] = []
    reader: _KeyReader | None = None  # the key being read
    for number, line in enumerate(text.split("\n"), start=1):
        line = line.removesuffix("\r")
        tokens: list[_Token] = []
        whole = True
        try:
            _tokenize(line, number, source, tokens)
        except _LineError as error:  # an error whatever the line was meant to be
            errors.append(error.diagnostic)
            whole = False
        if not tokens:
            continue
        inside = reader
        try:
            if reader is not None:
                reader.read(tokens, whole)
            elif _opens_key(tokens):
                reader = _KeyReader(tokens)
                if whole:
                    _check_opener(tokens)
            elif whole:
                parsed.append(_statement(tokens))
        except _LineError as error:
            (errors if inside is None else inside.errors).append(error.diagnostic)
        if reader is not None and reader.close_span is not None:
            errors += reader.errors
            parsed.append(reader.block())
            reader = None
    if reader is not None:
        errors.append(reader.unclosed())
    if errors:
        raise DiagramError(errors)

    root = _Block(None, None, Direction.DOWN, None, None)
    stack = [root]
    messages: list[_MessageStmt] = []
    placements: list[_PlacementStmt] = []
    title: _TitleStmt | None = None
    key: _KeyBlock | None = None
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
        elif isinstance(item, _KeyBlock):
            if len(stack) > 1:
                errors.append(_parse_error(Code.SYNTAX, item.span,
                                           "A key must be at root level.",
                                           "Move it outside every frame."))
            elif key is not None:
                errors.append(_parse_error(Code.SYNTAX, item.span,
                                           "A diagram has one key.",
                                           "Move these entries into the first key.",
                                           (Related(key.span, "first key"),)))
            else:
                key = item
                for group in item.groups:
                    if group.start == group.stop:
                        errors.append(_parse_error(Code.SYNTAX, group.span,
                                                   "A group must contain an entry.",
                                                   f"Add an entry or remove the group. {_KEY_FORMS}"))
                if not item.entries and not item.groups:
                    errors.append(_parse_error(Code.SYNTAX, item.span,
                                               "A key must contain an entry.",
                                               f"Add an entry or remove the key. {_KEY_FORMS}"))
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
    band, what = (title, "title") if title is not None else (key, "key")
    if band is not None and not (root.children or messages or placements):
        errors.append(_parse_error(Code.SYNTAX, band.span,
                                   f"The diagram has a {what} but no elements.",
                                   "Declare an element."))
    if errors:
        raise DiagramError(errors)
    return Document(source, root, tuple(messages), tuple(placements), title, key)
