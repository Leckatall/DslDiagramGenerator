# Nodes, descriptions and types

`id = kind "Title"` declares an element. With the starter project, `component` draws a box. The ID is used in other statements. Only the title appears in this example.

:::{container} comparison

```{literalinclude} node.diagram
:language: text
```

```{diagram}
:alt: A box with the single title API.

b = component "API"
```

:::

## Description and type

A second string describes the node. A third string gives its type. The word `type` before the last string is optional when a description is present.

:::{container} comparison

```{literalinclude} content.diagram
:language: text
```

```{diagram}
:alt: API shows Handles requests as its description and Service as its type.

b = component "API" "Handles requests" type "Service"
```

:::

`b = component "API" "Handles requests" "Service"` gives the same result. Type text is literal. Include brackets in the string if they should appear in the drawing.

## Type without a description

Use `type` to skip the description field. Without it, `"Service"` would occupy the description field.

:::{container} comparison

```{literalinclude} type.diagram
:language: text
```

```{diagram}
:alt: API has the type Service and no description.

b = component "API" type "Service"
```

:::

Titles stay on one line. [Content wrapping](../layout/wrapping.md) applies separately to descriptions and types. A [transit](../routing/via.md) takes a title and optional subtitle only.
