# Vertical layout (`down`)

`down` stacks the children of a frame from top to bottom on a common vertical centre line. The root and each new frame use this direction by default.

## Omitted direction

:::{container} comparison

```{literalinclude} default.diagram
:language: text
```

```{diagram}
:alt: Client sits above API in App.

group "App" {
    a = component "Client"
    b = component "API"
}
```

:::

## Explicit direction

:::{container} comparison

```{literalinclude} down.diagram
:language: text
```

```{diagram}
:alt: Writing down produces the same column with Client above API.

group "App" down {
    a = component "Client"
    b = component "API"
}
```

:::

Both drawings measure 128 × 208 CSS pixels with the starter settings. Replacing `down` with [across](across.md) makes the same two elements occupy a row.
