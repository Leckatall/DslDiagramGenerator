# Message lines and labels

A message style can change the stroke colour, thickness, dash pattern, label, [result](typography.md#text-fields) and [arrowhead](arrowheads.md).

| Property | Default | Values |
| --- | --- | --- |
| `stroke` | `line` | [Colour](palette.md), for example `"ink"` |
| `stroke_width` | 2 | 1–8 px. A message must have a visible shaft width |
| `dash` | Provider pattern | `"solid"`, `"dashed"` (`[7, 4]`) or a list of 2–8 integers, each 1–64 |
| `label_backing` | `none` | Colour behind the label and any result. The starter sets `"canvas"` |
| `label_padding` | 0 | 0–8 px reserved around the label and any result |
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

## Dash patterns

With `->` or `-`, a style's `dash` overrides the message provider's pattern. For example, set `dash = "solid"` under `[kind_styles.notification]` to draw solid notifications in the starter project.

Both `-->` and `--` keep the resulting pattern. If the result is solid, even with `dash = "solid"`, they use `[7, 4]`. Dashes are the same in light and dark modes and leave the layout and route unchanged.

On a [line without a head](../language/messages.md#lines-without-a-head), the SVG scales the pattern so the first dash appears at both ends. Long gaps can shrink considerably on a short line. Key samples do the same over 40 px. Arrows keep the pattern as set.

Set `dash` for all messages in `[role_styles.message]`, for one kind in `[kind_styles.call]` or for a named style in `[styles.label]`. A frame can pass it on through `[styles.team.descendants]` or `[styles.team.descendants.message]` when it contains both endpoints and any transit. See [style order](precedence.md).

**When upgrading**, check existing styles, especially a named style shared by boxes and messages. Earlier versions ignored `dash` on messages. A shared pattern now applies to both.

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
:alt: A dashed arrow points from Client to API. Read appears in bold on a tinted backing.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read" @label
```

:::

The `[6, 3]` pattern draws 6 px of line followed by a 3 px gap. The new weight and padding increase the space reserved for the label. The backing paints that area in the palette's fill colour. See [typography](typography.md) for all four label fields.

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
