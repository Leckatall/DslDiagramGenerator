# Providers and text measurement

[Handbook](README.md) · [Layout](layout.md) · [Next – Output](output.md)

Suppose a project wants a rounded store symbol. If it needs an ordinary
box called `store`, add `store = "box"` under `[kinds]`. If the corners
need a different radius, change the painting through a node provider.
If an arrow must travel **through** the symbol, the shape also needs to
describe where the arrow can enter, turn and leave. That is a transit.

## How a name reaches Python

In [chess.toml](../examples/chess.toml#L10-L16), `port` selects
`elbow.transit`. The host enables the entry point `elbow`. The installed
[entry point declaration](../../pyproject.toml#L19-L20) points to
[`register`](../../dsl_diagram/elbow.py#L207), which supplies the local
name `transit`. Loading an entry point executes Python in the host
process. Enable only packages you trust.

[`load_registry`](../../dsl_diagram/providers.py#L180-L270) starts with
`box`, `frame`, `solid` and `dashed`. It checks the requested names,
loads each descriptor and checks **every** project alias against the
result. Removing `via` from the source still leaves the elbow dependency
if the configuration names it. A missing or ambiguous registration gives
`PROVIDER`. See [the registry tests](../../tests/test_providers.py#L292-L373).

## What the host asks for

The [API 1 protocol](../../dsl_diagram/model.py#L818-L844) requires
deterministic results. [Registration](../../dsl_diagram/providers.py#L283-L303)
checks the role and that all four operations are callable. Which ones
run depends on the role and the layout path.

| Role | Plain stack | General layout |
| --- | --- | --- |
| Node | `measure`, `paint` | `measure`, `slots`, `paint` |
| Container | No frames | `measure`, `paint` |
| Transit | Uses general layout | `measure`, `slots`, `route` when used, `paint` |
| Message | Read `dash` | Read `dash` |

[`measure`](../../dsl_diagram/layout.py#L212-L240) receives a measured
title, spacing and the messages meeting the element. Each such *incident*
records the edge key, entry or exit sides as applicable, and measured
label. The provider returns minimum sizes and can reserve padding,
protected areas and corridors. A container receives no incidents and its
display title serves as the request's element name.

[`slots`](../../dsl_diagram/model.py#L740-L762) describes named places
along the perimeter. The general path currently uses transit slots for
routing. An ordinary node's plan passes a type check, then the core
chooses the attachments. The [stack](../../dsl_diagram/_stack.py#L83-L91)
uses only the minimum dimensions and rounds odd widths up to even.

[`paint`](../../dsl_diagram/layout.py#L668-L690) gets final local bounds
and a measured title. A box may have grown since measurement. Centre the
title using the final dimensions and let the host translate the drawing
commands to the page.

## Why fonts belong to layout

The [font loader](../../dsl_diagram/metrics.py#L48-L144) reads the exact
regular and bold files, checks family and weight and records file hashes.
A family name alone cannot reproduce a measurement.

* [Line width](../../dsl_diagram/metrics.py#L175-L183) sums glyph advances
  in font units, includes any ink projecting beyond the first or last
  advance, then scales and rounds up once. Rounding every character
  separately would change the wrap points.
* [Line height](../../dsl_diagram/metrics.py#L168-L172) is at least 20 px,
  at least the type size plus 2 px and large enough for the face's vertical
  extent.
* [Titles and labels](../../dsl_diagram/metrics.py#L186-L253) use different
  faces. A title stays on one bold line. A regular label can break at a
  space or before an opening parenthesis following a letter. The number
  stays with the first fragment. An indivisible word can exceed `wrap_px`.

A provider receives the resulting `TextBlock`. Reuse it when painting.
Additional text supplied by a provider carries its own declared width.
The host does not measure that text again. The ordinary
[glyph checks](../../dsl_diagram/metrics.py#L255-L281) reject missing
glyphs and characters requiring unsupported shaping, including combining
marks and right-to-left text.

## The elbow in local coordinates

The [Opening Explorer tour](walkthrough.md#find-the-bend) gives the final
page coordinates. Work backwards to see the contract. The transit joins
its west and south edges in either direction. Its [measurement](../../dsl_diagram/elbow.py#L83-L127)
protects a title band and leaves a pocket for a label entering from the
west. A label arriving from the south goes outside, to the left of its lane.

The [south slot](../../dsl_diagram/elbow.py#L129-L140) is fixed at the
minimum width minus 16 px, then 24 px further left for each subsequent
incident. With a minimum width of 154, e3 gets x = 138 and e4 gets
x = 114. West slots give lower bounds on y. The [layout sweep](layout.md#how-opening-explorer-combines-the-rules)
chooses the actual offsets. In a 154 × 224 port,
[`route`](../../dsl_diagram/elbow.py#L142-L189) receives both messages
together and returns these local paths.

```text
e3   (0, 128) → (138, 128) → (138, 224)
e4   (114, 224) → (114, 144) → (0, 144)
```

To implement another transit, trace the [request records](../../dsl_diagram/model.py#L735-L809)
alongside the [elbow tests](../../tests/test_providers.py#L483-L508).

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
A conflict here returns `RouteConflict` and becomes `ROUTE`. An unsupported
pair of sides fails earlier in [`_sides`](../../dsl_diagram/elbow.py#L73-L80)
with a Python exception, which the host reports as `PLUGIN`.

## Try a small extension

In an installable package exposing a module called `acme`, reuse the
[built-in box](../../dsl_diagram/providers.py#L79-L103) and change its
corner radius from 8 to 16 px.

```python
from dataclasses import replace
from dsl_diagram.model import ProviderDescriptor
from dsl_diagram.providers import BoxProvider

class Store(BoxProvider):
    def paint(self, request):
        box, title = super().paint(request)
        return replace(box, radius=16), title

def register():
    return ProviderDescriptor(api=1, providers={"store": Store()})
```

In that package's `pyproject.toml`, register the factory.

```toml
[project.entry-points."dsl_diagram.providers"]
acme = "acme:register"
```

Install the package into the renderer's environment. For a separate
test config, copy [chess.toml](../examples/chess.toml), set valid font
paths and replace the `port` mapping with `store = "acme.store"`. Save it
as `store.toml`. Exercise both dispatch paths.

```python
from dsl_diagram import render

for body in ['s = store "Stock"', 'group "Shelf" {\ns = store "Stock"\n}']:
    result = render(body, config="store.toml", providers=["acme"], alt="Stock")
    node = result.geometry.node("s")
    assert node.provider == "acme.store"
    assert node.commands[0].radius == 16
```

Both cases passed with the reference Arial files, first with an
in-memory entry point and then with the example packaged and installed
in a temporary directory. The example depends on the current
`BoxProvider.paint` returning a rectangle followed by a title. Keep the assertions when upgrading.

## Where to check your own results

The [operation wrapper](../../dsl_diagram/providers.py#L323-L333) retains
the cause of a provider exception. [Result checks](../../dsl_diagram/providers.py#L336-L402)
run afterwards. They cover non-negative sizes, regions inside the minimum
box, orthogonal passages inside final bounds and a limited set of paint
commands. Providers cannot paint arrowhead polygons.

There are gaps worth testing in an extension.

* The route checker receives bounds but no slot map. Assert that the
  first and last points match the assigned slots in travel order. Run
  identical requests twice and compare the results. The host does not
  repeat operations to check determinism.

* A `SlotPlan` can carry `equalities` and `min_separation`. The current
  layout does not solve them. Check the actual slot offsets yourself.
* [Passage selection](../../dsl_diagram/layout.py#L576-L607) uses the first
  candidate's points. The host checks a returned label's bounds but
  [places the label itself](../../dsl_diagram/layout.py#L619-L627).
  A conflict's requested extra space goes into the diagnostic. There is
  no automatic resize and retry.
* Malformed nested values can fail inside the checker. For example,
  `check_measure` reads the fields of `padding` before checking their
  types. Passing `None` there can raise a raw `TypeError`.
* A stroked rectangle 2 px wide can pass the bounds check. The
  [SVG writer](../../dsl_diagram/svg.py#L197-L205) then subtracts the
  stroke and raises `ValueError` because no width remains. Check small
  shapes with a full render as well as a provider unit test.

Use the [provider tests](../../tests/test_providers.py#L413-L545) for
individual operations and [transit failure tests](../../tests/test_examples.py#L167-L184)
for what the author sees. Continue to [output and diagnostics](output.md).
