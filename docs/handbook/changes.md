# Making and checking a change

[Handbook](README.md) · [Decisions and limits](decisions.md) · [Opening Explorer](walkthrough.md)

Begin with one sentence describing what the reader should see. For
example, “the reply stays inside the request's bend when I rename the
service”. That gives you two checks. The bend order must be right on the
original input and the coordinates must survive the rename. Both appear
in [the Opening Explorer test](../../tests/test_examples.py).

## Establish a baseline

From the repository root, use [uv](https://docs.astral.sh/uv/getting-started/installation/)
with Python 3.11 or newer. Include the `sphinx` extra for the full suite.
The `--locked` flag makes a stale lockfile an error.

Use the [root commands](../../README.md#development). The snippet check
needs uv, the Sphinx extra and access to cached build requirements or
a network connection. It stages commands in disposable copies. Use
`--consumer` on the checker for the additional Git lock, wheel and
editable consumer rehearsal with network access. Graphviz `dot` and
Mermaid `mmdc` are optional historical checks. Review their skips
separately from the portable diagrams. The checker never invokes itself.
Run the full suite separately as shown in the README. The checker
runs the focused test commands, checks each executable fence against a
reviewed fingerprint, and reports the source line of changed commands.
When editing a recipe, review the arguments and update `REVIEWED` in
[the checker](../examples/check_snippets.py) with the new digest.

Read the skip messages. For the reference run, point
`DSL_DIAGRAM_FONTS` at the directory containing `arial.ttf`, `arialbd.ttf`,
`consola.ttf` and `consolab.ttf` matching [the recorded hashes](../examples/metrics.json).
On Windows the helper checks the system Fonts directory automatically.

The [test helper](../../tests/reference_fonts.py) uses only the directory
named by a nonempty `DSL_DIAGRAM_FONTS`. Otherwise it tries
`docs/examples/fonts/`, then `%WINDIR%/Fonts` when available. All faces
needed for a case must match in one directory. Arial and Consolas are
checked independently. A skip names the missing or mismatched files.

To exercise portable coverage, point the variable at an empty directory.
The bundled Lato pair still exercises rendering, font cache reuse and
replacement, and wrong-family errors. For an exact reference run install
the Sphinx extra, supply all four matching faces and check for zero skips.
This lookup applies only to tests. A real render reads paths from TOML.

## Update dependencies and check the package

Keep supported ranges in [pyproject.toml](../../pyproject.toml).
Refresh the lock after metadata changes, review [uv.lock](../../uv.lock)
including markers and optional dependencies, and run the full suite.

```sh
uv lock --check
uv build
```

Inspect both archives in `dist/` for all modules and the six
[starter files](../../dsl_diagram/starter_data). Install the wheel in
fresh environments outside the checkout with and without the Sphinx
extra. Check the import location, elbow discovery, offline starter and
[width fix](../../README.md#fit-one-diagram), then build a strict site.
Keep the [consumer rehearsal](../authoring.md#move-an-existing-site)
separate from any release.

## Find the first wrong value

For a quick inspection without installing fonts, the layout tests
provide [a small in-memory profile](../../tests/test_layout.py).
Use the project interpreter from the repository root.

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
| Failure before the first line is read | Config path, selected faces and all kind mappings | [Pipeline order](../../dsl_diagram/__init__.py) |
| A name resolves to the wrong shape | Kind, role and provider in the resolved element | [Model](model.md#what-resolution-adds) |
| Adding a frame breaks a working arrow | Common frame, row indices and intervening borders | [Layout](layout.md) |
| `WIDTH` after editing text | Number prefix, measured lines and which gap owns the label | [Reflow](walkthrough.md#why-a-longer-label-fits-a-narrower-page) |
| `PLUGIN` on a transit | Operation, primary and related spans, then `error.__cause__` | [Provider checks](providers.md#where-to-check-your-own-results) |
| Correct route but wrong-looking SVG | Shaft, head, rectangle inset, font availability and instance IDs | [Output](output.md#inspect-the-svg) |

## Change the vocabulary or grammar

For a synonym, add a mapping under `[kinds]`. For example, add
`worker = "box"` to a copy of [build.toml](../examples/build.toml)
and point `regular` and `bold` at the Consolas files. Change `job` to
`worker` in the input. Keep the ID and title. The
[alias test](../../tests/test_language.py) covers resolution.
Compare the two scenes to check that the rectangle and message endpoints
also stay the same.

For a new statement, write a minimal accepted line and a malformed
one with the expected error column. Update the [grammar](../spec.md#a-statements),
[`_statement`](../../dsl_diagram/_parser.py#L433) and the
[parsed records](../../dsl_diagram/_parser.py). Check whether
the tokenizer needs new punctuation. Test a change to the
[identifier rules](../../dsl_diagram/_lexical.py) with both a
declaration and a TOML alias. Carry the span through
[resolution](../../dsl_diagram/_resolution.py) and the
[model](../../dsl_diagram/_diagram.py). If the new statement
affects positioning, review [`_bypassable`](../../dsl_diagram/_topology.py).

For a project setting, check the [closed schema](../../dsl_diagram/_project_toml.py),
the [loader](../../dsl_diagram/_project_toml.py) and the
[`ProjectConfig` fields](../../dsl_diagram/_project.py).
Decide how existing TOML files should behave when the setting is absent.
Exercise both example projects and the [configuration tests](../../tests/test_language.py).

## Tighten a route check

1. Pair a rejected route with a legal one. In the [border example](decisions.md#which-borders-can-a-leg-cross),
   expect `ROUTE` at the message and a related span for G. Keep the
   control where entry into L succeeds.
2. Check the geometry independently. The [frame tests](../../tests/test_frame_safety.py)
   use the placed rectangles. Repeat a [vertical flow](../../tests/test_composition.py)
   at the root and inside one and two frames.
3. Keep each leg's endpoints in [`_Router.routes`](../../dsl_diagram/_routing.py).
   A transit can change ancestry at the bend. Check crossings in
   [`_check_frames`](../../dsl_diagram/_geometry.py) and label
   projection on the first segment. Check the [shaft and head](../../dsl_diagram/_geometry.py)
   against the SVG.

For a **width change**, calculate the expected edges before rendering.
Test the exact cap and its neighbours. Trace the limiting titles, labels,
channels and anchors through [`width_limits`](../../dsl_diagram/_horizontal.py).
[`bounds`](../../dsl_diagram/_causes.py) keeps the causes tied at each end.
Rerender with any suggested setting and compare dimensions. Keep a case
where no trial fits and a success that never calls the advice search.

## Check the boundary you changed

Use a focused run while editing. Substitute a file name from the table.

```sh
uv run --locked --extra sphinx python -m unittest discover -s tests -p test_layout.py -v
```

| Change | Focused tests |
| --- | --- |
| Shared records, syntax, resolution, TOML and spans | [Model](../../tests/test_model.py) and [language](../../tests/test_language.py) |
| Rows, leg classification and bypass groups | [Topology](../../tests/test_topology.py) and [stack](../../tests/test_stack.py) |
| Gaps, nested routes, slots and anchors | [Composition](../../tests/test_composition.py) and [layout](../../tests/test_layout.py) |
| Width and wrap suggestions | [Fitting](../../tests/test_fitting.py) and [advice](../../tests/test_advice.py) |
| Packaged starter and copy command | [Starter](../../tests/test_starter.py) |
| Font metrics, registration or provider results | [Providers](../../tests/test_providers.py), [checked calls](../../tests/test_provider_calls.py) and [malformed results](../../tests/test_provider_validation.py) |
| Markup, IDs, escaping or colour | [SVG](../../tests/test_svg.py) |
| Host options, file preservation or source mapping | [CLI](../../tests/test_cli.py), [Sphinx](../../tests/test_sphinx.py) and [examples](../../tests/test_examples.py) |

For a new **host override**, follow `wrap_px` through [Python](../../dsl_diagram/__init__.py),
[CLI flags](../../dsl_diagram/cli.py) and [directive options](../../dsl_diagram/sphinx.py).
Test omission, valid and invalid values, then a second call or fence
that inherits the project value. Include the setting's source in
the diagnostic so the author knows where to edit.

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
