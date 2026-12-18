# Named styles (`@name`)

A named style applies the properties in `[styles.name]` to one item. Use at most one annotation. Its name must exist in the selected project.

## Without an annotation

:::{container} comparison

```{literalinclude} plain.diagram
:language: text
```

```{diagram}
:alt: Client and API have the same default border.

a = component "Client"
b = component "API"
```

:::

## With an annotation

:::{container} comparison

```{literalinclude} highlight.diagram
:language: text
```

```{diagram}
:alt: Only API has the thicker highlight border.

a = component "Client"
b = component "API" @highlight
```

:::

The starter defines `[styles.highlight]` with `stroke_width = 3` and separate light and dark stroke colours. Client keeps the default border.

| Target | Position |
| --- | --- |
| Node or transit | After the last text field, as in `b = component "API" @highlight` |
| Frame | Before the opening brace, as in `group "App" across @highlight {` |
| Message | Last, as in `a -> b "Read" notification @highlight` |

An undefined name produces `UNKNOWN`. A style with no applicable properties can produce `KIND`. See [style precedence](../styling/precedence.md) for inherited values and overrides.
