# Declaration order

The renderer places children in declaration order within each parent. The root stacks its children from top to bottom. An `across` frame places them from left to right. Disconnected elements keep their place.

## Client first

:::{container} comparison

```{literalinclude} order.diagram
:language: text
```

```{diagram}
:alt: Client is on the left and sends Read to API on the right.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
```

:::

## API first

:::{container} comparison

```{literalinclude} swap.diagram
:language: text
```

```{diagram}
:alt: API is on the left. The same Read message now points left.

group "App" across {
    b = component "API"
    a = component "Client"
}
a -> b "Read"
```

:::

Only the declarations changed places. The arrow still starts at `a` and ends at `b`. Its [step number](../language/numbering.md), if shown, is unchanged. To align an item in a later row, use [under](under.md).
