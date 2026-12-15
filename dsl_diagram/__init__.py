"""Render the diagram DSL to accessible, self-contained SVG."""

from __future__ import annotations

import dataclasses
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .model import (
    Code,
    Diagnostic,
    DiagramError,
    ProjectConfig,
    RenderResult,
    Scene,
    Stage,
)

__all__ = ["Diagnostic", "DiagramError", "RenderResult", "Scene", "render"]
__version__ = "1.1.0.dev1"

DEFAULT_CONFIG = "diagram.toml"
DEFAULT_INSTANCE = "diagram"
ANONYMOUS = "<string>"

# Host option names used in diagnostics and advice. The CLI and the Sphinx
# directive call _pipeline with their own spellings.
LIBRARY_OPTIONS: Mapping[str, str] = {
    "alt": "alt",
    "config": "config",
    "providers": "providers",
    "width": "width",
    "wrap_px": "wrap_px",
    "numbered": "numbered",
    "instance": "instance",
    "mode": "mode",
    "scheme_attribute": "scheme_attribute",
    "scheme_light": "scheme_values",
    "scheme_dark": "scheme_values",
    "fonts": "fonts",
}

_MODES = ("auto", "light", "dark")
_DELIVERIES = ("name", "link", "embed")


@dataclass(frozen=True)
class _HostResult(RenderResult):
    """A RenderResult plus the font delivery plan, for hosts that insert
    ``@font-face`` later (Sphinx) or print its notes (CLI)."""

    delivery: Any = None


def render(
    text: str,
    *,
    source: str | None = None,
    config: str | os.PathLike[str] | None = None,
    providers: Sequence[str] = (),
    instance: str = DEFAULT_INSTANCE,
    alt: str | None = None,
    width: int | None = None,
    numbered: bool | None = None,
    wrap_px: int | None = None,
    mode: str | None = None,
    scheme_attribute: str | None = None,
    scheme_values: Mapping[str, Sequence[str]] | None = None,
    fonts: str | None = None,
    font_base: str | os.PathLike[str] | None = None,
) -> RenderResult:
    """Render one diagram body.

    ``source`` names the input for diagnostics and, when it names a file,
    locates ``diagram.toml`` beside it. An explicit ``config`` path is
    resolved from the working directory. ``width``, ``numbered`` and
    ``wrap_px`` override the project for this call only. ``mode`` (auto,
    light or dark) overrides the project's colour mode. ``scheme_attribute``
    and ``scheme_values`` (``{"light": [...], "dark": [...]}``) name the host
    attribute that forces a scheme on ``auto`` figures. ``fonts`` (name,
    link or embed) overrides the project's ``font_delivery``; ``link`` needs
    ``font_base``, the directory the SVG will be served from, and is the
    default when it is given. Nonfatal findings (contrast under
    ``contrast_check = "warn"``) are in ``diagnostics``. Raises DiagramError
    with diagnostics and no result.
    """
    result = _pipeline(
        text,
        source=source,
        config=config,
        providers=providers,
        instance=instance,
        alt=alt,
        width=width,
        numbered=numbered,
        wrap_px=wrap_px,
        options=LIBRARY_OPTIONS,
        mode=mode,
        scheme_attribute=scheme_attribute,
        scheme_values=scheme_values,
        fonts=fonts,
        font_base=font_base,
        font_default="link" if font_base is not None else "name",
    )
    return RenderResult(result.svg, result.geometry, result.diagnostics, result.dependencies)


def _host_error(code: Code, message: str, option: str, fix: str = "") -> Diagnostic:
    stage = Stage.CONFIG if code is Code.CONFIG else Stage.HOST
    return Diagnostic(code, message, stage, option=option, fix=fix)


def _check_host(
    *,
    alt: str | None,
    width: int | None,
    numbered: bool | None,
    instance: str,
    options: Mapping[str, str],
    wrap_px: int | None = None,
) -> None:
    problems = []
    if not isinstance(alt, str) or not alt.strip():
        problems.append(
            _host_error(
                Code.ALT,
                "Alternative text is required and must not be blank.",
                options["alt"],
                "Describe the flow the diagram shows.",
            )
        )
    for key, label, value in (("width", "Width", width), ("wrap_px", "Wrap width", wrap_px)):
        if value is not None and not _positive(value):
            problems.append(
                _host_error(
                    Code.OPTIONS,
                    f"{label} must be a positive integer, got {value!r}.",
                    options[key],
                )
            )
    if numbered is not None and not isinstance(numbered, bool):
        problems.append(
            _host_error(
                Code.OPTIONS,
                f"Numbering must be true or false, got {numbered!r}.",
                options["numbered"],
            )
        )
    if not isinstance(instance, str) or not instance:
        problems.append(
            _host_error(
                Code.OPTIONS, "The instance key must be a nonempty string.",
                options["instance"],
            )
        )
    if problems:
        raise DiagramError(problems)


def _check_theme_options(
    *,
    mode: object,
    scheme_attribute: object,
    scheme_values: object,
    fonts: object,
    options: Mapping[str, str],
):
    """Validate the C5/C6 host options and build the scheme hook (OPTIONS)."""
    from ._svg_style import DEFAULT_HOOK, SchemeHook, hook_problems

    problems = []
    if mode is not None and mode not in _MODES:
        problems.append(_host_error(Code.OPTIONS, f"Mode must be auto, light or dark, got {mode!r}.",
                                    options["mode"], "Use auto, light or dark."))
    if fonts is not None and fonts not in _DELIVERIES:
        problems.append(_host_error(
            Code.OPTIONS, f"Font delivery must be name, link or embed, got {fonts!r}.",
            options["fonts"], "Use name, link or embed."))
    hook = DEFAULT_HOOK
    values = scheme_values if scheme_values is not None else {}
    if not isinstance(values, Mapping) or set(values) - {"light", "dark"}:
        problems.append(_host_error(
            Code.OPTIONS, "Scheme values must map light and dark to lists of values.",
            options["scheme_light"]))
    else:
        def words(key: str) -> tuple:
            found = values.get(key, getattr(DEFAULT_HOOK, key))
            return (found,) if isinstance(found, str) else tuple(found)

        hook = SchemeHook(scheme_attribute if scheme_attribute is not None
                          else DEFAULT_HOOK.attribute, words("light"), words("dark"))
        option_for = {"attribute": options["scheme_attribute"],
                      "light": options["scheme_light"], "dark": options["scheme_dark"]}
        for field_name, message in hook_problems(hook):
            problems.append(_host_error(Code.OPTIONS, message, option_for[field_name]))
    if problems:
        raise DiagramError(problems)
    return hook


def _positive(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_anonymous(source: str | None) -> bool:
    return source is None or source == "-" or source.startswith("<")


def _find_config(
    config: str | os.PathLike[str] | None, source: str | None, option: str
) -> Path:
    if config is not None:
        path = Path(config)
        path = path if path.is_absolute() else Path.cwd() / path
    elif _is_anonymous(source):
        path = Path.cwd() / DEFAULT_CONFIG
    else:
        path = Path(source).parent / DEFAULT_CONFIG
        path = path if path.is_absolute() else Path.cwd() / path
    if not path.is_file():
        raise DiagramError(
            _host_error(
                Code.CONFIG,
                f"Project file not found: {path}",
                option,
                f"Create {path.name} or pass an explicit configuration path.",
            )
        )
    return path


def _load_project(path: Path, option: str) -> ProjectConfig:
    from . import language

    try:
        return language.load_config(path)
    except OSError as exc:
        raise DiagramError(
            _host_error(
                Code.CONFIG,
                f"Cannot read project file {path}: {exc.strerror or exc}",
                option,
            )
        ) from exc


def _apply_overrides(
    project: ProjectConfig,
    width: int | None,
    numbered: bool | None,
    options: Mapping[str, str],
    wrap_px: int | None = None,
) -> ProjectConfig:
    changes: dict = {"host_options": options}
    overrides = dict(project.overrides)
    for key, value in (("width", width), ("numbered", numbered), ("wrap_px", wrap_px)):
        if value is not None:
            changes[key] = value
            overrides[key] = options[key]
    return dataclasses.replace(project, overrides=overrides, **changes)


def _pipeline(
    text: str,
    *,
    source: str | None,
    config: str | os.PathLike[str] | None,
    providers: Sequence[str],
    instance: str,
    alt: str | None,
    width: int | None,
    numbered: bool | None,
    options: Mapping[str, str],
    wrap_px: int | None = None,
    mode: str | None = None,
    scheme_attribute: str | None = None,
    scheme_values: Mapping[str, Sequence[str]] | None = None,
    fonts: str | None = None,
    font_base: str | os.PathLike[str] | None = None,
    font_default: str = "name",
    defer_faces: bool = False,
) -> _HostResult:
    """The shared render for every host. ``font_default`` is the host's
    delivery when neither the option nor the project sets one; with
    ``defer_faces`` the SVG carries no ``@font-face`` block and the host
    inserts ``face_css(result.delivery, page_uri=...)`` itself (Sphinx)."""
    options = {**LIBRARY_OPTIONS, **options}
    _check_host(
        alt=alt, width=width, numbered=numbered, instance=instance, options=options,
        wrap_px=wrap_px,
    )
    hook = _check_theme_options(mode=mode, scheme_attribute=scheme_attribute,
                                scheme_values=scheme_values, fonts=fonts, options=options)
    names = (providers,) if isinstance(providers, str) else tuple(providers)
    path = _find_config(config, source, options["config"])
    try:
        project = _apply_overrides(
            _load_project(path, options["config"]), width, numbered, options, wrap_px
        )
    except DiagramError as error:
        error.dependencies = (path,)
        raise
    try:
        return _render_project(text, source, project, names, instance, alt, options, hook,
                               mode, fonts, font_base, font_default, defer_faces)
    except DiagramError as error:
        error.dependencies = project.files
        raise


def _render_project(text, source, project, names, instance, alt, options, hook, mode,
                    fonts, font_base, font_default, defer_faces) -> _HostResult:
    from . import _font_delivery as delivery
    from . import _svg_style, language, layout, metrics, svg
    from . import providers as registries
    from ._style import ContrastCheck, FontDelivery

    measured = metrics.load_fonts(project)
    registry = registries.load_registry(names, project, option=options["providers"])

    name = ANONYMOUS if source is None else source
    diagram = language.resolve(language.parse(text, name), project, registry)

    scene = _svg_style.attach_looks(layout.layout(diagram, project, measured, registry),
                                    getattr(diagram, "styles", None))
    findings: tuple[Diagnostic, ...] = ()
    if project.contrast_check is not ContrastCheck.OFF:
        findings = _svg_style.contrast(scene, project)
        if findings and project.contrast_check is ContrastCheck.ERROR:
            raise DiagramError(findings)

    how = FontDelivery(fonts or project.font_delivery or font_default)
    faces = ()
    if how is not FontDelivery.NAME:
        faces = delivery.select_faces(project, measured,
                                      delivery.used_font_keys(scene.looks))
        delivery.check_faces(faces, how)
    base = None if font_base is None else Path(font_base).resolve()
    if how is FontDelivery.LINK and base is None and not defer_faces:
        how, faces = FontDelivery.NAME, ()
    plan = delivery.plan(faces, how, base=base)
    markup = svg.render_svg(scene, project, alt=alt, instance=instance,
                            mode=mode, hook=hook, aliases=plan.aliases)
    if not defer_faces:
        markup = svg.with_faces(markup, delivery.face_css(plan))
    return _HostResult(svg=markup, geometry=scene, diagnostics=findings,
                       dependencies=project.files, delivery=plan)
