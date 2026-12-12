"""Copy out a self-contained starter project: ``python -m dsl_diagram.starter DIR``.

Writes a diagram source, its ``diagram.toml``, the Lato regular and bold
faces and their licence and provenance files into ``DIR``. Font paths in the
TOML are relative to it, so the copy renders without edits. Existing files are
never overwritten: if any target exists, nothing is written.

Exit 0 on success, 2 on usage or I/O failure.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from importlib import resources
from pathlib import Path

from .model import Code, Diagnostic, DiagramError, Stage

SOURCE = "starter.diagram"
CONFIG = "diagram.toml"
OUTPUT = "starter.svg"
ALT = "Client sends a request to Server, which returns the result."

# Paths relative to the package's starter_data and to the target directory.
FILES = (
    SOURCE,
    CONFIG,
    "fonts/Lato-Regular.ttf",
    "fonts/Lato-Bold.ttf",
    "fonts/OFL.txt",
    "fonts/SOURCE.txt",
)


def _io_error(message: str, fix: str = "") -> DiagramError:
    return DiagramError(Diagnostic(Code.IO, message, Stage.HOST, option="directory", fix=fix))


def _data(name: str) -> bytes:
    item = resources.files("dsl_diagram").joinpath("starter_data")
    for part in name.split("/"):
        item = item.joinpath(part)
    return item.read_bytes()


def create(directory: str | Path) -> tuple[Path, ...]:
    """Copy the starter into ``directory`` and return the written paths.

    The directory is created if needed. Raises DiagramError (IO) without
    writing anything when a target already exists or a resource is missing,
    and removes partial output when a write fails.
    """
    root = Path(directory)
    targets = tuple(root.joinpath(*name.split("/")) for name in FILES)
    existing = [path for path in targets if path.exists()]
    if existing:
        raise _io_error(
            "Refusing to overwrite existing files: "
            + ", ".join(str(path) for path in existing),
            "Choose a new or empty directory.",
        )
    try:
        payload = [(path, _data(name)) for path, name in zip(targets, FILES)]
    except OSError as exc:
        raise _io_error(f"Starter resource unavailable: {exc}") from exc

    written: list[Path] = []
    made: list[Path] = []  # directories this call created, outermost first
    try:
        for path, data in payload:
            missing = [d for d in (path.parent, *path.parent.parents) if not d.exists()]
            for folder in reversed(missing):
                folder.mkdir()
                made.append(folder)
            with open(path, "xb") as handle:
                written.append(path)
                handle.write(data)
    except OSError as exc:
        for path in reversed(written):
            path.unlink(missing_ok=True)
        for parent in reversed(made):
            try:
                parent.rmdir()
            except OSError:
                pass
        raise _io_error(f"Cannot write {exc.filename or root}: {exc.strerror or exc}") from exc
    return targets


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m dsl_diagram.starter",
        description="Copy an editable starter diagram project into DIRECTORY.",
    )
    parser.add_argument("directory", help="target directory (created if missing)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    try:
        paths = create(args.directory)
    except DiagramError as error:
        for diagnostic in error.diagnostics:
            print(diagnostic, file=sys.stderr)
        return error.exit_status
    for path in paths:
        print(path)
    root = Path(args.directory)
    print(
        f'Render: dsl-diagram "{root / SOURCE}" --alt "{ALT}" -o "{root / OUTPUT}"'
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
