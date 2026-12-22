# Providers and text measurement

[Handbook](README.md) · [Layout](layout.md) · [Next – Output](output.md)

Suppose a project wants a rounded store symbol. If it needs an ordinary
box called `store`, add `store = "box"` under `[kinds]`. If the corners
need a different radius, set `radius = 16` under `[kind_styles.store]`.
If an arrow must travel **through** the symbol, the shape also needs to
describe where the arrow can enter, turn and leave. That is a transit.

## How a name reaches Python

In [chess.toml](../examples/chess.toml#L10-L16), `port` selects
`elbow.transit`. The host enables the entry point `elbow`. The installed
[entry point declaration](../../pyproject.toml) points to
[`register`](../../dsl_diagram/elbow.py#L309), which supplies the local
name `transit`. Loading an entry point executes Python in the host
process. Enable only packages you trust.

[`load_registry`](../../dsl_diagram/providers.py) starts with
the [built-ins](../../dsl_diagram/_provider_builtins.py)
`box`, `frame`, `solid` and `dashed`. [Discovery](../../dsl_diagram/_provider_discovery.py)
loads the requested entries, qualifies each local name and checks
**every** project alias against the resulting registry. Removing `via`
from the source still leaves the elbow dependency if the configuration
names it. A missing or ambiguous registration gives
`PROVIDER`. See [the registry tests](../../tests/test_providers.py).

## What the host asks for

The [API 1 protocol](../../dsl_diagram/_provider_api.py) requires
deterministic results. [Registration](../../dsl_diagram/_provider_discovery.py)
checks the role and that all four operations are callable. The role determines
which operations run.

| Role | Operations |
| --- | --- |
| Node | `measure`, `slots`, `paint` |
| Container | `measure`, `paint` |
| Transit | `measure`, `slots`, `route` when used, `paint` |
| Message | Read `dash` |

In [`measure_items`](../../dsl_diagram/_measurement.py), `measure` receives a measured
title, spacing and the messages meeting the element. Each such *incident*
records the edge key, entry or exit sides as applicable, and measured
label. The provider returns minimum sizes and can reserve padding,
protected areas and corridors. A container receives no incidents and its
display title serves as the request's element name.

[`slots`](../../dsl_diagram/_provider_api.py) describes named places
along the perimeter. Layout uses transit slots for routing. An ordinary
node can return an empty plan. The core chooses its attachments.

[`paint`](../../dsl_diagram/_geometry.py) gets final local bounds
and a measured title. A box may have grown since measurement. Centre the
title using the final dimensions and let the host translate the drawing
commands to the page.

## Why fonts belong to layout

The [font loader](../../dsl_diagram/metrics.py) reads the exact
regular and bold files, checks family and weight and records file hashes.
A family name alone cannot reproduce a measurement.

* [Line width](../../dsl_diagram/metrics.py) sums glyph advances
  in font units, includes any ink projecting beyond the first or last
  advance, then scales and rounds up once. Rounding every character
  separately would change the wrap points.
* [Line height](../../dsl_diagram/metrics.py) is at least 20 px,
  at least the type size plus 2 px and large enough for the face's vertical
  extent.
* [Titles and labels](../../dsl_diagram/metrics.py) use different
  faces. By default a title stays on one bold line. A regular label can break at a
  space or before an opening parenthesis following a letter. The number
  stays with the first fragment. An indivisible word can exceed `wrap_px`.

A provider receives the resulting [`TextBlock`](../../dsl_diagram/_text_metrics.py).
Reuse it when painting. Additional text supplied by a provider carries
its own declared width.
The host does not measure that text again. The ordinary
[glyph checks](../../dsl_diagram/metrics.py) reject missing
glyphs and characters requiring unsupported shaping, including combining
marks and right-to-left text.

## The elbow in local coordinates

The [Opening Explorer tour](walkthrough.md#find-the-bend) gives the final
page coordinates. Work backwards to see the contract. The transit joins
its west and south edges in either direction. Its [measurement](../../dsl_diagram/elbow.py)
protects a title band and leaves a pocket for a label entering from the
west. A label arriving from the south goes outside, to the left of its lane.

The [south slot](../../dsl_diagram/elbow.py) is fixed at the
minimum width minus 16 px, then 24 px further left for each subsequent
incident. With a minimum width of 154, e3 gets x = 138 and e4 gets
x = 114. West slots give lower bounds on y. The [layout sweep](layout.md#how-opening-explorer-combines-the-rules)
chooses the actual offsets. In a 154 × 224 port,
[`route`](../../dsl_diagram/elbow.py) receives both messages
together and returns these local paths.

```text
e3   (0, 128) → (138, 128) → (138, 224)
e4   (114, 224) → (114, 144) → (0, 144)
```

To implement another transit, trace the [request records](../../dsl_diagram/_provider_api.py)
alongside the [elbow tests](../../tests/test_providers.py).

1. In `slots(SlotRequest)`, use the measurement and incidents to return
   a `SlotPlan` containing an entry and exit per message. Give each slot
   a name, edge key, side, use and allowed offset range. Equal low and
   high values fix a position.
2. In `route(RouteRequest)`, read the allocated bounds, named offsets,
   reserved labels and forbidden rectangles. For e3, `e3.west.entry`
   gives y = 128 and `e3.south.exit` gives x = 138. Join (0, y) to
   (x, y) to (x, height). Use the allocated height, which can exceed
   the minimum. Reverse the traversal for a south entry.
3. Return a tuple of passages, one per edge. For example, the e3 entry
   is `Passage(3, (PassageCandidate(points, request.labels[3]),))`.
   The unit test supplies a 232 px high box. The generated example
   above supplies 224 px, so the last y differs.

The upper track must turn further right or the two passages cross.
A conflict here returns `RouteConflict` and becomes `ROUTE`. A declared unsupported pair fails as `ROUTE` before measurement.
The built-in elbow also accepts the mirrored turn and straight west/east.
A legacy provider with no declaration may throw during measurement,
which becomes `PLUGIN`.

## Try a small extension

The [fixture package](../../tests/fixtures/provider_pkg) installs two
versions of the same API 1 gateway alongside deliberately broken entries.
In a fresh checkout after creating the starter, install it into the
checkout environment. Use that environment's interpreter directly for
the experiment so a project sync cannot prune the fixture.

```sh
uv pip install --no-deps tests/fixtures/provider_pkg
```

Copy `demo/diagram.toml` to `demo/gateway.toml`. Under `[kinds]` add
`gateway = "legacy_gateway.transit"`. Under `[kind_styles.gateway]`
set `stroke = "ink"`. With the installed CLI run this title-only file
as `demo/gateway.diagram`.

```text
group "Edge" across {
    browser = component "Browser"
    gw = gateway "API gateway"
}
orders = component "Orders"
orders under gw
browser -> orders "POST /orders" via gw
```

```sh
dsl-diagram demo/gateway.diagram --config demo/gateway.toml --provider legacy_gateway --alt "Browser submits an order through the gateway" -o demo/gateway.svg
```

The [legacy entry](../../tests/fixtures/provider_pkg/src/gateway_fixtures/legacy.py)
uses the resolved token colour. Adding `"Public"` after the gateway title
gives `KIND`. Separately, adding `radius = 16` to its kind style gives
`CONFIG` at the setting. Switch both mapping and CLI provider name to
`rich_gateway` (keep `.transit` in the mapping). Both edits now work.

The [rich implementation](../../tests/fixtures/provider_pkg/src/gateway_fixtures/rich.py)
declares `content` and `styles` and explicitly lists both directions of
west/south in `passages`. Include subtitle height and the content gap in
the protected header. Use the measured blocks from `request.content`,
`request.title`, `request.spacing` and the resolved `request.style`.
Paint the same blocks through `text_lines`. Preserve text roles, use
`Paint.HEADER` and `Paint.DIVIDER` for distinct header fills and dividers
where drawn, and allow for additional commands when content changes.
The [token rules](../../dsl_diagram/_svg_style.py) bind `Paint.FILL` to
fill, `LINE` to stroke, `INK` to text colour, `PAPER` to the canvas,
`HEADER` to header fill, `DIVIDER` to divider colour and `NONE` to no
paint. A legacy divider drawn with `LINE` follows stroke colour.
The built-in frame paints `FILL` once a style sets its fill and `PAPER`
otherwise. For a custom frame, `FILL` without a set fill is `paper`.
See [capability tests](../../tests/test_provider_capabilities.py).

## Where to check your own results

Follow the request into [`_provider_calls`](../../dsl_diagram/_provider_calls.py),
imported as `checked` in layout and geometry. Each operation looks up the
provider and checks the result before the caller uses it. For example,
[`checked.measure`](../../dsl_diagram/_provider_calls.py) passes
the incidents to [`check_measure`](../../dsl_diagram/_provider_checks.py).
If a corridor names an unrelated edge, layout stops before asking for
slots. The error points to the element. As geometry builds the scene,
it checks [paint commands and dash patterns](../../dsl_diagram/_provider_calls.py).

A malformed result gives `PLUGIN` with the provider, operation, reason
and source location. For example, two passages for e4 in [Opening
Explorer](../examples/opening.diagram#L22) point to line 22 and cite
the port on line 7. If the check cannot tie a malformed result to one
edge, it points to the first message through the port, on line 21.
The [operation wrapper](../../dsl_diagram/_provider_calls.py)
passes through a provider's `DiagramError` and chains other exceptions
as the cause of a `PLUGIN` error. Keep all diagnostics when handling a
`DiagramError` from a provider.

Check these values before returning them.

* **Measurement.** Supply nonnegative integer minima and `Insets` for
  padding. Keep protected regions, corridors and pockets inside the
  minimum box. Use incident edge IDs for corridors and external labels.
* **Slots.** Give each slot a unique name and the correct side. Use
  `END` for an endpoint and one `ENTRY` and one `EXIT` per passage.
  Use integer offsets with `0 <= low <= high`. The upper bound can
  exceed the minimum box size. Equalities must name slots in the plan.
  Respect same-side separation and opposite-side equalities.
  Contradictory plans are `PLUGIN`. A valid plan blocked by the
  surrounding layout gives `ROUTE`.
* **Routes.** Return exactly one passage per transit edge with at least
  one ordered candidate. The [checks](../../dsl_diagram/_provider_checks.py)
  reject malformed candidates even if unused. Meet the assigned slots,
  protected regions and reserved label pocket. [Search](layout.md#when-a-bypass-fits)
  can retry a later valid alternative.

* **Paint.** Keep commands inside the final bounds. A stroked rectangle
  must leave positive width and height after subtracting the actual stroke width.
  Use `start`, `middle` or `end` for text anchors and a boolean for `bold`.
  Dash patterns, including a message provider's `dash`, are tuples of
  positive integers. Use `()` for a solid default. A message style can
  override the provider's pattern. Both `-->` and `--` replace a solid
  result with `(7, 4)`. The core draws arrowheads for `->` and `-->`.

If a passage is blocked, return a `RouteConflict` with a nonempty tuple
of edge IDs through this transit, a reason and nonnegative extra space
requirements. [`_Router._passages`](../../dsl_diagram/_routing.py) reports
a valid conflict as `ROUTE` and includes the requested space in the
diagnostic. Positive space requests allow one growth retry per transit per choice. An empty edge list or an edge
that misses the transit gives `PLUGIN`.

See the [checked call tests](../../tests/test_provider_calls.py),
[malformed result tests](../../tests/test_provider_validation.py)
and [transit failure tests](../../tests/test_examples.py)
for what the author sees. Continue to [output and diagnostics](output.md).
