# Messages and message kinds

`source -> destination "Label" [kind] [via transit] [@style]` draws a directed message. Each endpoint must name a different ordinary node. Declare the message outside all frames.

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

## Explicit kind and reply

A response needs its own statement. Reverse the two IDs and place the kind after the label. The starter maps `notification` to a dashed line. It has the same routing rules as `call`.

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

## Optional parts

```text
van -> packer "Confirms pickup" signal via dock @urgent
```

In the [warehouse configuration](../gallery/warehouse/pickup.md), `signal` selects the line kind, `via dock` directs the route and `@urgent` changes the appearance. Each optional part occurs at most once, in that order. See [transit routing](../routing/via.md) and [numbering](numbering.md).
