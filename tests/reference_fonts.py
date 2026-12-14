"""Test-only discovery of the reference faces recorded in docs/examples/metrics.json.

A non-empty ``DSL_DIAGRAM_FONTS`` is authoritative: only that directory is
tried. Otherwise ``docs/examples/fonts`` is tried, then the Windows Fonts
directory when ``WINDIR`` is set. Every face a case needs must come from one
directory and match its recorded SHA-256; faces are never mixed across
directories. Arial and Consolas are located separately, so a missing family
skips only the cases that depend on it. Runtime TOML font resolution is not
involved: tests write the located directory into their own configs.
"""

from __future__ import annotations

import hashlib
import json
import os
import unittest
from collections.abc import Mapping
from pathlib import Path

import dsl_diagram

EXAMPLES = Path(__file__).resolve().parents[1] / "docs" / "examples"
DEFAULT = EXAMPLES / "fonts"
ENV = "DSL_DIAGRAM_FONTS"
RECORDS = {name: entry["sha256"] for name, entry in
           json.loads((EXAMPLES / "metrics.json").read_text(encoding="utf-8")).items()}
FAMILIES = {"Arial": ("arial", "arialbd"), "Consolas": ("consola", "consolab")}
LATO = Path(dsl_diagram.__file__).resolve().parent / "starter_data" / "fonts"


class Unavailable(unittest.SkipTest):
    """No single candidate directory holds the matching faces; raising it skips the test."""


def candidates(environ: Mapping[str, str] | None = None, default: Path = DEFAULT) -> tuple[tuple[str, Path], ...]:
    """Directories to try, in order, each with a label for skip messages."""
    environ = os.environ if environ is None else environ
    explicit = environ.get(ENV)
    if explicit:
        return ((ENV, Path(explicit)),)
    found = [("docs/examples/fonts", default)]
    if environ.get("WINDIR"):
        found.append(("Windows Fonts", Path(environ["WINDIR"]) / "Fonts"))
    return tuple(found)


def problems(directory: Path, faces, records: Mapping[str, str] = RECORDS) -> list[str]:
    """Why ``directory`` cannot supply ``faces``; empty when every face matches."""
    found = []
    for name in faces:
        path = directory / f"{name}.ttf"
        if not path.is_file():
            found.append(f"{name}.ttf is missing")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != records[name]:
            found.append(f"{name}.ttf differs from the recorded sha256")
    return found


def locate(*families: str, environ: Mapping[str, str] | None = None,
           records: Mapping[str, str] = RECORDS, default: Path = DEFAULT) -> Path:
    """The first candidate directory holding every face of ``families``.

    Raises Unavailable, naming each directory tried and what it lacked.
    """
    faces = [face for family in families for face in FAMILIES[family]]
    tried = []
    for label, directory in candidates(environ, default):
        missing = problems(directory, faces, records)
        if not missing:
            return directory.resolve()
        tried.append(f"{label} ({directory}): {', '.join(missing)}")
    wanted = ", ".join(f"{face}.ttf" for face in faces)
    raise Unavailable(
        f"{' and '.join(families)} reference faces not found. " + "; ".join(tried)
        + f". Set {ENV} to one directory holding {wanted} that match docs/examples/metrics.json."
    )
