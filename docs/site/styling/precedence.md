# Style inheritance and precedence

Each property resolves separately for each colour scheme. Later layers override earlier values. An omitted property keeps its inherited value. An explicit zero counts wherever zero is allowed.

1. Start with the palette, typography and provider defaults.
2. Apply `[role_styles.role]` and then `[kind_styles.alias]`.
3. Visit enclosing frames from outside in. Within a frame, apply `[kind_styles.alias.descendants]` before `[styles.name.descendants]`. Within each block, apply general settings before those for a specific role.
4. Apply the item's own `@name` from `[styles.name]`.

At each layer, `.light` and `.dark` override shared colours. Geometry, typography and spacing remain common to both schemes. A message inherits from a frame only if it contains both endpoints and any transit together.

A [key sample](../language/keys.md#matching-items) copies the first matching declaration. If frame defaults give two items different outlines, give one a named style and its own entry to show both.

## Role and kind

Use the {download}`styling project <portable.toml>` beside the [starter fonts](../quickstart.md) as `diagram.toml` to reproduce these examples. Both `worker` and `service` map to `box`.

```toml
[role_styles.node]
stroke = "line"

[kind_styles.service]
stroke = "#26734d"
radius = 0

[styles.team.descendants.node]
stroke = "#8054a3"
stroke_width = 4
```

:::{container} comparison

```{literalinclude} role.diagram
:language: text
```

```{diagram}
:alt: Worker uses the palette line colour and rounded corners.

b = worker "API"
```

:::

:::{container} comparison

```{literalinclude} kind.diagram
:language: text
```

```{diagram}
:alt: Service uses its green outline and square corners.

b = service "API"
```

:::

## Named style on the item

`@highlight` replaces the stroke with the starter highlight and sets its width to 3. The kind still supplies the square corners.

:::{container} comparison

```{literalinclude} named.diagram
:language: text
```

```{diagram}
:alt: Service keeps square corners under the highlight border.

b = service "API" @highlight
```

:::

## Descendant settings

The `@team` frame changes the node's outline to purple and its width to 4. The frame's own border stays dashed.

:::{container} comparison

```{literalinclude} frame.diagram
:language: text
```

```{diagram}
:alt: The frame gives its service node a purple border four pixels wide.

group "App" @team {
    b = service "API"
}
```

:::

The node's own style wins over the frame for stroke and width. The radius still comes from `service`.

:::{container} comparison

```{literalinclude} override.diagram
:language: text
```

```{diagram}
:alt: The highlighted service inside the same frame has a three pixel highlight border and square corners.

group "App" @team {
    b = service "API" @highlight
}
```

:::
