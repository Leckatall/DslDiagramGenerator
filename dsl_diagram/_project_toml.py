"""Reading and validating the closed TOML project (spec G, K).

``load_config`` returns a ``ProjectConfig`` with best-effort source spans for
the keys and values on lines the scanner recognises (table headers and bare
keys; quoted keys are not located), so later stages can cite the setting
behind a problem.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from ._diagnostics import line_span
from ._lexical import is_identifier
from .model import (
    Code,
    Diagnostic,
    DiagramError,
    Palette,
    ProjectConfig,
    Related,
    Span,
    Stage,
)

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


def _config_error(span: Span | None, message: str, fix: str,
                  related: tuple[Related, ...] = (),
                  option: str | None = None) -> Diagnostic:
    return Diagnostic(code=Code.CONFIG, message=message, stage=Stage.CONFIG, span=span,
                      related=related, fix=fix, option=option)


def _scan_toml(text: str, source: str, errors: list[Diagnostic]):
    """Locate keys and values by dotted name, best effort: only table headers
    and bare keys are recognised. Report duplicate keys."""
    keys: dict[str, Span] = {}
    values: dict[str, Span] = {}
    table = ""
    for number, line in enumerate(text.split("\n"), start=1):
        line = line.rstrip("\r")
        header = _HEADER.match(line)
        if header:
            table = header.group(1)
            name = table
            span = line_span(source, number, header.start(1), header.end(1))
        else:
            match = _KEYLINE.match(line)
            if not match:
                continue
            name = f"{table}.{match.group(2)}" if table else match.group(2)
            span = line_span(source, number, len(match.group(1)), len(line.rstrip()))
            start = match.end()
            rest = line[start:]
            if rest.startswith('"'):
                close = rest.find('"', 1)
                end = start + close if close > 0 else len(line)
                values[name] = line_span(source, number, start + 1, end)
            else:
                value = rest.split("#", 1)[0].rstrip()
                values[name] = line_span(source, number, start, start + len(value))
        if name in keys:
            errors.append(_config_error(Span(source, number, 1, number, span.end_column),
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
        raise DiagramError(_config_error(None,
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
        raise DiagramError(_config_error(Span(source, line, column, line, column + 1),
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
        errors.append(_config_error(where(name), message, fix))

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
                if not is_identifier(alias):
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
