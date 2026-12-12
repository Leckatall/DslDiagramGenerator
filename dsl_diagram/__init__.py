"""Render the diagram DSL to accessible, self-contained SVG."""

from __future__ import annotations

import dataclasses
import os
from collections.abc import Mapping, Sequence
from pathlib import Path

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
__version__ = "1.0.0"

DEFAULT_CONFIG = "diagram.toml"
DEFAULT_INSTANCE = "diagram"
ANONYMOUS = "<string>"

# Host option names used in diagnostics. The CLI passes its flag spellings.
LIBRARY_OPTIONS: Mapping[str, str] = {
    "alt": "alt",
    "config": "config",
    "providers": "providers",
    "width": "width",
    "numbered": "numbered",
    "instance": "instance",
}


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
) -> RenderResult:
    """Render one diagram body.

    ``source`` names the input for diagnostics and, when it names a file,
    locates ``diagram.toml`` beside it. An explicit ``config`` path is
    resolved from the working directory. ``width`` and ``numbered`` override
    the project. Raises DiagramError with diagnostics and no result.
    """
    return _pipeline(
        text,
        source=source,
        config=config,
        providers=providers,
        instance=instance,
        alt=alt,
        width=width,
        numbered=numbered,
        options=LIBRARY_OPTIONS,
    )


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
    if width is not None and (
        isinstance(width, bool) or not isinstance(width, int) or width <= 0
    ):
        problems.append(
            _host_error(
                Code.OPTIONS,
                f"Width must be a positive integer, got {width!r}.",
                options["width"],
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
) -> ProjectConfig:
    changes: dict = {}
    overrides = dict(project.overrides)
    if width is not None:
        changes["width"] = width
        overrides["width"] = options["width"]
    if numbered is not None:
        changes["numbered"] = numbered
        overrides["numbered"] = options["numbered"]
    if not changes:
        return project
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
) -> RenderResult:
    _check_host(
        alt=alt, width=width, numbered=numbered, instance=instance, options=options
    )
    names = (providers,) if isinstance(providers, str) else tuple(providers)
    path = _find_config(config, source, options["config"])
    project = _apply_overrides(
        _load_project(path, options["config"]), width, numbered, options
    )

    from . import language, layout, metrics, svg
    from . import providers as registries

    fonts = metrics.load_fonts(project)
    registry = registries.load_registry(names, project, option=options["providers"])

    name = ANONYMOUS if source is None else source
    diagram = language.resolve(language.parse(text, name), project, registry)

    scene = layout.layout(diagram, project, fonts, registry)
    markup = svg.render_svg(scene, project, alt=alt, instance=instance)
    return RenderResult(svg=markup, geometry=scene)
