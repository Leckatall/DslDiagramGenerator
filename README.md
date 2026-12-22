# DslDiagramGenerator

Describe a flow in text and render it to a standalone SVG or embed it in a
Sphinx page. The project configuration defines the vocabulary, fonts, width
limit and light and dark palettes.

![Client sends a request to Server, which returns the result.](docs/examples/starter.svg)

The [technical reference](docs/site/index.md) covers the language, layout,
routing, configuration and rendering interfaces. Start with
[installation and a first render](docs/site/quickstart.md), look up a
[statement or option](docs/site/reference.md), or find a
[diagnostic and correction](docs/site/diagnostics/index.md). The
[maintainer handbook](docs/handbook/README.md) follows a diagram from source to SVG.

## Browse the documentation

From a checkout with [uv](https://docs.astral.sh/uv/getting-started/installation/),
run `uv run --locked --extra sphinx sphinx-build -E -W --keep-going -b html docs/site build/docs/html`.
Open `build/docs/html/index.html` for illustrated feature comparisons
and twelve [worked examples](docs/site/gallery/index.md) with downloadable inputs.
Run `uv run --locked --extra sphinx python docs/examples/check_site.py build/docs/html`
to verify the built pages and reproduce the examples.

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

Open `demo/starter.svg` (366 × 216). Both components have 8 px corners.
Server's `@highlight` gives it a 3 px outline, red in light mode and
salmon in dark mode. Message labels use the canvas as their backing.
File output links the measured faces using relative URLs. Serve the
directory together or use `--fonts embed` for a single file. Keep the
licence and source notes with both fonts.

Next, [reuse one theme for Build, Package and a water lab](docs/authoring.md).
The guide includes a strict MyST build, a colour change and a
[site migration checklist](docs/authoring.md#move-an-existing-site).

Edit `demo/starter.diagram` and rerun the last command. The starter
refuses to overwrite its files. Font paths resolve beside the TOML,
so you can move the whole directory together. The starter prints a
`dsl-diagram` command for an installed CLI. Prefix it with `uv run --locked`
when working without activating the environment.

For a [diagram title](docs/site/language/titles.md), put
`title "Request and reply"` on its own line above the first frame.
Keep the alt text. It supplies the image's accessible name.

To draw a dashed request, change the line to `client --> server "Sends request"`.
The [dashed arrow](docs/site/language/messages.md#dashed-arrow) keeps the
default `call` kind and the same route. For a [line without a head](docs/site/language/messages.md#lines-without-a-head),
use `client - server "Shared cache"` or `--` for a dashed line.

To show what a call gives back without a second arrow, add
`returns "Result"` [after its label](docs/site/language/messages.md#result-on-the-same-arrow).

Add a [diagram key](docs/site/language/keys.md) to explain the arrows
and boxes. For the starter reply, use `-> notification "Reply"` inside
the key. Add a note such as `"All calls use HTTPS"` or define a term
with `"API" "Application programming interface"`. Put related entries
[under a heading](docs/site/language/keys.md#grouping-entries).

Messages have no step numbers by default. Add `--numbered` when the order
matters, or put `:numbered:` in a [MyST fence](docs/site/language/numbering.md).

Omit `-o` for stdout or use `-` as the source to read stdin. A failed render
reports a diagnostic on stderr and leaves an existing output file intact.

## Render from Python

Run this with the project interpreter from the repository root after creating `demo`.

```python
from pathlib import Path
from dsl_diagram import render

path = Path("demo/starter.diagram")
result = render(
    path.read_text(encoding="utf-8"),
    source=str(path), fonts="embed", scheme_attribute="data-theme",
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

## Sphinx

Use the [three-figure MyST project](docs/authoring.md#build-the-myst-page)
and [host options](docs/spec.md#l-hosts). The library and CLI work independently
of Sphinx. For setup and layout failures see [diagnostics](docs/examples/errors.md).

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
suggests a wrap target of 92 px. Apply it to get a **324 × 256** SVG.

```sh
uv run --locked dsl-diagram demo/starter.diagram --width 360 --wrap-px 92 --alt "Client sends a request to Server, which returns the result." -o demo/narrow.svg
```

Use `width=360, wrap_px=92` in the Python call or put `:width: 360` and
`:wrap-px: 92` on separate lines in a MyST fence. The [suggestion](docs/handbook/walkthrough.md#keep-the-original-words)
has been checked for this diagram. Other diagrams keep the project settings.

## Development

Run the full suite from the repository root, including Sphinx and MyST.

```sh
uv sync --locked --extra sphinx
uv run --locked --extra sphinx python -m unittest discover -s tests -v
uv run --locked python docs/examples/check.py
uv run --locked --extra sphinx python docs/examples/check_snippets.py
```

Portable checks use the bundled Lato files. [Reference tests](docs/handbook/changes.md#establish-a-baseline)
look for matching faces in `docs/examples/fonts/`, then Windows Fonts.
Set `DSL_DIAGRAM_FONTS` to search only the directory you name. Missing or
mismatched faces skip the cases that need them.

The [v1 specification](docs/spec.md) describes the target behaviour. The
[acceptance matrix](docs/examples/README.md#acceptance-matrix) lists checks
for the individual requirements. The first checker covers the original layout studies. The second exercises
[documented recipes](docs/handbook/changes.md#establish-a-baseline) in disposable copies. See the handbook for
[dependency updates and distribution checks](docs/handbook/changes.md#update-dependencies-and-check-the-package).

The [chess case study](docs/chess-diagrams.md) explains why a request and its reply
need to pass through the same port and what broke in earlier renderings.
