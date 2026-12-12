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

## Why keep two layout paths?

A practical benefit visible in the code is that a plain stack reduces
each long jump to an interval of rows. [Nesting those intervals](../../dsl_diagram/_stack.py#L226-L238)
gives an exterior lane without having to reason about frame titles,
anchored rows or transit slots. The [general path](../../dsl_diagram/layout.py#L190-L208)
requires adjacent legs. Sending every diagram through that path today
would lose the [shared example's bypasses](layout.md#a-stack-with-two-bypasses).

That is an inference about the benefit of the split. The original
motivation for keeping separate implementations is less clear. The
maintenance cost is visible. The [stack](../../dsl_diagram/_stack.py#L291-L303)
ends a shaft 8 px before the tip, allowing 2 px of overlap with the head.
The [general path](../../dsl_diagram/layout.py#L740-L747) ends it 10 px
before the tip. The stack also skips the general collision check.
Sharing arrow construction or validation would require deciding which
behaviour to preserve and testing both paths.

## Where the specification goes further

| Target | Behaviour at `ca8ed31` | Consequence |
| --- | --- | --- |
| [Route topology](../spec.md#e-route-topology-before-coordinates) allows a left mirror for an obstructed right bypass | [Stack bypasses](../../dsl_diagram/_stack.py#L142-L149) use the right side. General layout rejects non-adjacent legs | More width alone cannot enable a missing route |
| [Fit and preferences](../spec.md#f-fit-and-failure) rank alternatives by bends, length, size and balance | Each path constructs one layout and checks its width | Read “minimum” as the width of that construction. A better arrangement might exist |
| [Provider contract](../spec.md#h-installed-providers) describes slot constraints, lead control and candidate choices | [Current routing](../../dsl_diagram/layout.py#L556-L607) uses the first passage candidate. The core ignores ordinary node slots and shared-axis equalities, as detailed in [providers](providers.md#where-to-check-your-own-results) | A second candidate cannot rescue a failed first choice |
| [Frame clearance](../spec.md#f-fit-and-failure) forbids crossing an unrelated frame | The general check considers leaf boxes, labels and paths. Title clearance is a separate step | A render can succeed with a forbidden frame crossing |

A search over alternative lanes or candidates could address some of these
limits. It would also need a deterministic choice when two routes fit,
a way to explain failure and tests for renaming IDs. The [existing
rename test](../../tests/test_layout.py#L176-L187) is a useful starting
point. The spec leaves the choice of search strategy open.

## A frame crossing you can reproduce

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

The generated arrow goes straight down at x = 134 from y = 60 to 302.
G occupies x = 16…252 and y = 153…270. The arrow fits between N and M,
yet it crosses G twice. Entering L makes sense because L contains B.
G contains neither endpoint.

[`_header_clear`](../../dsl_diagram/layout.py#L515-L523) considers
protected title regions on entry. [`_validate`](../../dsl_diagram/layout.py#L630-L653)
checks leaf rectangles. Neither check excludes this route. The
[example test helper](../../tests/test_examples.py#L66-L103) also builds
its obstacle list from nodes. A test using only that helper would miss
the defect.

A useful first repair would distinguish frames on each leg's ancestry
from unrelated frames. Accept a legal detour or report `ROUTE` if the
supported construction cannot find one. Keep a passing test for the
legitimate crossing into L. See the [change recipe](changes.md#tighten-a-route-check).

## Which measurements should a test trust?

Three versions of Opening Explorer agree on width. Their heights and
arrow tips differ.

| Source of geometry | Scene size | e3 tip |
| --- | --- | --- |
| [Measured sketch in section J](../spec.md#j-trace-one-edge) and [the gallery](../examples/opening.svg) | 692 × 760 | (634, 552) |
| [Layout test fixture](../../tests/test_layout.py#L30-L55) with `config(693, True)` | 692 × 752 | (634, 544) |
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
