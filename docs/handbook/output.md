# Output and diagnostics

[Handbook](README.md) · [Providers](providers.md) · [Next – Decisions](decisions.md)

A render has two useful outcomes for a maintainer. On success you can
compare a scene with its SVG. On a reported failure you can follow a
diagnostic back to the input that caused it. Start with the host, since
it supplies the configuration path, options and source locations.

## The same source in three hosts

| Host | Default `diagram.toml` location | Base for an explicit relative config | Result |
| --- | --- | --- | --- |
| [Python](../../dsl_diagram/__init__.py) | Beside the named source, or working directory for anonymous text | Working directory | `RenderResult` or `DiagramError` |
| [CLI](../../dsl_diagram/cli.py) | Beside the source file, or working directory for stdin | Working directory | UTF-8 SVG or diagnostics on stderr |
| [Sphinx](../../dsl_diagram/sphinx.py) | Beside the page | Sphinx configuration directory | Inline SVG in HTML or a placeholder by default |

[Config lookup](../../dsl_diagram/__init__.py) stops at the
chosen location. It never walks up to a parent directory. In Python,
`source` names the text you pass in. You still read the file yourself.
Whichever host you use, relative **font** paths start beside the TOML.

Supply nonblank alternative text describing the interaction. A useful
example is the [first fence in page.md](../examples/page.md#L3-L8).
Width, label wrapping and numbering overrides apply to this render.
For example, the [Opening Explorer fix](walkthrough.md#keep-the-original-words)
is `wrap_px=105` in Python, `--wrap-px 105` on the CLI or `:wrap-px: 105`
in one fence. Width and wrap targets take positive integers in CSS px.
An invalid override such as `:wrap-px: 0` gives `OPTIONS` at the directive.
The host also chooses which [providers](providers.md) to enable.

## Read a diagnostic

Change [line 17](../examples/opening.diagram#L16-L17) to
`adapter under explore`. Now both lower frames want the same centre.
The library reports the following with `source="opening.diagram"`.

```text
PLACEMENT opening.diagram:17:1: anchored items in one row would overlap or reverse order; more width cannot separate tied centres
  related opening.diagram:16:1: competing item
  fix: Anchor the items to distinct, ordered columns.
```

The primary location tells you which statement triggered the failure.
The related one explains why. Read them together before changing the
width. The [integration test](../../tests/test_examples.py)
checks the code and both locations.

A [`Diagnostic`](../../dsl_diagram/_diagnostics.py) carries a code,
stage, message, a source span or option name, any related locations and
a suggested fix when available. Lines and columns start at one. The end
column is exclusive. For example, a token occupying columns 12 through
18 has end column 19.

To reproduce the error, [install the project](../../README.md#render-your-first-diagram)
and set `regular` and `bold` in [chess.toml](../examples/chess.toml) to
valid Arial file paths. Run this from the repository root. The replacement
changes only the in-memory copy.

```python
from pathlib import Path
from dsl_diagram import DiagramError, render

examples = Path("docs/examples")
body = (examples / "opening.diagram").read_text(encoding="utf-8")
body = body.replace("adapter under port", "adapter under explore")
try:
    render(body, config=examples / "chess.toml", source="opening.diagram",
           providers=["elbow"], alt="Session requests opening statistics")
except DiagramError as error:
    for problem in error.diagnostics:
        print(problem.stage.name, problem)
    assert error.diagnostics[0].code == "PLACEMENT"
else:
    raise AssertionError("Expected the two anchors to conflict")
```

The diagnostics are sorted by stage, source position and code. The
[pipeline](../../dsl_diagram/__init__.py) stops at a failing
stage. A bad font path can hide a syntax error. A route conflict can
prevent layout from reaching its width check. Some stages
collect several errors, so keep the whole tuple when reporting a bug.

### CLI exit status

* **0** means success. Omit `-o` or pass `-o -` for stdout. Use `-` as
  the input name for stdin.
* **1** covers diagram failures such as `ROUTE`, `WIDTH` and `GLYPH`,
  and provider operation failures reported as `PLUGIN`.
* **2** covers command usage and the [host or setup codes](../../dsl_diagram/_diagnostics.py)
  `CONFIG`, `PROVIDER`, `FONT`, `ALT`, `OPTIONS` and `IO`.

For a file, [`_write_atomic`](../../dsl_diagram/cli.py) writes a
temporary sibling and replaces the destination after the write completes.
A failed render can leave a perfectly valid **old** diagram on disk.
Check the exit status before trusting that file. The [CLI comparison](../../tests/test_examples.py)
tests a successful render followed by a failed one at a narrower width.

## Inspect the SVG

[`render_svg`](../../dsl_diagram/svg.py#L482) takes the scene's
natural dimensions for `width`, `height` and the `viewBox`. The root has
`role="img"` and `aria-labelledby` pointing to a `<title>` containing
the escaped alternative text. When `Scene.title` is present, the SVG
description starts with the diagram title before the messages. The
writer paints one `<text>` per title line above the drawing, after the
background and before frames, nodes and messages in ordinal order.

When `Scene.key` is present, the writer finishes with the rule and the
key in source order. Each group heading precedes its first entry.
Look for class `diagram-key` on the text and weight 700 on headings
and terms. A note or term has no sample. Samples have class `sample`
and no `data-edge`. The description ends with the key, including
headings, notes and terms with their meanings.

For `-` and `--`, `SceneEdge.head` and `SceneKeyLine.head` are `None`.
The shaft reaches the endpoint. The SVG fits the dashes to the shaft,
so `stroke-dasharray` can differ from the scene's `dash`. The description
joins the endpoints with "and".

A message's result is the last part of `SceneEdge.label`, in lines with
role `RESULT`. `label_rect` covers both. `SceneEdge.result` holds the
whole text without its arrow, which the description uses.

If a character cannot appear in XML, check where the text came from.
The [paint checks](../../dsl_diagram/_provider_checks.py)
and the SVG writer use the same [character rule](../../dsl_diagram/_xml.py).
Invalid text in a provider's drawing command gives `PLUGIN`. The same
character in the host's alternative text gives `ALT`.

Three details explain many apparent differences between XML and geometry.

1. **Rectangle edges.** Scene rectangles include the stroke.
   [`_Writer.rect`](../../dsl_diagram/svg.py) moves a 2 px stroked
   outline inwards by 1 px on each side. A 96 px box therefore has an
   SVG rectangle width of 94 px.
2. **Arrow tips.** Each [message group](../../dsl_diagram/svg.py)
   carries its key, endpoints and optional transit. Match the polyline to
   `edge.shaft` and any filled head polygon to `edge.head`. A shaft with
   a rounded turn uses a path. Each arc replaces a corner of `edge.shaft`
   with the radius from `edge.radii`. The full route in `edge.points`
   reaches the endpoint. [Opening Explorer](walkthrough.md#match-the-scene-to-the-svg)
   shows the numbers.
3. **Text.** The renderer writes positioned text spans. [Scoped CSS](../../dsl_diagram/_svg_style.py)
   supplies the palettes, switches colours in dark mode and disables
   kerning and ligatures. Delivery can name, link or embed faces. A viewer using
   the fallback face may draw wider text at the same coordinates.

When inlining several diagrams, pass a different `instance` for each.
The Python and CLI default is `diagram`. [`instance_prefix`](../../dsl_diagram/svg.py#L109)
encodes the key for XML IDs and CSS selectors. Repeating it also repeats
the title ID. Sphinx supplies a key such as `page#1` automatically.

## What Sphinx adds

The [directive](../../dsl_diagram/sphinx.py) extracts the body,
applies fence options and calls the shared pipeline. On failure [`map_error`](../../dsl_diagram/sphinx.py#L189)
moves body spans back to their page locations, including related spans.
TOML locations keep their own source. In the [mapping tests](../../tests/test_sphinx.py),
body line 21, column 12 becomes page line 28, column 12. Two extra
spaces of indentation move the reported column to 14.

The [HTML visitor](../../dsl_diagram/sphinx.py) wraps the SVG
in a keyboard-scrollable region named by the same title. Render errors
default to page-local placeholders. Use strict builds to catch logged
errors and contrast warnings. See [builder fallback](../spec.md#l-hosts).

Use `RenderResult.dependencies` or `DiagramError.dependencies` for the
project, registered faces and licences. `font_paths` is a legacy helper
covering only the original pair. Replace `version_stamp` with `render_stamp`.
The [extension](../../dsl_diagram/sphinx.py) compares package and enabled
provider versions and code fingerprints. Expect a reread on the first
build after upgrading. Restart the process after edits because fingerprints
are cached in process. See [incremental tests](../../tests/test_incremental.py)
and the [fresh build procedure](../authoring.md#move-an-existing-site).

Linked faces have private aliases. Inspect both the CSS URL and actual
network response at the page's depth. Standalone links across drives
can fall back to name with a delivery note. Compare the measured files
before attributing shifted glyphs to layout. Use the
[delivery and mode options](../spec.md#m-svg-and-accessibility).

See [decisions and limits](decisions.md) for behaviour the tests leave
open, or [changes](changes.md) for a debugging sequence.
