# Messages and message kinds

`source -> destination "Label" [returns "Result"] [kind] [via transit] [@style]` draws a directed message. Each endpoint must name a different ordinary node. Declare the message outside all frames.

## Default kind

Omitting the kind selects the project alias `call`. The starter maps it to a solid line. The label sits on the first straight segment, and the head identifies the destination.

:::{container} comparison

```{literalinclude} message.diagram
:language: text
```

```{diagram}
:alt: A solid Read arrow points from Client to API.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
```

:::

## Dashed arrow

Use `-->` to draw a dashed line without changing the message kind. Both messages below use `call`. The arrow changes only the line pattern. The route and label stay in place.

:::{container} comparison

```{literalinclude} dashed.diagram
:language: text
```

```{diagram}
:alt: Client sends Read to API on a solid line. API sends Result back on a dashed line.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
b --> a "Result"
```

:::

Spaces around the arrow are optional, so `b-->a "Result"` works too. Keep the arrow together. Both `- >` and `--->` give a [SYNTAX error](../diagnostics/index.md#syntax).

If the [message style](../styling/messages.md#dash-patterns) or kind already supplies a dash pattern, `-->` keeps it. A solid line becomes a repeating 7 px dash and 4 px gap.

## Lines without a head

Use `-` for a solid line or `--` for a dashed one when neither end needs an arrowhead.

:::{container} comparison

```{literalinclude} headless.diagram
:language: text
```

```{diagram}
:alt: API and Worker share a cache. A solid line joins the two boxes without an arrowhead.

group "Shop" across {
    api = component "API"
    worker = component "Worker"
}
api - worker "Shared cache"
```

:::

Try changing `-` to `->`. The line already reserves room for the head, so the boxes, route and label stay in place. Without the head the shaft runs all the way to the box.

Write the source first. Swapping the IDs can change the route. All four forms take the same optional parts and follow the same [numbering rules](numbering.md). Even on a line without a head, a result keeps its small arrow back towards the source.

A kind or style can give `-` a dash pattern. Like `-->`, `--` keeps a pattern or supplies one if the line would be solid. On a line without a head the SVG scales the [pattern](../styling/messages.md#dash-patterns) so a dash touches each box.

## Result on the same arrow

Add `returns "text"` straight after the label to show what a message gives back. The result goes under the label, so a call and its answer need only one arrow.

:::{container} comparison

```{literalinclude} result.diagram
:language: text
```

```{diagram}
:alt: Client asks API to place an order, and API returns an order ID. Both are written on one arrow from Client to API.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Place order" returns "Order ID"
```

:::

The small arrow always points back towards the source, opposite to the line beside the label. It turns with the layout: a message drawn downwards gets an up arrow. On a route with a turn, it follows the first straight segment.

Any message can have one result, whatever its kind or arrow. The result has no [number](numbering.md) and wraps at [`wrap_px`](../layout/wrapping.md). Change its look with [`result_colour` and the other `result_` settings](../styling/typography.md#text-fields).

Use a [separate message](#explicit-kind-and-reply) when the moment a reply arrives matters, for example after other steps.

## Explicit kind and reply

To draw a response as its own arrow, reverse the two IDs and place the kind after the label. The starter maps `notification` to a dashed line. It has the same routing rules as `call`.

:::{container} comparison

```{literalinclude} reply.diagram
:language: text
```

```{diagram}
:alt: The solid Read message points to API. The dashed Result returns to Client.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
b -> a "Result" notification
```

:::

In a [diagram key](keys.md#writing-entries), write `-> notification "Reply"` for the second message. Use the same kind and put the label last. To show the same pattern without a head, write `- notification "Reply"`.

## Optional parts

```text
van -> packer "Confirms pickup" returns "Bay number" signal via dock @urgent
```

In the [warehouse configuration](../gallery/warehouse/pickup.md), `returns` adds a result, `signal` selects the line kind, `via dock` directs the route and `@urgent` changes the appearance. Each optional part occurs at most once, in that order. See [transit routing](../routing/via.md) and [numbering](numbering.md).
