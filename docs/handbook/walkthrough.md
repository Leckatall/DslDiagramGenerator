# Opening Explorer, from two lines to two arrows

[Handbook](README.md) · [Architecture](README.md#how-a-render-fits-together) · [Language and model](model.md)

In [Opening Explorer](../examples/opening.diagram), a change of chess
position starts a seven-message lookup. Follow the request to the service
and its reply. Both arrows turn inside the same box. How can you tell
which part of the renderer chose those turns?

The reference render here uses the recorded Arial pair and `739c884`.
The [portable alternative](../authoring.md) uses Lato.

## Read the exchange

These are [lines 21 and 22](../examples/opening.diagram#L21-L22).

```text
results -> adapter "explore(position)" via port
adapter -> results "explored(position)" notification via port
```

```mermaid
sequenceDiagram
    participant R as ExplorerSession
    participant A as LichessExplorerService
    R->>A: 3. explore(position)
    A-->>R: 4. explored(position)
```

There are two participants in this exchange. The third name, `port`, tells
the renderer where to take each arrow on its way between them. Look back at
[line 7](../examples/opening.diagram#L7), `port = port "OpeningExplorer"`.
The first `port` names this element. The second selects a kind, which
[chess.toml](../examples/chess.toml#L10-L16) maps to `elbow.transit`.
The name printed on the box is `OpeningExplorer`.

The [parser](../../dsl_diagram/_parser.py) keeps the endpoints,
label, optional kind, `via` and source location together. The
[resolver](../../dsl_diagram/_resolution.py) looks up the names and
numbers messages in source order. We use **e3** and **e4** for the resulting
integer keys 3 and 4.

| Source | Parsed kind | Resolved kind and style | Route in message order |
| --- | --- | --- | --- |
| 21 | omitted | `call` → `solid` | `results` → `port` → `adapter` |
| 22 | `notification` | `notification` → `dashed` | `adapter` → `port` → `results` |

Numbering in the picture is a separate choice. With `numbered = true`,
[`measure_label`](../../dsl_diagram/metrics.py) includes the
number when measuring the text. For e3 the first line reads `3. explore`
and the second reads `(position)`.

## Find the bend

Start in [`_Layout.run`](../../dsl_diagram/layout.py).
[`plan_topology`](../../dsl_diagram/_topology.py) splits each route at
`port` into two legs and marks the first as owning the label.
[`plan_labels`](../../dsl_diagram/_measurement.py) decides where it goes.
For e3 that leg runs right into the port, which reserves space for the
label inside it. For e4 it runs up from the service, with the label on
its left.

![Four views of the boxes, routes, labels and lane axes for the two arrows](figures/passage.svg)

*Read across each row. In the last panel, the upper horizontal line turns
further to the right. That puts the reply inside the request's bend and
keeps the arrows apart.*

Layout chooses where the arrows meet the port's left and bottom edges.
[`ElbowTransit.route`](../../dsl_diagram/elbow.py) joins those
points inside the port. It works in local coordinates, with zero at the
port's top left. In the reference render that corner is at **(496, 178)**
on the page. Values of x increase to the right and y increases downwards.

The lane axes in the figure mark the centres of the vertical lines.
The [elbow slots](providers.md#the-elbow-in-local-coordinates) put e3
16 px from the port's right edge and e4 another 24 px inwards. The
[layout sweep](layout.md#how-opening-explorer-combines-the-rules)
leaves room for the request label and puts the reply 16 px below
the request's horizontal line.

| Edge | Bend inside the port | Complete route in scene coordinates, including the tip |
| --- | --- | --- |
| e3 | (138, 128) | (468, 306) → **(634, 306)** → (634, 547) |
| e4 | (114, 144) | (610, 547) → **(610, 322)** → (468, 322) |

For e3, add 138 to 496 and 128 to 178. That gives the page bend at
(634, 306). Before that translation,
[`checked.transit_passages`](../../dsl_diagram/_provider_calls.py)
checks that e3 enters at (0, 128) and leaves at (138, 224).
[`_Router._passages` and `_Router.routes`](../../dsl_diagram/_routing.py)
translate the accepted points, join them to the outside legs and remove
redundant points along straight lines. Each message now has one continuous
route. The [identity test](../../tests/test_examples.py) renames
the elements and checks that the boxes and routes stay put.

## Match the scene to the SVG

Search the generated SVG for `data-edge="3"`. The group also carries
`data-source="results"`, `data-target="adapter"` and `data-via="port"`.
Here are the two shapes inside it, before the label.

```xml
<path class="shaft stroke-line fill-none w2" d="M468 306L628 306A6 6 0 0 1 634 312L634 537"/>
<polygon class="head fill-line" points="634,547 629,537 639,537"/>
```

Why does the line stop at 537? The last 10 px belong to the arrowhead.
[`_Writer.edge`](../../dsl_diagram/svg.py) writes the shortened
`shaft` and the `head` as a polygon. Its first vertex is
the tip at y = 547. The same split on e4 leaves the shaft ending at
x = 478 and the tip at x = 468. Look for `stroke-dasharray="7 4"` on
that return shaft. [`arrow`](../../dsl_diagram/_geometry.py)
ends each arrow shaft at the base of its head. A [line without a head](../site/language/messages.md#lines-without-a-head)
runs to the endpoint.

The bend at (634, 306) is drawn as a 6 px arc. The shaft runs to
(628, 306), curves to (634, 312) and continues down. `edge.shaft` still
lists the square corner, and `edge.radii` is `(6,)`, one radius per turn.
[`fit_turns`](../../dsl_diagram/_geometry.py) gives each turn the
message's `turn_radius`, shrunk until the curve fits its segments and
clears every label, box, frame border and line. A shaft whose turns are
all square stays a `polyline` with the points of `edge.shaft`. Set
`turn_radius = 0` under `[role_styles.message]` to draw every route that way.

## Why a longer label fits a narrower page

The [width test](../../tests/test_examples.py) tries the original
at 693 and 692 px. Both give the same 692 × 755 scene. At 691 px the
renderer raises `WIDTH`. Now insert two words in the
[first message](../examples/opening.diagram#L19), changing
`Announces position change` to `Announces a new position change`.
The same 691 px limit succeeds.

Two settings explain this. [`wrap_px = 112`](../examples/chess.toml#L1-L8)
sets the target for each line of label text. [`wrap`](../../dsl_diagram/metrics.py)
takes as much as fits at each permitted break. The page `width` is a cap
checked [after placement](../../dsl_diagram/_geometry.py).
Lowering the cap leaves the line breaks in the requested drawing fixed.

| First label, in line order | Measured line widths | Label box |
| --- | --- | --- |
| `1. Announces` / `position change` | 92, **106** px | 106 × 40 px |
| `1. Announces a` / `new position` / `change` | **105**, 84, 50 px | 105 × 60 px |

The widest line sets the label width. Here e1 sets the gap between
ExplorePosition and the Sessions frame. With [16 px of clearance](../../dsl_diagram/_provider_api.py),
the gap shrinks from 122 to 121 px. The Sessions frame, the port and
the Data frame all move one pixel left with their contents. The extra
line pushes both bends down 20 px. You can check
the effect on e3 alone, whose bend moves from (634, 306) to (633, 326).

![Original scene above the longer three-line version, with the first label highlighted](figures/reflow.svg)

*The generated scenes measure 692 × 755 and 691 × 775 px with the reference
fonts. The [design sketches](../examples/README.md#inputs-and-observed-results)
measure 692 × 760 and 691 × 780 px. Use the generated scenes for coordinate
comparisons. For the longer message the [test](../../tests/test_examples.py)
checks that e1 takes three lines and the drawing grows taller. The exact
height of 775 px here is a measurement.*

## Keep the original words

At 691 px the [width check](../../dsl_diagram/_geometry.py)
reports a shortfall of 1 px. Follow the related location at
`opening.diagram:19:20` to the limiting label. Keep its words and change just this
diagram's target from [112](../examples/chess.toml#L8) to 105 px.
From `docs/examples`, with the Arial paths set in `chess.toml`, run

```sh
uv run --locked dsl-diagram opening.diagram --config chess.toml --provider elbow --width 691 --wrap-px 105 --alt "Session requests opening statistics through OpeningExplorer." -o lookup.svg
```

In Python pass `width=691, wrap_px=105`. In the [first fence](../examples/page.md)
replace the width line with these two lines.

```text
:width: 691
:wrap-px: 105
```

With the same cap, the result is **683 × 775**. Only e1 rewraps.
The total across the seven labels rises from 14 lines to 15.
The [reference test](../../tests/test_examples.py) checks exact
dimensions for both the original (692 × 755) and this suggested setting
(683 × 775).

How does the renderer know the change fits? On `WIDTH` the
[advice search](../../dsl_diagram/_advice.py) tries up to eight
distinct sets of line breaks. It starts with smaller wrap targets derived
from the cited labels, then considers other labels. Each trial runs
up to 16 layouts with the same cap. The first fit supplies the suggestion.
An unsuccessful search leaves the original error. Other settings may
still work, and narrower wrapping cannot split a node title or a single word.

An initial failure writes no SVG. The suggestion names the option
that supplied the current target, even if you explicitly passed 112.
It cites the TOML only when the project supplied that target. The
override leaves the next call or fence free to inherit the project value.

## Reproduce the checks

After [setting up the reference fonts](changes.md#establish-a-baseline),
run this from the repository root.

```sh
uv run --locked --extra sphinx python -m unittest discover -s tests -p test_examples.py -v
```

Look for `test_opening_transit_and_identity` and `test_opening_width_and_reflow`.
If these tests skip, check the [reference font setup](changes.md#establish-a-baseline).
They require both matching Arial faces. The tests prepare temporary
configurations for those paths.

Continue with [layout](layout.md) for the spacing calculation,
[providers](providers.md) for the turn inside the port or [output](output.md)
for the SVG and its hosts.
