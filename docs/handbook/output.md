# Output and diagnostics

[Handbook](README.md) · [Providers](providers.md) · [Next – Decisions](decisions.md)

A render has two useful outcomes for a maintainer. On success you can
compare a scene with its SVG. On a reported failure you can follow a
diagnostic back to the input that caused it. Start with the host, since
it supplies the configuration path, options and source locations.

## The same source in three hosts

| Host | Default `diagram.toml` location | Base for an explicit relative config | Result |
| --- | --- | --- | --- |
| [Python](../../dsl_diagram/__init__.py#L40-L71) | Beside the named source, or working directory for anonymous text | Working directory | `RenderResult` or `DiagramError` |
| [CLI](../../dsl_diagram/cli.py#L121-L162) | Beside the source file, or working directory for stdin | Working directory | UTF-8 SVG or diagnostics on stderr |
| [Sphinx](../../dsl_diagram/sphinx.py#L354-L361) | Beside the page | Sphinx configuration directory | Inline SVG in HTML or a build error |

[Config lookup](../../dsl_diagram/__init__.py#L130-L154) stops at the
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
width. The [integration test](../../tests/test_examples.py#L217-L228)
checks the code and both locations.

A [`Diagnostic`](../../dsl_diagram/_diagnostics.py#L89-L141) carries a code,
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
[pipeline](../../dsl_diagram/__init__.py#L188-L222) stops at a failing
stage. A bad font path can hide a syntax error. A route conflict can
prevent layout from reaching its width check. Some stages
collect several errors, so keep the whole tuple when reporting a bug.

### CLI exit status

* **0** means success. Omit `-o` or pass `-o -` for stdout. Use `-` as
  the input name for stdin.
* **1** covers diagram failures such as `ROUTE`, `WIDTH` and `GLYPH`,
  and provider operation failures reported as `PLUGIN`.
* **2** covers command usage and the [host or setup codes](../../dsl_diagram/_diagnostics.py#L56-L64)
  `CONFIG`, `PROVIDER`, `FONT`, `ALT`, `OPTIONS` and `IO`.

For a file, [`_write_atomic`](../../dsl_diagram/cli.py#L84-L98) writes a
temporary sibling and replaces the destination after the write completes.
A failed render can leave a perfectly valid **old** diagram on disk.
Check the exit status before trusting that file. The [CLI comparison](../../tests/test_examples.py#L249)
tests a successful render followed by a failed one at a narrower width.

## Inspect the SVG

[`render_svg`](../../dsl_diagram/svg.py#L289-L337) takes the scene's
natural dimensions for `width`, `height` and the `viewBox`. The root has
`role="img"` and `aria-labelledby` pointing to a `<title>` containing
the escaped alternative text. Painting proceeds from paper to frames,
then nodes, then messages in ordinal order.

If a character cannot appear in XML, check where the text came from.
The [paint checks](../../dsl_diagram/_provider_checks.py#L313-L326)
and the SVG writer use the same [character rule](../../dsl_diagram/_xml.py#L7-L15).
Invalid text in a provider's drawing command gives `PLUGIN`. The same
character in the host's alternative text gives `ALT`.

Three details explain many apparent differences between XML and geometry.

1. **Rectangle edges.** Scene rectangles include the stroke.
   [`_rect`](../../dsl_diagram/svg.py#L188-L203) moves a 2 px stroked
   outline inwards by 1 px on each side. A 96 px box therefore has an
   SVG rectangle width of 94 px.
2. **Arrow tips.** Each [message group](../../dsl_diagram/svg.py#L262-L282)
   carries its key, endpoints and optional transit. Match the polyline to
   `edge.shaft` and the polygon to `edge.head`. The full route in
   `edge.points` reaches the tip. [Opening Explorer](walkthrough.md#match-the-scene-to-the-svg)
   shows the numbers.
3. **Text.** The renderer writes positioned text spans. [Scoped CSS](../../dsl_diagram/svg.py#L163-L185)
   supplies the palettes, switches colours in dark mode and disables
   kerning and ligatures. The font files are separate. A viewer using
   the fallback face may draw wider text at the same coordinates.

When inlining several diagrams, pass a different `instance` for each.
The Python and CLI default is `diagram`. [`instance_prefix`](../../dsl_diagram/svg.py#L138-L155)
encodes the key for XML IDs and CSS selectors. Repeating it also repeats
the title ID. Sphinx supplies a key such as `page#1` automatically.

## What Sphinx adds

The [directive](../../dsl_diagram/sphinx.py#L227-L275) extracts the body,
applies fence options and calls the shared pipeline. On failure [`map_error`](../../dsl_diagram/sphinx.py#L145-L164)
moves body spans back to their page locations, including related spans.
TOML locations keep their own source. In the [mapping tests](../../tests/test_sphinx.py#L288-L303),
body line 21, column 12 becomes page line 28, column 12. Two extra
spaces of indentation move the reported column to 14.

The [HTML visitor](../../dsl_diagram/sphinx.py#L377-L395) wraps the SVG
in a horizontally scrollable container. Other builders fail on pages
containing diagrams. For incremental builds the extension records the
config and fonts as dependencies and [compares package and provider versions](../../dsl_diagram/sphinx.py#L412-L422).
After editing provider code without changing its version, force a fresh
read before judging the result.

See [decisions and limits](decisions.md) for behaviour the tests leave
open, or [changes](changes.md) for a debugging sequence.
