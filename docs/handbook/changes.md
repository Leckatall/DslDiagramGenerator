# Making and checking a change

[Handbook](README.md) · [Decisions and limits](decisions.md) · [Opening Explorer](walkthrough.md)

Begin with one sentence describing what the reader should see. For
example, “the reply stays inside the request's bend when I rename the
service”. That gives you two checks. The bend order must be right on the
original input and the coordinates must survive the rename. Both appear
in [the Opening Explorer test](../../tests/test_examples.py#L134-L153).

## Establish a baseline

From the repository root, use a Python 3.11 or newer virtual environment.
Install the optional dependencies if you want to exercise the Sphinx host.

```sh
python -m pip install -e ".[sphinx]"
python -m unittest discover -s tests -v
```

Read the skip messages. For the reference run, point
`DSL_DIAGRAM_FONTS` at the directory containing `arial.ttf`, `arialbd.ttf`,
`consola.ttf` and `consolab.ttf` matching [the recorded hashes](../examples/metrics.json).
For example, in PowerShell, if Windows has the matching files, run

```powershell
$env:DSL_DIAGRAM_FONTS = Join-Path $env:WINDIR Fonts
python -m unittest discover -s tests
```

The [example tests](../../tests/test_examples.py#L36-L55) can fall back
to Windows Fonts. The [provider tests](../../tests/test_providers.py#L47-L49)
use the environment variable or the examples font directory. That
difference can explain three skipped checks. The tests use this variable
for their fixtures. A real render still reads the paths in its TOML.

At `ca8ed31` the full reference run completed 212 tests without skips.
The separate command `python docs/examples/check.py` checks the
[hand-drawn studies](../examples/check.py#L1-L14). Use
`test_examples.py` to exercise the renderer.

## Find the first wrong value

For a quick inspection without installing fonts, the layout tests
provide [a small in-memory profile](../../tests/test_layout.py#L30-L55).
Run this from the repository root in a Python session.

```python
import sys
sys.path.insert(0, "tests")
from test_layout import OPENING, config, render

scene = render(OPENING, config(693, True))
print(scene.width, scene.height)
print(scene.node("port").rect)
print(scene.edge(3).points)
print(scene.edge(3).label_rect)
```

This helper returns a `Scene` directly. Expect 692 × 752 and an e3 tip at
(634, 544). For the full [reference render](walkthrough.md), the public
`render` returns a `RenderResult`. Inspect `result.geometry` and
`result.svg` together. The [measurement comparison](decisions.md#which-measurements-should-a-test-trust)
explains the different heights.

| Symptom | First check | Next place to look |
| --- | --- | --- |
| Failure before the first line is read | Config path, selected faces and all kind mappings | [Pipeline order](../../dsl_diagram/__init__.py#L193-L214) |
| A name resolves to the wrong shape | Kind, role and provider in the resolved element | [Model](model.md#what-resolution-adds) |
| Adding a frame breaks a working arrow | Whether dispatch changed and which two children the leg connects | [Layout](layout.md) |
| `WIDTH` after editing text | Number prefix, measured lines and which gap owns the label | [Reflow](walkthrough.md#why-a-longer-label-fits-a-narrower-page) |
| `PLUGIN` on a transit | Operation, primary and related spans, then `error.__cause__` | [Provider checks](providers.md#where-to-check-your-own-results) |
| Correct route but wrong-looking SVG | Shaft, head, rectangle inset, font availability and instance IDs | [Output](output.md#inspect-the-svg) |

## Change the vocabulary or grammar

For a synonym, add a mapping under `[kinds]`. For example, add
`worker = "box"` to a copy of [build.toml](../examples/build.toml)
and point `regular` and `bold` at the Consolas files. Change `job` to
`worker` in the input. Keep the ID and title. The
[alias test](../../tests/test_language.py#L142-L150) covers resolution.
Compare the two scenes to check that the rectangle and message endpoints
also stay the same.

For a new statement, write a minimal accepted line and a malformed
one with the expected error column. Update the [grammar](../spec.md#a-statements),
[`_statement`](../../dsl_diagram/language.py#L260-L312) and the
[parsed records](../../dsl_diagram/language.py#L61-L103). Check whether
the tokenizer needs new punctuation. Reserving a word can invalidate
existing IDs and kind aliases. Carry the span through resolution and
the [model](../../dsl_diagram/model.py#L284-L362). If the new statement
affects positioning, review [stack eligibility](../../dsl_diagram/_stack.py#L52-L58).

For a project setting, check the [closed schema](../../dsl_diagram/language.py#L562-L567)
and [construction of ProjectConfig](../../dsl_diagram/language.py#L649-L714).
Decide how existing TOML files should behave when the setting is absent.
Exercise both example projects and the [configuration tests](../../tests/test_language.py#L266-L360).

## Tighten a route check

Take the [unrelated-frame example](decisions.md#a-frame-crossing-you-can-reproduce)
as a candidate regression. The current renderer accepts the crossing.
A repair could proceed in this order.

1. Add the small input to [the layout tests](../../tests/test_layout.py).
   Check the path against G's rectangle. Derive the rectangle from
   `scene.frame((1, 0)).rect` so the test survives font changes.
2. Add a control case where the destination is inside G and entry is
   legitimate. Preserve the [nested exchange](../../tests/test_layout.py#L99-L107).
3. In [route construction](../../dsl_diagram/layout.py#L609-L653), keep
   enough information to identify the ancestors of each leg. A `via`
   message can have different ancestors on either side of the bend.
   For a detour, generate alternative waypoints in `_routes` before
   `_merge` combines the segments. Check the first leg still has room
   for its label and pass the complete route to `_validate`. For rejection,
   assert `ROUTE` at the message and a related span for the obstruction.
4. Extend [the integration helper](../../tests/test_examples.py#L66-L103)
   to check the same property independently. Retain the passing examples
   with frame crossings that serve an endpoint.

If the change concerns **placement**, review both
[`_check_placement`](../../dsl_diagram/language.py#L529-L555) and
[`_rows`](../../dsl_diagram/layout.py#L146-L179). If it concerns
**arrowheads**, compare [stack construction](../../dsl_diagram/_stack.py#L291-L303)
and [general construction](../../dsl_diagram/layout.py#L740-L747) before
changing SVG. Both already supply a finished head.

## Check the boundary you changed

Use a focused run while editing. Substitute a file name from the table.

```sh
python -m unittest discover -s tests -p test_layout.py -v
```

| Change | Focused tests |
| --- | --- |
| Syntax, resolution, TOML and spans | [Language](../../tests/test_language.py) |
| Gaps, nested routes, slots and anchors | [Stack](../../tests/test_stack.py) and [general layout](../../tests/test_layout.py) |
| Font metrics, registration or provider results | [Providers](../../tests/test_providers.py) and [injected failures](../../tests/test_layout.py#L189-L225) |
| Markup, IDs, escaping or colour | [SVG](../../tests/test_svg.py) |
| Host options, file preservation or source mapping | [CLI](../../tests/test_cli.py), [Sphinx](../../tests/test_sphinx.py) and [examples](../../tests/test_examples.py) |

For a new **host override**, follow `width` through [Python](../../dsl_diagram/__init__.py#L38-L66),
[CLI flags](../../dsl_diagram/cli.py#L34-L51) and [directive options](../../dsl_diagram/sphinx.py#L283-L328).
Test omission, a valid override and an invalid one. Keep the source of
the setting in the diagnostic so the author knows where to edit.

Finish with the full suite. For a visible change, inspect the generated
SVG at the target column width in both colour schemes. Check that every
number is legible, that the two arrows through the port remain distinct
and that a second inline copy has its own title ID. Record the input,
configuration, fonts and any skipped tests with the result.

## Keep the handbook current

When you change who makes a decision, update the
[architecture map](README.md#how-a-render-fits-together) and the chapter
that explains it. When a fix removes a [known limit](decisions.md), link
the new behaviour to its regression test. For a geometry change, rerun
the worked example with the reference fonts before updating the numbers
or illustrations. Keep the original [layout studies](../examples/README.md)
separate so readers can still compare the design with the implementation.
