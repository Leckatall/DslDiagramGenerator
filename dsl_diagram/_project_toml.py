"""Reading and validating the closed TOML project (spec G, K).

``load_config`` returns a ``ProjectConfig`` with best-effort source spans for
the keys and values on lines the scanner recognises (table headers and bare
keys; quoted keys are not located), so later stages can cite the setting
behind a problem.
"""

from __future__ import annotations

import difflib
import re
import tomllib
import unicodedata
from collections.abc import Callable, Iterable
from pathlib import Path

from ._diagnostics import line_span
from ._lexical import is_identifier
from ._style import (
    CANVAS_KEYS,
    DEFAULT_FONT,
    MODES,
    PROPERTIES,
    TITLE_KEYS,
    TITLE_PROPERTIES,
    ColourMode,
    ContrastCheck,
    Domain,
    FontDelivery,
    FontFamily,
    Property,
    StyleBlock,
    StyleRule,
    StyleValueError,
    Theme,
    is_transparent,
    keys_for,
    parse_colour,
    parse_value,
)
from .model import (
    Code,
    Diagnostic,
    DiagramError,
    Palette,
    ProjectConfig,
    Related,
    Role,
    Span,
    Stage,
)

_INT_KEYS = ("width", "title_px", "label_px", "wrap_px")
_STR_KEYS = ("font", "regular", "bold")
_SCALARS = ("width", "font", "regular", "bold",
            "title_px", "label_px", "wrap_px")
_PALETTE = ("paper", "fill", "ink", "line")
_TABLES = ("kinds", "light", "dark")
_OPTIONAL = ("numbered", "mode", "font_delivery", "font_license",
             "contrast_check", "canvas", "title", "fonts", "role_styles", "kind_styles", "styles")
_CHOICES = (("mode", ColourMode), ("font_delivery", FontDelivery),
            ("contrast_check", ContrastCheck))
_FONT_TABLE = ("family", "regular", "bold", "license")
_ROLE_NAMES = tuple(role.value for role in Role)
_COLOUR = re.compile(r"#[0-9A-Fa-f]{6}\Z")
_HEADER = re.compile(r"\s*\[\s*([A-Za-z0-9_.\-]+)\s*\]")
_KEYLINE = re.compile(r"(\s*)([A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*)\s*=\s*")
_TOML_AT = re.compile(r"at line (\d+), column (\d+)")


def _control(value: str) -> str | None:
    """The first control character in ``value``, if any."""
    return next((c for c in value if unicodedata.category(c) == "Cc"), None)


def _control_message(dotted: str, char: str) -> tuple[str, str]:
    return (f"'{dotted}' contains control character U+{ord(char):04X}.",
            "Remove it; font names and paths are plain text.")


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
        if key not in _SCALARS and key not in _TABLES and key not in _OPTIONAL:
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
        elif key in data and (char := _control(value)) is not None:
            errors.append(_config_error(values.get(key) or where(key),
                                        *_control_message(key, char)))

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

    base = path.parent
    theme = _ThemeLoader(data, keys, values, where, errors, base)
    if errors:
        raise DiagramError(errors)
    return ProjectConfig(
        path=path,
        width=data["width"],
        numbered=data.get("numbered", False),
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
        mode=theme.choices.get("mode", ColourMode.AUTO),
        font_delivery=theme.choices.get("font_delivery"),
        contrast_check=theme.choices.get("contrast_check", ContrastCheck.WARN),
        fonts=theme.fonts,
        theme=theme.theme,
    )


def _suggest(key: str, candidates: Iterable[str]) -> str:
    close = difflib.get_close_matches(key, sorted(candidates), n=1)
    return f"; did you mean '{close[0]}'?" if close else "."


class _ThemeLoader:
    """Validate the optional theming keys and tables (C1, C6) against
    ``PROPERTIES``. Registry-dependent checks run in resolution."""

    def __init__(self, data: dict, keys: dict[str, Span], values: dict[str, Span],
                 where: Callable[[str], Span], errors: list[Diagnostic], base: Path):
        self.data, self.values, self.where, self.errors = data, values, where, errors
        self.keys = keys
        self.base = base
        self.choices: dict[str, object] = {}
        for key, enum in _CHOICES:
            if key in data:
                try:
                    self.choices[key] = enum(data[key])
                except (ValueError, TypeError):
                    allowed = ", ".join(f'"{m.value}"' for m in enum)
                    self.value_error(key, f"'{key}' must be one of {allowed}, "
                                          f"got {data[key]!r}.", f"Set {key} to {allowed}.")
        self.fonts = self.load_fonts()
        self.theme = Theme(
            canvas=self.canvas(),
            roles=self.roles(),
            kinds=self.rules("kind_styles", self.kind_alias),
            styles=self.rules("styles", self.style_name),
            title=self.title(),
        )

    # -- reporting -----------------------------------------------------------

    def key_error(self, dotted: str, message: str, fix: str) -> None:
        self.errors.append(_config_error(self.where(dotted), message, fix))

    def value_error(self, dotted: str, message: str, fix: str) -> None:
        span = self.values.get(dotted) or self.where(dotted)
        self.errors.append(_config_error(span, message, fix))

    def table(self, dotted: str, value: object) -> dict | None:
        if isinstance(value, dict):
            return value
        self.key_error(dotted, f"'{dotted}' must be a table.", f"Write [{dotted}] as a table.")
        return None

    # -- fonts ---------------------------------------------------------------

    def text_value(self, dotted: str, value: object, what: str) -> str | None:
        """A nonblank string without control characters, else None (reported)."""
        if not isinstance(value, str) or not value.strip():
            self.value_error(dotted, f"'{dotted}' must be a nonblank string.", f"Quote {what}.")
            return None
        char = _control(value)
        if char is not None:
            self.value_error(dotted, *_control_message(dotted, char))
            return None
        return value

    def load_fonts(self) -> dict[str, FontFamily]:
        data = self.data
        licence = None
        if "font_license" in data:
            value = self.text_value("font_license", data["font_license"], "a licence path")
            licence = self.base / value if value else None
        fonts: dict[str, FontFamily] = {}
        # Top-level font, regular and bold are reported by load_config; only
        # well-formed values become paths (Path.resolve rejects NUL).
        if all(isinstance(data.get(key), str) and data[key].strip()
               and _control(data[key]) is None for key in ("font", "regular", "bold")):
            fonts[DEFAULT_FONT] = FontFamily(DEFAULT_FONT, data["font"],
                                             self.base / data["regular"],
                                             self.base / data["bold"], licence)
        table = self.table("fonts", data["fonts"]) if "fonts" in data else None
        for key, entry in (table or {}).items():
            dotted = f"fonts.{key}"
            if key == DEFAULT_FONT:
                self.key_error(dotted, "[fonts.default] is reserved for the top-level "
                               "font, regular and bold.",
                               "Set the default family with font, regular and bold, or "
                               "choose another key.")
                continue
            if not is_identifier(key):
                self.key_error(dotted, f"Font key '{key}' is not a valid DSL ID.",
                               "Use letters, digits and underscores, not a reserved word.")
                continue
            entry = self.table(dotted, entry)
            if entry is None:
                continue
            for name in entry:
                if name not in _FONT_TABLE:
                    self.key_error(f"{dotted}.{name}", f"Unknown font key '{name}' in "
                                   f"[{dotted}]{_suggest(name, _FONT_TABLE)}",
                                   "Use family, regular, bold and an optional license.")
            found = {}
            for name in _FONT_TABLE:
                if name not in entry:
                    if name != "license":
                        self.key_error(dotted, f"[{dotted}] lacks '{name}'.", f"Add {name}.")
                    continue
                found[name] = self.text_value(f"{dotted}.{name}", entry[name], name)
            family = found.get("family")
            if None in (family, found.get("regular"), found.get("bold")) \
                    or ("license" in entry and found.get("license") is None):
                continue
            fonts[key] = FontFamily(key, family, self.base / found["regular"],
                                    self.base / found["bold"],
                                    self.base / found["license"] if "license" in found else None)
        self.check_families(fonts)
        return fonts

    def check_families(self, fonts: dict[str, FontFamily]) -> None:
        files: dict[str, tuple[str, tuple[Path, Path]]] = {}
        for key, family in fonts.items():
            pair = (family.regular.resolve(), family.bold.resolve())
            name = family.family.casefold()
            if name not in files:
                files[name] = (key, pair)
            elif files[name][1] != pair:
                first = files[name][0]
                where = "font" if first == DEFAULT_FONT else f"fonts.{first}.family"
                self.errors.append(_config_error(
                    self.values.get(f"fonts.{key}.family") or self.where(f"fonts.{key}"),
                    f"Family '{family.family}' is already registered with other files "
                    f"(by '{first}').",
                    "Register each family once, or give these faces another family name.",
                    (Related(self.values.get(where) or self.where(where),
                             "first registration"),)))

    # -- style blocks --------------------------------------------------------

    def canvas(self) -> StyleBlock | None:
        if "canvas" not in self.data:
            return None
        table = self.table("canvas", self.data["canvas"])
        if table is None:
            return None
        shared: dict[str, str] = {}
        modes: dict[ColourMode, dict[str, str]] = {mode: {} for mode in MODES}
        for key, value in table.items():
            if key in ("light", "dark"):
                sub = self.table(f"canvas.{key}", value)
                for name, colour in (sub or {}).items():
                    self.canvas_value(f"canvas.{key}.{name}", name, colour,
                                      modes[ColourMode(key)])
            else:
                self.canvas_value(f"canvas.{key}", key, value, shared)
        for mode in MODES:
            background = modes[mode].get("background", shared.get("background", "paper"))
            if is_transparent(background) and "surface" not in modes[mode] \
                    and "surface" not in shared:
                dotted = ("canvas." + (f"{mode.value}." if "background" in modes[mode]
                                       else "") + "background")
                self.value_error(dotted, "A transparent canvas background needs a "
                                 "surface colour.",
                                 'Add surface = "#RRGGBB" under [canvas]: the colour '
                                 "behind the figure.")
        return StyleBlock("canvas", shared, modes[ColourMode.LIGHT], modes[ColourMode.DARK])

    def canvas_value(self, dotted: str, key: str, value: object, into: dict) -> None:
        if key not in CANVAS_KEYS:
            self.key_error(dotted, f"Unknown canvas key '{key}'{_suggest(key, CANVAS_KEYS)}",
                           "Use background and surface.")
            return
        try:
            colour = parse_colour(dotted, value, allow_canvas=False)
        except StyleValueError as error:
            self.value_error(dotted, error.message, error.fix)
            return
        if key == "surface" and is_transparent(colour):
            self.value_error(dotted, f"'{dotted}' must be an opaque colour.",
                             "Write #RRGGBB, #RRGGBBff or a palette token.")
            return
        into[key] = colour

    def title(self) -> StyleBlock | None:
        table = self.table("title", self.data["title"]) if "title" in self.data else None
        if table is None:
            return None
        shared: dict[str, object] = {}
        modes: dict[ColourMode, dict[str, object]] = {mode: {} for mode in MODES}
        for key, value in table.items():
            if key in ("light", "dark"):
                sub = self.table(f"title.{key}", value)
                for name, item in (sub or {}).items():
                    self.title_value(f"title.{key}.{name}", name, item, modes[ColourMode(key)],
                                     by_mode=True)
            else:
                self.title_value(f"title.{key}", key, value, shared)
        return StyleBlock("title", shared, modes[ColourMode.LIGHT], modes[ColourMode.DARK])

    def title_value(self, dotted: str, key: str, value: object, into: dict,
                    by_mode: bool = False) -> None:
        prop = TITLE_PROPERTIES.get(key)
        if prop is None:
            self.key_error(dotted, f"Unknown title key '{key}'{_suggest(key, TITLE_KEYS)}",
                           "Use size, colour and font.")
        elif by_mode and prop.geometric:
            self.key_error(dotted, f"'{key}' changes geometry and cannot differ by mode; "
                           "move it to [title].",
                           "Light and dark share one geometry; only colours may differ.")
        else:
            parsed = self.parse_as(prop, dotted, value)
            if parsed is not None:
                into[key] = parsed

    def roles(self) -> dict[Role, StyleBlock]:
        table = self.table("role_styles", self.data["role_styles"]) \
            if "role_styles" in self.data else None
        roles: dict[Role, StyleBlock] = {}
        for name, entry in (table or {}).items():
            dotted = f"role_styles.{name}"
            if name not in _ROLE_NAMES:
                self.key_error(dotted, f"Unknown role '{name}' in [role_styles]"
                               f"{_suggest(name, _ROLE_NAMES)}",
                               "Use node, transit, container or message.")
                continue
            entry = self.table(dotted, entry)
            if entry is not None:
                roles[Role(name)] = self.block(dotted, entry, Role(name))[0]
        return roles

    def kind_alias(self, alias: str, dotted: str) -> bool:
        kinds = self.data.get("kinds")
        if isinstance(kinds, dict) and alias in kinds:
            return True
        self.key_error(dotted, f"'{alias}' is not a kind alias; style an alias from "
                       "[kinds] instead.", "Map the alias under [kinds] or correct the name.")
        return False

    def style_name(self, name: str, dotted: str) -> bool:
        if is_identifier(name):
            return True
        self.key_error(dotted, f"Style name '{name}' is not a valid DSL ID.",
                       "Use letters, digits and underscores, not a reserved word.")
        return False

    def rules(self, section: str, check: Callable[[str, str], bool]) -> dict[str, StyleRule]:
        table = self.table(section, self.data[section]) if section in self.data else None
        rules: dict[str, StyleRule] = {}
        for name, entry in (table or {}).items():
            dotted = f"{section}.{name}"
            if not check(name, dotted):
                continue
            entry = self.table(dotted, entry)
            if entry is None:
                continue
            own, rest = self.block(dotted, entry, None, ("descendants",))
            descendants, by_role = None, {}
            if "descendants" in rest:
                inner = self.table(f"{dotted}.descendants", rest["descendants"])
                if inner is not None:
                    block, roles = self.block(f"{dotted}.descendants", inner, None,
                                              _ROLE_NAMES)
                    descendants = block if block.keys() else None
                    for role_name, sub in roles.items():
                        role_dotted = f"{dotted}.descendants.{role_name}"
                        sub = self.table(role_dotted, sub)
                        if sub is not None:
                            by_role[Role(role_name)] = self.block(role_dotted, sub,
                                                                  Role(role_name))[0]
            rules[name] = StyleRule(own, descendants, by_role)
        return rules

    def block(self, table: str, data: dict, role: Role | None,
              nested: tuple[str, ...] = ()) -> tuple[StyleBlock, dict[str, object]]:
        """Validate one style table. Returns the block and the raw nested
        subtables named in ``nested``."""
        applicable = keys_for(role) if role is not None else frozenset(PROPERTIES)
        shared: dict[str, object] = {}
        modes: dict[ColourMode, dict[str, object]] = {mode: {} for mode in MODES}
        rest: dict[str, object] = {}
        for key, value in data.items():
            dotted = f"{table}.{key}"
            if key in ("light", "dark"):
                sub = self.table(dotted, value)
                for name, item in (sub or {}).items():
                    self.mode_value(table, key, name, item, role, modes[ColourMode(key)])
            elif key in nested:
                rest[key] = value
            elif key == "descendants":
                self.key_error(dotted, f"[{dotted}]: role defaults and descendant blocks "
                               "have no descendants.",
                               "Put descendant defaults in [styles.<name>.descendants] or "
                               "under a container kind.")
            elif key not in PROPERTIES:
                self.key_error(dotted, f"Unknown style key '{key}' in [{table}]"
                               f"{_suggest(key, applicable)}",
                               "Use a key from the style property table.")
            elif key not in applicable:
                self.key_error(dotted, f"'{key}' does not apply to {role.value}s.",
                               f"Remove it from [{table}].")
            else:
                parsed = self.parse(dotted, key, value, role)
                if parsed is not None:
                    shared[key] = parsed
        return StyleBlock(table, shared, modes[ColourMode.LIGHT],
                          modes[ColourMode.DARK]), rest

    def mode_value(self, table: str, mode: str, key: str, value: object,
                   role: Role | None, into: dict) -> None:
        dotted = f"{table}.{mode}.{key}"
        prop = PROPERTIES.get(key)
        if prop is None:
            self.key_error(dotted, f"Unknown style key '{key}' in [{table}.{mode}]"
                           f"{_suggest(key, PROPERTIES)}",
                           "Mode tables hold colour keys only.")
        elif role is not None and role not in prop.roles:
            self.key_error(dotted, f"'{key}' does not apply to {role.value}s.",
                           f"Remove it from [{table}.{mode}].")
        elif prop.geometric:
            self.key_error(dotted, f"'{key}' changes geometry and cannot differ by mode; "
                           f"move it to [{table}].",
                           "Light and dark share one geometry; only colours may differ.")
        elif prop.domain is not Domain.COLOUR:
            self.key_error(dotted, f"'{key}' cannot differ by mode; move it to [{table}].",
                           "Mode tables hold colour keys only.")
        else:
            parsed = self.parse(dotted, key, value, role)
            if parsed is not None:
                into[key] = parsed

    def parse(self, dotted: str, key: str, value: object, role: Role | None) -> object:
        return self.parse_as(PROPERTIES[key], dotted, value, role)

    def parse_as(self, prop: Property, dotted: str, value: object,
                 role: Role | None = None) -> object:
        """The validated value of ``prop``, or None (reported)."""
        try:
            parsed = parse_value(prop, dotted, value, role)
        except StyleValueError as error:
            self.value_error(dotted, error.message, error.fix)
            return None
        if prop.domain is Domain.FONT and parsed not in self.fonts:
            self.value_error(dotted, f"Font '{parsed}' is not registered; add "
                             f"[fonts.{parsed}] or use 'default'.",
                             "Register the family under [fonts] or name a registered key.")
            return None
        return parsed
