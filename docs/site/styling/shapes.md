# Node, frame and transit styles

Shape styles apply to `node`, `container` and `transit` roles. A frame has the `container` role. Only nodes and transits accept `content_wrap_px`.

| Property | Default | Example and range |
| --- | --- | --- |
| `fill` | `canvas` for frames, `fill` otherwise | `"paper"` gives a box the paper colour |
| `stroke` | `line` | `"ink"` draws a text-coloured outline |
| `stroke_width` | 2 | 0–8 px. Zero suppresses the outline |
| `radius` | 8 | 0–32 px. Zero gives square corners |
| `dash` | Frames `[4, 4]`, other shapes solid | `[6, 3]` alternates 6 px of line and 3 px of space |
| `header_fill` | `none` | `"fill"` paints a provider's header band |
| `divider` | `line` | `"ink"` colours the separator below a header |
| `content_wrap_px` | 150 | 40–1000 px. See [content wrapping](typography.md) |

Heavy strokes can increase padding and spacing.

A frame's `fill` colours its whole interior. A frame nested inside it still shows the [canvas](palette.md#canvas) unless it has a fill of its own. Use `"none"` to let the outer frame's colour through. If only one of light and dark sets a frame's fill, the other shows the canvas.

## Transit header and divider

Header and divider colours apply only when the provider draws those parts. Append this block to the [transit example's project file](../routing/via.md#project-settings) and render it again.

```toml
[kind_styles.gate]
header_fill = "paper"
divider = "ink"
```

The Port title band uses the paper colour. Its separator uses the text colour. The route still turns from west to south. An ordinary box has no separate header to paint.

## Default box

:::{container} comparison

```{literalinclude} node.diagram
:language: text
```

```{diagram}
:alt: The API box has a thin solid border and rounded corners.

b = component "API"
```

:::

## Square corners and a dashed outline

Use the {download}`styling project <portable.toml>` beside the [starter fonts](../quickstart.md) as `diagram.toml` to reproduce these examples.

```toml
[styles.square]
radius = 0
stroke_width = 4
dash = [6, 3]
```

:::{container} comparison

```{literalinclude} square.diagram
:language: text
```

```{diagram}
:alt: The API box has a thick dashed border and square corners.

b = component "API" @square
```

:::
