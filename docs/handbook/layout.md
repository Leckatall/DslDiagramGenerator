# How layout finds room for arrows

[Handbook](README.md) · [Model](model.md) · [Next – Providers](providers.md)

Follow the endpoints to their last common frame. The direction of that
frame tells you whether to look for a horizontal track or a vertical
lane. A vertical jump over another row may need a bypass.

In [`_Layout.run`](../../dsl_diagram/layout.py), follow the same
`PlannedLeg` from the label plan to its coordinates. For a horizontal
track, look up `vertical.track_y[leg]`. For a vertical lane, look up
`lanes.lane_x[leg]`. Each attempt builds fresh records. Treat their
dictionaries as read-only once the stage returns.

The chess examples use the [reference fonts](../examples/metrics.json) and
[chess configuration](../examples/chess.toml). As in [the example
tests](../../tests/test_examples.py), Shared and Pair have
numbering off. Opening Explorer has numbering on.
Coordinates are in CSS pixels, measured rightwards and downwards. The
[spacing record](../../dsl_diagram/_provider_api.py) gives the constants.

## When a bypass fits

A bypass joins two ordinary nodes separated by at least one row.
Both must be direct children of the same down frame, or both must be
at the root and each alone in its row. The message must be direct.
A `via` message needs a supported route for each adjacent leg.

Keep A, B, C, D in order and draw A → C followed by B → D.
Their endpoints alternate, so the first arrow takes the right side
and the second takes the left. Reversing an arrow leaves that choice
alone. Swapping the two messages swaps their sides.

[`sides`](../../dsl_diagram/_stack.py) links each such pair
before measurement. In each connected group the earliest message starts
on the right. Each link switches sides. A chain that comes back to the
start after an odd number of switches gives [`ROUTE`](../examples/errors.md#interleaving-bypasses).
Layout orders the lanes and attachments separately on each side.

An arrow can also block a bypass after placement. Try this
with the chess configuration and `--provider elbow --unnumbered`.

```text
group "Row" across {
    group "Stack" down {
        a = component "A"
        b = component "B"
        c = component "C"
    }
    e = component "East"
}
a -> c "skip"
b -> e "out"
```

The right bypass from A to C would cross B's link to East. Layout
retries with that bypass on the left. To block both sides, insert
`w = component "West"` just before `group "Stack"` and append
`w -> b "in"` after the messages. Expect `ROUTE` even on a wide page.

The [composition tests](../../tests/test_composition.py) cover both
versions. If the left route works but exceeds the cap by a pixel,
the [narrow case](../../tests/test_composition.py) gives `WIDTH`.

When a side is blocked, [search](../../dsl_diagram/layout.py) first
flips the implicated bypass groups greedily. Then it revisits remaining
combinations in order of cost, flips, passage indices and growth.
An isolated bypass counts as one group. The 64-attempt budget can
stop before a fit. Wrap advice tries up to eight changed sets of
breaks with 16 layouts each. Cross-stack jumps and horizontal skips
remain unsupported. See [failure distinctions](decisions.md#where-the-specification-goes-further).

The numbers below assume default strokes. [Stroke geometry](../../dsl_diagram/_strokes.py)
sets clearance and pitch across the diagram. The layout can widen an
endpoint for a transit slot, chooses offsets within ranges and checks
same-side separation and opposite-side equalities. For a straight
passage on a shared track each leg must use its own slot.

## A stack with two bypasses

Read [shared.diagram](../examples/shared.diagram) down the page, starting
with row zero. Both e2 and e7 span rows 1 to 4, skipping BoardViewModel
and PlayOnBoard.

![The request from ExplorePosition takes the outer lane. The reply from Session returns inside it.](figures/stack.svg)

### Make room between neighbours

A gap carrying vertical messages gets 32 px plus the tallest label.
A single free lane sits at the centre of the usable overlap. Two sit
12 px either side in message order, with labels on the outside. A third
free lane for that pair gives `ROUTE`. Frame titles can shift the lanes.

For e3 and e6 both labels are 20 px high, so the gap from y = 292
to 344 is 52 px. The leftmost label, on e4, needs 89 px plus 8 px
of clearance and 12 px to the centre. This puts the axis at x = 109
and the lanes at 97 and 121. The 113 px labels on the right reach
x = 242. Layout measures each side independently.

In [Build](../examples/build.diagram), with [Consolas](../examples/build.toml),
the 88 px label and 8 px gap put
the axis at x = 96. The widest box extends 57 px to the right.
The drawing fits a 180 px page at **153 × 172** with its original type.

### Take the long way round

[`_depths`](../../dsl_diagram/_stack.py) puts the earlier message outside
for equal spans. A contained span runs inside its enclosing one. Disjoint
spans can reuse a lane. The inner lane must clear the adjacent labels and
allow room for both bypass leads. Take the largest of these values.

| Space to clear | First usable x |
| --- | --- |
| Adjacent labels | 242 + 16 = 258 |
| e2 from the right of `explore` | 182 + 96 + 16 = 294 |
| e7 from the right of `session` | 157 + 113 + 16 = 286 |

So e7 runs at x = 294 and e2 at 318. The [outer stroke](../../tests/test_stack.py) reaches x = 319,
giving **319 × 544**. At ExplorePosition e2 leaves
above e7. At Session e2 arrives below e7. Reversing the order lets
the two routes nest. Boxes can grow taller to fit these attachments.

## A frame with a nested receiver

[Pair](../examples/pair.diagram) puts A and a frame called Receiver
side by side inside Exchange. Receiver contains B. Two messages cross
the same gap in opposite directions. The digits in `"2: request"` and
`"5: result"` are label text. Their keys are still 1 and 2.

### Find the neighbours

[`classify_leg`](../../dsl_diagram/_topology.py) follows the two
paths down the tree to their last common frame. A is at `(0, 0)` and
B at `(0, 1, 0)`. In Exchange, key `(0,)`, their paths first diverge
at children 0 and 1. These are adjacent in an `across` frame, so both
legs are horizontal. A down frame would give a vertical leg. At the
invisible root the comparison uses row numbers.

A horizontal leg must span exactly one slot boundary. Its endpoint
must be a direct leaf or a member of a down frame containing only
leaves. A deeper endpoint can fail during
[the vertical sweep](../../dsl_diagram/_vertical.py).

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
where e1 ends. In general [`_Placer.size`](../../dsl_diagram/_horizontal.py)
adds widths and gaps across. Down a stack it combines the left and
right reaches, including labels and channels. Both calculations respect
the container's padding and minimum width.

### Place the horizontal lines

A **track** is the y coordinate of a horizontal leg. The
[sweep](../../dsl_diagram/_vertical.py) visits legs by the later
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

[`plan_rows`](../../dsl_diagram/_topology.py) starts a new row for
an unanchored item. Anchoring to the last row opens the next one.
Anchoring to the penultimate row joins the current one. Reaching further
back fails. In [Opening Explorer](../examples/opening.diagram#L1-L17),
App occupies row 0. Presentation opens row 1 under `explore`. Data joins
row 1 under `port`. [Horizontal placement](../../dsl_diagram/_horizontal.py)
aligns the named leaves' centres and rejects overlap or reversed order.

A **lane** is the x coordinate of a vertical leg. When sizing a down
frame, layout tries lanes around x = 0 to reserve space for labels and
bypass channels. After vertical placement, [`place_lanes`](../../dsl_diagram/_horizontal.py)
computes the final positions. For an ordinary pair it takes the overlap of
the boxes' horizontal spans, trims 16 px from each end and centres one
or two lanes there. It can shift them right to clear a frame title.
A transit can fix its lane through a single-valued slot. The lane must still reach the
other box clear of its corners.

For e3, the previous track is at y = 242. Allow 16 px separation,
40 for the label inside the port and 8 below it. The new track is at
306. The return label belongs to its first, vertical leg, so the
horizontal part of e4 only needs the next 16 px, taking it to 322.
Subtract the port's top at 178 to get local offsets **128 and 144**.
The [elbow provider](providers.md#the-elbow-in-local-coordinates) supplies
the other two coordinates.

## What a successful layout tells you

[`Draft.validate`](../../dsl_diagram/_geometry.py) checks the routes
against boxes, labels, frames and one another. The same stroke and
head bounds count towards the page size. Each leg keeps its own
endpoints for [frame checks](decisions.md#which-borders-can-a-leg-cross).
The drawing moves to the page origin as a unit. The width check measures
this arrangement. See [the reflow example](walkthrough.md#keep-the-original-words)
for what happens when the page is too narrow.
