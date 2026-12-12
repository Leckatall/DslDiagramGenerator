# DslDiagramGenerator

Describe a flow in text and render it to a standalone SVG or embed it in a
Sphinx page. The project configuration defines the vocabulary, fonts, width
limit and light and dark palettes.

The [maintainer handbook](docs/handbook/README.md) follows a diagram from source to SVG.

## Render your first diagram

Use Python 3.11 or newer. From this checkout, in a virtual environment, run
`python -m pip install -e .`. The [build example](docs/examples/build.diagram)
uses only built-in shapes.

```text
source = job "Compile"
output = artifact "CLI & SDK"
source -> output "emit \"a<b\""
```

In [build.toml](docs/examples/build.toml), set `regular` and `bold` to the
two Consolas font files on your machine. Paths can be absolute or relative
to the TOML file. For example, on Windows you can use
`regular = "C:/Windows/Fonts/consola.ttf"` and
`bold = "C:/Windows/Fonts/consolab.ttf"`. To try different fonts, change the
family and both paths together. The viewer also needs the selected fonts.

```sh
dsl-diagram docs/examples/build.diagram --config docs/examples/build.toml --alt "Compile produces a CLI and SDK" -o build.svg
```

Omit `-o` for stdout or use `-` as the source to read stdin. A failed render
reports a diagnostic on stderr and leaves an existing output file intact.

## Render from Python

```python
from pathlib import Path
from dsl_diagram import render

path = Path("docs/examples/build.diagram")
result = render(
    path.read_text(encoding="utf-8"),
    source=str(path),
    config=path.with_suffix(".toml"),
    alt="Compile produces a CLI and SDK",
)
print(result.geometry.node("output").rect)
Path("build.svg").write_text(result.svg, encoding="utf-8")
```

For the [seven-step lookup](docs/examples/opening.diagram), set up the Arial
files in [chess.toml](docs/examples/chess.toml) and pass `--provider elbow`
or `providers=["elbow"]`. This package includes the elbow entry point.
Only enable providers you trust. Each enabled provider runs Python code.

For Sphinx, install `python -m pip install -e ".[sphinx]"` and follow the
[MyST setup](docs/spec.md#l-hosts). The library and CLI work independently of Sphinx.

## Layout coverage

Start with a vertical stack or a frame with adjacent columns. The renderer
supports opposing messages, aligned lower rows, the west/south transit and
nested bypasses around nodes in a plain stack. The [examples](docs/examples/)
show these arrangements.

The first implementation limits vertical pairs to two lanes and routes
bypasses on the right of an unframed stack. Deeply nested horizontal routes
and interleaving bypasses can produce a `ROUTE` error. The width diagnostic
describes the layout the renderer constructed. It does not establish a global
minimum across alternative arrangements. Custom providers should start
with the [elbow](dsl_diagram/elbow.py). The engine currently uses the first
passage candidate and has limited support for custom endpoint constraints.

## Development

Run `python -m unittest discover -s tests` after installation. The reference
rendering tests look for four matching font files in `docs/examples/fonts/`
or the Windows Fonts folder. Set `DSL_DIAGRAM_FONTS` to select a different
directory. The expected hashes are in [metrics.json](docs/examples/metrics.json).
These fonts are not distributed with the package.

The [v1 specification](docs/spec.md) describes the target behaviour. The
[acceptance matrix](docs/examples/README.md#acceptance-matrix) lists checks
for the individual requirements. Run `python docs/examples/check.py` to check
the original, separately drawn layout studies.

The [chess case study](docs/chess-diagrams.md) explains why a request and its reply
need to pass through the same port and what broke in earlier renderings.
