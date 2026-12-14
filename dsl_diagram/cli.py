"""Command line host: ``dsl-diagram SOURCE [options]``.

Exit 0 on success, 1 on diagram or provider failure, 2 on usage, I/O or
configuration failure. On failure nothing is written to stdout and an
existing output file is left untouched.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from . import DEFAULT_INSTANCE, __version__, _pipeline
from .model import Code, Diagnostic, DiagramError, Stage

STDIN = "-"
STDIN_NAME = "<stdin>"

CLI_OPTIONS = {
    "alt": "--alt",
    "config": "--config",
    "providers": "--provider",
    "width": "--width",
    "wrap_px": "--wrap-px",
    "numbered": "--numbered",
    "instance": "--instance",
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dsl-diagram", description="Render a diagram body to SVG."
    )
    parser.add_argument("source", help="diagram file, or - for stdin")
    parser.add_argument("--config", help="project TOML (default: diagram.toml)")
    parser.add_argument(
        "--provider", action="append", default=[], dest="providers",
        metavar="NAME", help="enable an installed provider entry point",
    )
    parser.add_argument("--alt", help="alternative text (required)")
    parser.add_argument("-o", "--output", help="output SVG file (default: stdout)")
    parser.add_argument("--width", type=int, help="override the width cap")
    parser.add_argument(
        "--wrap-px", type=int, dest="wrap_px", metavar="PX",
        help="override the label wrap width for this diagram",
    )
    parser.add_argument("--numbered", action="store_true", help="show step numbers")
    parser.add_argument("--unnumbered", action="store_true", help="hide step numbers")
    parser.add_argument("--instance", default=DEFAULT_INSTANCE, help="ID prefix key")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _io_error(message: str, option: str) -> DiagramError:
    return DiagramError(Diagnostic(Code.IO, message, Stage.HOST, option=option))


def _read_source(source: str) -> tuple[str, str | None]:
    """Return the decoded text and the source name (``<stdin>`` for ``-``)."""
    if source == STDIN:
        stream = getattr(sys.stdin, "buffer", sys.stdin)
        try:
            data = stream.read()
        except OSError as exc:
            raise _io_error(f"Cannot read stdin: {exc.strerror or exc}", "source")
        name = STDIN_NAME
    else:
        try:
            data = Path(source).read_bytes()
        except OSError as exc:
            raise _io_error(f"Cannot read {source}: {exc.strerror or exc}", "source")
        name = source
    if isinstance(data, str):
        return data, name
    try:
        return data.decode("utf-8"), name
    except UnicodeDecodeError as exc:
        raise _io_error(f"{name} is not valid UTF-8: {exc.reason}", "source")


def _write_atomic(path: Path, data: bytes) -> None:
    """Replace ``path`` only once the complete file is on disk."""
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as handle:
            temp = Path(handle.name)
            handle.write(data)
        os.replace(temp, path)
    except OSError as exc:
        if temp is not None:
            temp.unlink(missing_ok=True)
        raise _io_error(f"Cannot write {path}: {exc.strerror or exc}", "--output")


def _write_stdout(data: bytes) -> None:
    stream = getattr(sys.stdout, "buffer", None)
    try:
        if stream is None:
            sys.stdout.write(data.decode("utf-8"))
            sys.stdout.flush()
        else:
            sys.stdout.flush()
            stream.write(data)
            stream.flush()
    except OSError as exc:
        raise _io_error(f"Cannot write stdout: {exc.strerror or exc}", "--output")


def _report(error: DiagramError) -> int:
    for diagnostic in error.diagnostics:
        print(diagnostic, file=sys.stderr)
    return error.exit_status


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:  # usage error (2), --help or --version (0)
        return exc.code if isinstance(exc.code, int) else 2

    try:
        if args.numbered and args.unnumbered:
            raise DiagramError(
                Diagnostic(
                    Code.OPTIONS,
                    "--numbered and --unnumbered contradict each other.",
                    Stage.HOST,
                    option="--numbered, --unnumbered",
                    fix="Pass at most one numbering option.",
                )
            )
        numbered = True if args.numbered else False if args.unnumbered else None
        text, name = _read_source(args.source)
        result = _pipeline(
            text,
            source=name,
            config=args.config,
            providers=args.providers,
            instance=args.instance,
            alt=args.alt,
            width=args.width,
            numbered=numbered,
            wrap_px=args.wrap_px,
            options={
                **CLI_OPTIONS,
                "numbered": "--unnumbered" if args.unnumbered else "--numbered",
            },
        )
        data = result.svg.encode("utf-8")
        if args.output and args.output != STDIN:
            _write_atomic(Path(args.output), data)
        else:
            _write_stdout(data)
    except DiagramError as error:
        return _report(error)
    return 0


if __name__ == "__main__":
    sys.exit(main())
