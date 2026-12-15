# Making and checking a change

[Handbook](README.md) · [Decisions and limits](decisions.md) · [Opening Explorer](walkthrough.md)

Begin with one sentence describing what the reader should see. For
example, “the reply stays inside the request's bend when I rename the
service”. That gives you two checks. The bend order must be right on the
original input and the coordinates must survive the rename. Both appear
in [the Opening Explorer test](../../tests/test_examples.py#L184-L203).

## Establish a baseline

From the repository root, use [uv](https://docs.astral.sh/uv/getting-started/installation/)
with Python 3.11 or newer. Include the `sphinx` extra for the full suite.
The `--locked` flag makes a stale lockfile an error.

```sh
uv sync --locked --extra sphinx
uv run --locked --extra sphinx python -m unittest discover -s tests -v
uv run --locked --extra sphinx python -m unittest discover -s tests -p test_examples.py -v
uv run --locked python docs/examples/check.py
uv lock --check
```

To check the library and CLI without Sphinx or MyST, run the commands below.
`uv sync` removes packages outside the selected dependencies. To keep a full
environment alongside the minimal one, set `UV_PROJECT_ENVIRONMENT` to
a new directory such as `.venv-base` in a separate shell before running
both commands.

```sh
uv sync --locked
uv run --locked python -m unittest discover -s tests -v
```

Expect Sphinx and MyST tests to skip in the minimal environment. To check
a particular interpreter, add `--python 3.11` or `--python 3.13` after
`--locked` on both commands. Use a separate environment for each version.

Read the skip messages. For the reference run, point
`DSL_DIAGRAM_FONTS` at the directory containing `arial.ttf`, `arialbd.ttf`,
`consola.ttf` and `consolab.ttf` matching [the recorded hashes](../examples/metrics.json).
For example, in PowerShell, if Windows has the matching files, run

```powershell
$env:DSL_DIAGRAM_FONTS = Join-Path $env:WINDIR Fonts
uv run --locked --extra sphinx python -m unittest discover -s tests
```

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

The separate command `uv run --locked python docs/examples/check.py` checks the
[hand-drawn studies](../examples/check.py#L1-L14). Use
`test_examples.py` to exercise the renderer.

## Update dependencies and check the package

Keep supported version ranges in [pyproject.toml](../../pyproject.toml).
After changing a range, run `uv lock`. To update one dependency within its
range, use `uv lock --upgrade-package fonttools`, substituting the package
you want to upgrade. Review the [lockfile](../../uv.lock) diff, including
Python version markers and the optional Sphinx dependencies. Run both
test configurations above and commit the lockfile with any metadata changes.

Run `uv build` to create a source archive and wheel in `dist/`. The build
uses setuptools in an isolated environment. Check both archives for all
Python modules and the six [starter files](../../dsl_diagram/starter_data),
including both Lato fonts, the licence and the source notes.

From outside the checkout, create a fresh environment with `uv venv`.
Activate it and run `uv pip install "<wheel-path>"` with the path to the new
wheel. Confirm that `dsl_diagram.__file__` points inside the environment,
Sphinx is absent and the `elbow` entry point loads. Repeat the
[starter](../../README.md#render-your-first-diagram) and
[narrow render](../../README.md#fit-one-diagram) offline using the installed
commands directly. Expect 382 × 216 and 340 × 256 respectively. In a second
environment with pip, run `python -m pip install "<wheel-path>[sphinx]"`
and verify that `import dsl_diagram.sphinx, myst_parser` succeeds.

## Find the first wrong value

For a quick inspection without installing fonts, the layout tests
provide [a small in-memory profile](../../tests/test_layout.py#L31-L56).
Start `uv run --locked python` from the repository root.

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
| Failure before the first line is read | Config path, selected faces and all kind mappings | [Pipeline order](../../dsl_diagram/__init__.py#L188-L222) |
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
[alias test](../../tests/test_language.py#L155-L162) covers resolution.
Compare the two scenes to check that the rectangle and message endpoints
also stay the same.

For a new statement, write a minimal accepted line and a malformed
one with the expected error column. Update the [grammar](../spec.md#a-statements),
[`_statement`](../../dsl_diagram/_parser.py#L233-L285) and the
[parsed records](../../dsl_diagram/_parser.py#L34-L83). Check whether
the tokenizer needs new punctuation. Test a change to the
[identifier rules](../../dsl_diagram/_lexical.py#L5-L23) with both a
declaration and a TOML alias. Carry the span through
[resolution](../../dsl_diagram/_resolution.py#L42-L188) and the
[model](../../dsl_diagram/_diagram.py#L43-L112). If the new statement
affects positioning, review [`_bypassable`](../../dsl_diagram/_topology.py).

For a project setting, check the [closed schema](../../dsl_diagram/_project_toml.py#L28-L33),
the [loader](../../dsl_diagram/_project_toml.py#L121-L192) and the
[`ProjectConfig` fields](../../dsl_diagram/_project.py#L25-L61).
Decide how existing TOML files should behave when the setting is absent.
Exercise both example projects and the [configuration tests](../../tests/test_language.py#L385-L482).

## Tighten a route check

1. Pair a rejected route with a legal one. In the [border example](decisions.md#which-borders-can-a-leg-cross),
   expect `ROUTE` at the message and a related span for G. Keep the
   control where entry into L succeeds.
2. Check the geometry independently. The [frame tests](../../tests/test_frame_safety.py)
   use the placed rectangles. Repeat a [vertical flow](../../tests/test_composition.py)
   at the root and inside one and two frames.
3. Keep each leg's endpoints in [`_Router.routes`](../../dsl_diagram/_routing.py).
   A transit can change ancestry at the bend. Check crossings in
   [`_check_frames`](../../dsl_diagram/_geometry.py#L243-L274) and label
   projection on the first segment. Check the [shaft and head](../../dsl_diagram/_geometry.py#L88-L99)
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

For a new **host override**, follow `wrap_px` through [Python](../../dsl_diagram/__init__.py#L40-L71),
[CLI flags](../../dsl_diagram/cli.py#L35-L56) and [directive options](../../dsl_diagram/sphinx.py#L297-L352).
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
