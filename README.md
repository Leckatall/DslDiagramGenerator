# DslDiagramGenerator

Describe a flow in text and render it to a standalone SVG or embed it in a
Sphinx page. The project configuration defines the vocabulary, fonts, width
limit and light and dark palettes.

The [maintainer handbook](docs/handbook/README.md) follows a diagram from source to SVG.

## Render your first diagram

From this checkout, use a virtual environment with Python 3.11 or newer.
The starter copies a request and reply, a project file and both Lato
faces into an editable directory. Once installed, it works offline.

```sh
python -m pip install .
python -m dsl_diagram.starter demo
dsl-diagram demo/starter.diagram --config demo/diagram.toml --alt "Client sends a request to Server, which returns the result." -o demo/starter.svg
```

Open `demo/starter.svg`. For matching text, install both Lato files from
`demo/fonts` on the viewing machine. For inline SVG on a site, serve
them as Lato with `@font-face` at weights 400 and 700. The SVG keeps
text selectable and refers to the family by name. Keep the licence and
source notes with the fonts.

Edit `demo/starter.diagram` and rerun the last command. The starter
refuses to overwrite its files. Font paths resolve beside the TOML,
so you can move the whole directory together.

Omit `-o` for stdout or use `-` as the source to read stdin. A failed render
reports a diagnostic on stderr and leaves an existing output file intact.

## Render from Python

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

For Sphinx, install `python -m pip install -e ".[sphinx]"` and follow the
[MyST setup](docs/spec.md#l-hosts). The library and CLI work independently of Sphinx.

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
dsl-diagram demo/starter.diagram --width 360 --wrap-px 108 --alt "Client requests a result from Server and receives a reply." -o demo/narrow.svg
```

Use `width=360, wrap_px=108` in the Python call or put `:width: 360` and
`:wrap-px: 108` on separate lines in a MyST fence. The [suggestion](docs/handbook/walkthrough.md#keep-the-original-words)
has been checked for this diagram. Other diagrams keep the project settings.

## Development

Run `python -m unittest discover -s tests -v` after installation. Portable
checks use the bundled Lato files. [Reference tests](docs/handbook/changes.md#establish-a-baseline)
look for matching faces in `docs/examples/fonts/`, then Windows Fonts.
Set `DSL_DIAGRAM_FONTS` to search only the directory you name. Missing or
mismatched faces skip the cases that need them.

The [v1 specification](docs/spec.md) describes the target behaviour. The
[acceptance matrix](docs/examples/README.md#acceptance-matrix) lists checks
for the individual requirements. Run `python docs/examples/check.py` to check
the original, separately drawn layout studies.

The [chess case study](docs/chess-diagrams.md) explains why a request and its reply
need to pass through the same port and what broke in earlier renderings.
