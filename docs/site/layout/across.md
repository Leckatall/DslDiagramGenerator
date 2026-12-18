# Horizontal layout (`across`)

`across` arranges the direct children of a frame in a row. The first child occupies the leftmost position. Each child starts at the top of its slot.

:::{container} comparison

```{literalinclude} across.diagram
:language: text
```

```{diagram}
:alt: In App, Client is to the left of API.

group "App" across {
    a = component "Client"
    b = component "API"
}
```

:::

The two boxes here have equal heights because they contain only titles. Adding messages reserves space between boxes for lines and labels. A box facing a nested stack can stretch to serve several neighbours. Compare [vertical layout](down.md) and [nested frames](nesting.md).

The root itself stacks items vertically. To make a horizontal row at the top of a diagram, place those items inside one `across` frame.
