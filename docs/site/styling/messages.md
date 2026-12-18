# Message lines and labels

A message style can change the stroke colour, thickness, label and [arrowhead](arrowheads.md). The message kind determines the visible dash pattern.

| Property | Default | Values |
| --- | --- | --- |
| `stroke` | `line` | [Colour](palette.md), for example `"ink"` |
| `stroke_width` | 2 | 1–8 px. A message must have a visible shaft width |
| `dash` | Provider pattern | Accepts `"solid"`, `"dashed"` or 2–8 integers, each 1–64. See the rendering limitation below. |
| `label_backing` | `none` | Colour behind the label. The starter sets `"canvas"` |
| `label_padding` | 0 | 0–8 px reserved around the label |
| `turn_radius` | 6 | 0–32 px. 0 draws square turns. Each turn shrinks to fit its segments and nearby text |

## Default message

:::{container} comparison

```{literalinclude} plain.diagram
:language: text
```

```{diagram}
:alt: Read has a solid shaft and regular label.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
```

:::

## Padded label

Use the {download}`styling project <portable.toml>` beside the [starter fonts](../quickstart.md) as `diagram.toml` to reproduce these examples.

```toml
[styles.label]
label_padding = 4
label_backing = "fill"
label_weight = 700
dash = [6, 3]
```

:::{container} comparison

```{literalinclude} label.diagram
:language: text
```

```{diagram}
:alt: Read uses bold text and a tinted backing. The line remains solid.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read" @label
```

:::

The new weight and padding increase the space reserved for the label. The backing paints that area in the palette's fill colour. See [typography](typography.md) for all four label fields.

## Square turns

Every turn in a message line is drawn as a small arc. The radius is the message's `turn_radius`, 6 px by default. A turn gets a smaller radius where a segment is short, or where a label, box, frame border or other line is close. Rounding never moves a box, a label or the route itself.

:::{container} comparison

```{literalinclude} turns.diagram
:language: text
```

```{diagram}
:alt: Read leaves Client, passes over Cache and enters API, with rounded turns.

a = component "Client"
c = component "Cache"
b = component "API"
a -> b "Read"
```

:::

Set `turn_radius = 0` for square corners. Here a named style squares one message.

```toml
[styles.sharp]
turn_radius = 0
```

:::{container} comparison

```{literalinclude} sharp.diagram
:language: text
```

```{diagram}
:alt: Read leaves Client, passes over Cache and enters API, with square turns.

a = component "Client"
c = component "Cache"
b = component "API"
a -> b "Read" @sharp
```

:::

The radius is the same in light and dark mode. To square every message in a project, set it under `[role_styles.message]`.

## Dash pattern limitation

In version 1.1.0 the style resolver accepts `dash = [6, 3]` on a message, but the SVG shaft still uses the provider's pattern. Both arrows above are solid. The same setting on a [box](shapes.md) draws a dashed outline.

To draw a dashed message in the starter project, change the final statement to `a -> b "Read" notification @label`. The `notification` kind selects the dashed provider. For a custom pattern, see the [pulse provider](../extensions/custom.md).
