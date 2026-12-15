# DslDiagramGenerator

Describe a flow in text and render it to a standalone SVG or embed it in a
Sphinx page. The project configuration defines the vocabulary, fonts, width
limit and light and dark palettes.

The [maintainer handbook](docs/handbook/README.md) follows a diagram from source to SVG.

## Render your first diagram

[Install uv](https://docs.astral.sh/uv/getting-started/installation/) and
run these commands from the repository root. uv sets up `.venv` with
Python 3.11 or newer and the versions in [uv.lock](uv.lock). The starter
copies a request and reply, a project file and both Lato faces into
`demo`. Once installed, it works offline.

If you already use `.venv` for other tools, set `UV_PROJECT_ENVIRONMENT`
to a new directory first. `uv sync` removes packages outside the selected
dependencies.

```sh
uv sync --locked
uv run --locked python -m dsl_diagram.starter demo
uv run --locked dsl-diagram demo/starter.diagram --config demo/diagram.toml --alt "Client sends a request to Server, which returns the result." -o demo/starter.svg
```

Open `demo/starter.svg` (382 × 216). For matching text, install both Lato files from
`demo/fonts` on the viewing machine. For inline SVG on a site, serve
them as Lato with `@font-face` at weights 400 and 700. The SVG keeps
text selectable and refers to the family by name. Keep the licence and
source notes with the fonts.

Edit `demo/starter.diagram` and rerun the last command. The starter
refuses to overwrite its files. Font paths resolve beside the TOML,
so you can move the whole directory together. The starter prints a
`dsl-diagram` command for an installed CLI. Prefix it with `uv run --locked`
when working without activating the environment.

Omit `-o` for stdout or use `-` as the source to read stdin. A failed render
reports a diagnostic on stderr and leaves an existing output file intact.

## Render from Python

Start `uv run --locked python` from the repository root and try this example.

```python
from pathlib import Path
from dsl_diagram import render

path = Path("demo/starter.diagram")
result = render(
    path.read_text(encoding="utf-8"),
    source=str(path),
    config=path.with_name("diagram.toml"),
    alt="Client sends a request to Server, which returns the result.",
)
print(result.geometry.node("server").rect)
path.with_suffix(".svg").write_text(result.svg, encoding="utf-8")
```

For the [seven-step lookup](docs/examples/opening.diagram), set up the Arial
files in [chess.toml](docs/examples/chess.toml) and pass `--provider elbow`
or `providers=["elbow"]`. This package includes the elbow entry point.
Only enable providers you trust. Each enabled provider runs Python code.

## Sphinx and pip installations

For Sphinx, run `uv sync --locked --extra sphinx` and follow the
[MyST setup](docs/spec.md#l-hosts). Use `uv run --locked --extra sphinx sphinx-build`
with your site's build arguments. The library and CLI work independently of Sphinx.

To install with pip in your own activated virtual environment, run
`python -m pip install .` from the checkout or `python -m pip install ".[sphinx]"`
for Sphinx and MyST. Omit `uv run --locked` in the starter and render commands.

## Layout coverage

The [examples](docs/examples/README.md) show opposing messages, aligned
rows and a west/south transit. A vertical bypass can skip siblings at
the root or inside a down frame. For A, B, C, D in order, A → C and
B → D take opposite sides. See [which routes fit](docs/handbook/layout.md#when-a-bypass-fits)
for the two-lane limit, blocked sides and unsupported jumps between stacks.
Custom shapes have [additional limits](docs/handbook/providers.md#where-to-check-your-own-results).

## Fit one diagram

`width` caps the whole drawing. `wrap_px` sets the target line width for
message labels. Try the starter with `--width 360`. The `WIDTH` diagnostic
suggests a wrap target of 108 px. Apply it to get a **340 × 256** SVG.

```sh
uv run --locked dsl-diagram demo/starter.diagram --width 360 --wrap-px 108 --alt "Client requests a result from Server and receives a reply." -o demo/narrow.svg
```

Use `width=360, wrap_px=108` in the Python call or put `:width: 360` and
`:wrap-px: 108` on separate lines in a MyST fence. The [suggestion](docs/handbook/walkthrough.md#keep-the-original-words)
has been checked for this diagram. Other diagrams keep the project settings.

## Development

Run the full suite from the repository root, including Sphinx and MyST.

```sh
uv sync --locked --extra sphinx
uv run --locked --extra sphinx python -m unittest discover -s tests -v
```

Portable checks use the bundled Lato files. [Reference tests](docs/handbook/changes.md#establish-a-baseline)
look for matching faces in `docs/examples/fonts/`, then Windows Fonts.
Set `DSL_DIAGRAM_FONTS` to search only the directory you name. Missing or
mismatched faces skip the cases that need them.

The [v1 specification](docs/spec.md) describes the target behaviour. The
[acceptance matrix](docs/examples/README.md#acceptance-matrix) lists checks
for the individual requirements. Run `uv run --locked python docs/examples/check.py`
to check the original, separately drawn layout studies. See the handbook for
[dependency updates and distribution checks](docs/handbook/changes.md#update-dependencies-and-check-the-package).

The [chess case study](docs/chess-diagrams.md) explains why a request and its reply
need to pass through the same port and what broke in earlier renderings.
