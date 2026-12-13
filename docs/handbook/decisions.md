# Decisions, trade-offs and limits

[Handbook](README.md) · [Output](output.md) · [Next – Changes](changes.md)

The [chess case study](../chess-diagrams.md) records the problem and
the earlier experiments. The [v1 specification](../spec.md) sets the
target. For a maintenance decision, check the current implementation
against both. The clearest example is an arrow that goes through a port.

## What the earlier experiments explain

A request crosses the application boundary on its way to a service.
Drawing the port as another service would turn one request into two
steps. The reply has the same problem. This explains the importance of
[one message with a transit](../spec.md#b-meaning-and-order), keeping one
number, one label and one arrowhead all the way through.

The [earlier workflow](../chess-diagrams.md#where-the-work-went) also
explains why small changes deserve regression tests.

| Earlier experiment | What happened in that example | What to preserve here |
| --- | --- | --- |
| Structurizr export plus scripts | Fixed coordinates and text matches tied later edits to a particular export | Regenerate from source and project settings after changing a title |
| Graphviz with a nested group | Opposing messages shared a label centre and one step disappeared | Keep both labels legible in [the nested exchange](../examples/pair.diagram) |
| A wide arrangement scaled to the page | Labels shrank to about 7.4 px | Measure at the chosen type size and report an infeasible width |
| Separate ELK layouts and a constraint prototype | Joining routes introduced detours in one experiment. The other still needed hand-specified rows and route order | Check the complete route across boundaries and keep the author's order visible |

These are [observations from particular prototypes](../chess-diagrams.md#what-the-prototypes-established).
The 693 px limit came from the chess documentation theme. The
[build project](../examples/build.toml) uses 360 px, a different typeface
and a different vocabulary.

## Why keep the legs of a route?

A bend inside a port joins two journeys. The first ends at the port
and the second starts there. Each can have a different set of frame
boundaries to cross. [Route construction](../../dsl_diagram/layout.py)
retains those endpoints even when consecutive straight runs merge for
display. [Geometry checks](../../dsl_diagram/_geometry.py) use the legs
for border crossings and the complete arrow for clearance.

## Where the specification goes further

| Target | Current limit | Consequence |
| --- | --- | --- |
| [Route topology](../spec.md#e-route-topology-before-coordinates) | The [mirror retry](layout.md#when-a-bypass-fits) moves blocked bypasses left without exploring every combination | A route error can reflect the available routing rules |
| [Fit and preferences](../spec.md#f-fit-and-failure) | Layout measures the chosen arrangement with fixed line breaks | A smaller drawing may exist. A proof like [Opening Explorer's](../examples/README.md#opening-explorer) needs separate reasoning |
| [Provider contract](../spec.md#h-installed-providers) | Layout takes the first passage candidate and leaves some [slot constraints](providers.md#where-to-check-your-own-results) unused | A second candidate cannot rescue a failed first choice |

## Which borders can a leg cross?

Use [chess.toml](../examples/chess.toml) with the reference fonts,
`providers=["elbow"]` and `numbered=False`.

```text
a = component "A"
layer "L" {
    group "G" across {
        n = component "N"
        m = component "M"
    }
    b = component "B"
}
a -> b "go"
```

The line from A to B can enter L once because L contains B. The gap
between N and M looks clear, but a straight line would enter and leave
G. Neither endpoint belongs to G, so the renderer reports `ROUTE` on
the message and cites G. Remove G and its children and entry into L
succeeds.

[`_check_frames`](../../dsl_diagram/_geometry.py) counts the required
entries and exits. Grazing a border, following it or crossing a protected
title also fails. See the [regression tests](../../tests/test_frame_safety.py)
and the [change recipe](changes.md#tighten-a-route-check).

## Which measurements should a test trust?

Three versions of Opening Explorer agree on width. Their heights and
arrow tips differ.

| Source of geometry | Scene size | e3 tip |
| --- | --- | --- |
| [Measured sketch in section J](../spec.md#j-trace-one-edge) and [the gallery](../examples/opening.svg) | 692 × 760 | (634, 552) |
| [Layout test fixture](../../tests/test_layout.py#L31-L56) with `config(693, True)` | 692 × 752 | (634, 544) |
| [Reference font render](walkthrough.md#find-the-bend) | 692 × 755 | (634, 547) |

The layout fixture copies advance widths and sets vertical face metrics
to zero. That changes [line height](../../dsl_diagram/metrics.py#L168-L172).
The sketch is a separately drawn study. When a test concerns the
relationship between shapes, assert that relationship. For example,
[the transit test](../../tests/test_layout.py#L141-L152) puts the tip on
the adapter's top edge whichever y coordinate that edge has. For a
pixel comparison, record the font files, configuration and renderer
revision with the result.

Continue to [changes](changes.md) for test commands and maintenance recipes.
