# Frames and grouping

A frame encloses elements or other frames. Its opening statement has the form `kind "Heading" [direction] [@style] {`. Close the frame with `}` on a separate line.

:::{container} comparison

```{literalinclude} frame.diagram
:language: text
```

```{diagram}
:alt: A frame titled App encloses Client above API.

group "App" {
    a = component "Client"
    b = component "API"
}
```

:::

`group` is the starter project's alias for `frame`. The heading is visible, but the frame has no element ID. A message must address `a` or `b`. It cannot address `App`.

## Direction and scope

Each frame defaults to [down](../layout/down.md) independently. Use [across](../layout/across.md) to form a row. A [nested frame](../layout/nesting.md) occupies one position in its parent. Names declared inside remain available outside.

A frame may carry a [named style](styles.md). In `group "App" across @team {`, the style follows the direction. Its descendant settings can also affect enclosed items. An empty frame is invalid.
