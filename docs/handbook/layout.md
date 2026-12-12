# How layout finds room for arrows

[Handbook](README.md) · [Model](model.md) · [Next – Providers](providers.md)

Start by asking whether an arrow has to skip a box. In a plain stack,
the renderer can take it round the outside. Put the same three boxes
in a frame and that option disappears. A frame can therefore change
whether a diagram renders at all.

[`layout`](../../dsl_diagram/layout.py#L56-L61) makes one choice. If every
root child is an ordinary node and there are no placements or `via`
messages, it uses the stack. Everything else goes through `_Layout.run`.
Failure in one path ends the render. The other path is never a retry.

The examples use the [reference fonts](../examples/metrics.json) and
[chess configuration](../examples/chess.toml). As in [the example
tests](../../tests/test_examples.py#L56-L64), Shared and Pair have
numbering off. Opening Explorer has numbering on.
Coordinates are in CSS pixels, measured rightwards and downwards. The
[spacing record](../../dsl_diagram/model.py#L653-L676) gives the constants.

## A stack with two bypasses

Read [shared.diagram](../examples/shared.diagram) down the page. Number
the rows from zero. The two messages of interest are e2 and e7.

![The request from ExplorePosition takes the outer lane. The reply from Session returns inside it.](figures/stack.svg)

*ExplorePosition and Session occupy rows 1 and 4. Both bypasses skip
BoardViewModel and PlayOnBoard in rows 2 and 3.*

### Make room between neighbours

[`_stack.layout`](../../dsl_diagram/_stack.py#L61-L179) puts adjacent
messages in the gap between their rows. A gap gets 32 px plus the height
of its tallest label. A single vertical line sits on the common centre.
Two sit 12 px either side, in message order, with their labels on the
outside. A third gives `ROUTE`.

For example, e3 and e6 link `vm` and `play`. Both labels are 20 px high,
so the gap from y = 292 to 344 is 52 px. The centre is x = 141 and the
lines are at 129 and 153. The [width calculation](../../dsl_diagram/_stack.py#L125-L149)
reserves enough room on **both** sides for the widest requirement. Here
the 113 px label on e6 needs 12 px of offset and 16 px of clearance.
That gives a radius of 141 and a central band 282 px wide.

### Take the long way round

Each bypass covers an interval of rows. Both e2 and e7 cover [1, 4].
[`_depths`](../../dsl_diagram/_stack.py#L214-L238) puts the earlier
message outside when the intervals match. A contained interval goes
inside its enclosing one. Disjoint intervals and those that only share
an end row can reuse a lane. Interleaving intervals such as [0, 2] and
[1, 3] would cross on the right, so the second message gets a diagnostic
citing the first.

The innermost lane must clear the central band and every bypass label
on its way out of its source. Take the largest of these three numbers.

| Space to clear | First usable x |
| --- | --- |
| Central band | 282 + 16 = 298 |
| e2 from the right of `explore` | 214 + 96 + 16 = 326 |
| e7 from the right of `session` | 189 + 113 + 16 = 318 |

So e7 runs at x = 326. One lane further out, e2 runs at 350. Another
16 px gives a page width of **366 px**. At the upper box e2 leaves
above e7. At the lower box e2 arrives below e7. Reversing that order
at one end is what lets the two routes nest. The boxes can grow taller
to accommodate their attachments. See the [stack tests](../../tests/test_stack.py#L79-L130).

## A frame with a nested receiver

[Pair](../examples/pair.diagram) puts A and a frame called Receiver
side by side inside Exchange. Receiver contains B. Two messages cross
the same gap in opposite directions. The digits in `"2: request"` and
`"5: result"` are label text. Their keys are still 1 and 2.

### Find the neighbours

[`_classify`](../../dsl_diagram/layout.py#L190-L208) follows the two
paths down the tree to their last common frame. A is at `(0, 0)` and
B at `(0, 1, 0)`. In Exchange, key `(0,)`, their paths first diverge
at children 0 and 1. These are adjacent in an `across` frame, so both
legs are horizontal. A down frame would give a vertical leg. At the
invisible root the comparison uses row numbers.

A leg must span exactly one step. Even adjacent slots have a limit on
nesting. A horizontal endpoint must be a direct leaf or a member of a
down frame containing only leaves. A deeper endpoint can fail during
[the vertical sweep](../../dsl_diagram/layout.py#L366-L389).

### Reserve width from the inside out

The two labels measure 67 and 54 px across. Both use the same gap, so
the larger one sets its width at 67 + 16 = 83 px. Receiver encloses
a 96 px box with 16 px padding on either side. Add the pieces across
Exchange.

```text
left padding    A    gap    Receiver    right padding
     16       + 96 + 83  +    128     +     16        = 339 px
```

A ends at x = 112. Receiver begins at 195. Its padding puts B at 211,
where e1 ends. In general [`_width`](../../dsl_diagram/layout.py#L272-L284)
adds widths and gaps across, takes the widest child down, then respects
the container's padding and minimum width.

### Place the horizontal lines

A **track** is the y coordinate of a horizontal leg. The
[sweep](../../dsl_diagram/layout.py#L390-L451) visits legs by the later
stack member they need, breaking ties by message key. A aligns with
its sole stacked neighbour B. Both start at y = 82.

1. Leave 16 px at the corner, 20 for the first label and 8 below it.
   The first track is at 82 + 16 + 20 + 8 = **126**.
2. Leave 16 px after that track and the same label space.
   The return track is at 126 + 16 + 20 + 8 = **170**.
3. Leave 16 px below the last track. Both boxes end at 186, giving
   each a height of 104 px. The two enclosing frames add 16 px each
   below B. The scene is **339 × 218**.

With more neighbours, the sweep closes earlier stack members as it
needs the next ones. Two final passes stretch eligible boxes to meet
their partners' lower edges.

## How Opening Explorer combines the rules

[`_rows`](../../dsl_diagram/layout.py#L146-L179) starts a new row for
an unanchored item. Anchoring to the last row opens the next one.
Anchoring to the penultimate row joins the current one. Reaching further
back fails. In [Opening Explorer](../examples/opening.diagram#L1-L17),
App occupies row 0. Presentation opens row 1 under `explore`. Data joins
row 1 under `port`. [Horizontal placement](../../dsl_diagram/layout.py#L311-L335)
aligns the named leaves' centres and rejects overlap or reversed order.

A **lane** is the x coordinate of a vertical leg. For an ordinary pair,
[`_lanes`](../../dsl_diagram/layout.py#L462-L501) takes the overlap of
the boxes' horizontal spans, trims 16 px from each end and centres one
or two lanes there. It can shift them right to clear a frame title.
A transit fixes its lane through a slot. The lane must still reach the
other box clear of its corners.

For e3, the previous track is at y = 242. Allow 16 px separation,
40 for the label inside the port and 8 below it. The new track is at
306. The return label belongs to its first, vertical leg, so the
horizontal part of e4 only needs the next 16 px, taking it to 322.
Subtract the port's top at 178 to get local offsets **128 and 144**.
The [elbow provider](providers.md#the-elbow-in-local-coordinates) supplies
the other two coordinates.

## What a successful layout tells you

The general path [checks routes](../../dsl_diagram/layout.py#L630-L653)
against leaf boxes, labels and one another. It then [checks the
width](../../dsl_diagram/layout.py#L657-L717) before shifting the drawing
to the page origin.
The stack checks width before painting and relies on its construction
for clearance. Neither path searches for a narrower arrangement after a
failure. See [the reflow example](walkthrough.md#why-a-longer-label-fits-a-narrower-page)
and [the limits of collision checks](decisions.md).
