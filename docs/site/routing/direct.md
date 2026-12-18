# Direct and reverse messages

A direct message joins two ordinary nodes. The layout chooses the attachment sides. The order of the IDs determines which end has the arrowhead.

## One direction

:::{container} comparison

```{literalinclude} direct.diagram
:language: text
```

```{diagram}
:alt: Read runs from the right edge of Client to the left edge of API.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
```

:::

Horizontally adjacent nodes use facing sides. The label sits above the line. In a vertical stack, the line joins the bottom and top edges, with a single label to the left.

## Reverse direction

:::{container} comparison

```{literalinclude} reverse.diagram
:language: text
```

```{diagram}
:alt: The reply takes a separate line beneath Read and points back to Client.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
b -> a "Result" notification
```

:::

The second statement adds a separate route. Parallel lines between the same horizontal neighbours follow message order from top to bottom. Between vertical neighbours they run left to right, with the labels outside a pair. Reversing direction leaves this ordering rule intact.
