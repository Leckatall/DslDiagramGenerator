# Typography and fonts

The renderer measures text with the configured regular and bold faces. It sums glyph advances for each line, rounds up and reserves space for overhanging ink. Kerning and ligatures are disabled. Horizontal left-to-right text with one glyph per code point is supported. A missing face gives `FONT`. An unsupported character or shaping requirement can give `GLYPH`.

## Text fields

For the whole diagram, use [`[title]`](../configuration/settings.md#diagram-title). The `title_` fields below apply to nodes and transits.

Append `_colour`, `_font`, `_size` or `_weight` to a field name. Except for `result`, colours default to `ink` and fonts to `"default"`. Sizes in styles are 8–72 px. Weights are 400 or 700.

| Field and target | Default size and weight | Example settings |
| --- | --- | --- |
| `title` on nodes and transits | `title_px`, 700 | `title_colour = "ink"`, `title_font = "default"`, `title_size = 18`, `title_weight = 400` |
| `description` on nodes | `label_px`, 400 | `description_colour = "ink"`, `description_font = "default"`, `description_size = 16`, `description_weight = 700` |
| `type` on nodes | `label_px`, 400 | `type_colour = "ink"`, `type_font = "default"`, `type_size = 16`, `type_weight = 700` |
| `heading` on frames | `title_px`, 700 | `heading_colour = "ink"`, `heading_font = "default"`, `heading_size = 18`, `heading_weight = 400` |
| `subtitle` on transits | `label_px`, 400 | `subtitle_colour = "ink"`, `subtitle_font = "default"`, `subtitle_size = 16`, `subtitle_weight = 700` |
| `label` on messages | `label_px`, 400 | `label_colour = "ink"`, `label_font = "default"`, `label_size = 16`, `label_weight = 700` |
| `result` on messages | The label's size, 400 | `result_colour = "line"`, `result_font = "default"`, `result_size = 14`, `result_weight = 700` |

A [result](../language/messages.md#result-on-the-same-arrow) uses the `line` colour and the font and size of its label unless you set its own. Its font needs the arrows ←, →, ↑ and ↓ for the directions you use. Otherwise [GLYPH](../diagnostics/index.md#glyph) names the missing one. Set `result_font` to a family that has it.

## Description wrapping

Use the {download}`styling project <portable.toml>` beside the [starter fonts](../quickstart.md) as `diagram.toml` to reproduce these examples.

:::{container} comparison

```{literalinclude} content.diagram
:language: text
```

```{diagram}
:alt: The description Handles customer requests occupies two lines below the bold API title.

b = component "API" "Handles customer requests" type "Service"
```

:::

```toml
[styles.text]
content_wrap_px = 90
description_size = 18
title_weight = 400
```

:::{container} comparison

```{literalinclude} text.diagram
:language: text
```

```{diagram}
:alt: API uses a regular title. Each word of the larger description occupies its own line.

b = component "API" "Handles customer requests" type "Service" @text
```

:::

The height grows from 112 to 138 px. The type still uses `label_px`. The wrap target affects the description and type independently.

## Register another family

The required `font`, `regular` and `bold` settings define the `default` family. A named pair uses `family`, `regular`, `bold` and optional `license`. Paths resolve from the TOML file. With the starter files the following example registers the same faces under another key. Substitute matching files and family name to change the typeface.

```toml
[fonts.detail]
family = "Lato"
regular = "fonts/Lato-Regular.ttf"
bold = "fonts/Lato-Bold.ttf"
license = "fonts/OFL.txt"

[styles.detail]
description_font = "detail"
```

Use `@detail` on a node with a description. Both faces must be available for measurement regardless of [SVG delivery mode](../rendering/fonts.md).
