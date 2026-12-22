# Project settings

A project is a closed TOML document. Unknown keys, duplicate assignments and values of the wrong type fail validation. Put scalar settings before the first table header. Pixel values are integers in CSS pixels.

## Required settings

| Key | Starter value | Type and effect |
| --- | --- | --- |
| `width` | `480` | Positive integer. [Maximum drawing width](../layout/width.md). |
| `wrap_px` | `120` | Positive integer. [Message wrap target](../layout/wrapping.md). |
| `title_px` | `16` | Positive integer. Base size for node and transit titles and frame headings. |
| `label_px` | `15` | Positive integer. Size for [key labels](../language/keys.md#reading-the-samples) and base size for other text. |
| `font` | `"Lato"` | Nonblank family name matching the faces. |
| `regular` | `"fonts/Lato-Regular.ttf"` | Nonblank path to the 400 face. |
| `bold` | `"fonts/Lato-Bold.ttf"` | Nonblank path to the 700 face. |

Supply a nonempty [kinds table](kinds.md) and complete [light and dark palettes](../styling/palette.md). The values above come from the starter. Omitting a required key is an error.

## Optional settings

| Key or table | Default | Example and effect |
| --- | --- | --- |
| `numbered` | `false` | `true` shows [step numbers](../language/numbering.md) on every diagram in the project. |
| `mode` | `"auto"` | `"light"` or `"dark"` fixes the [colour scheme](../rendering/svg.md). |
| `font_delivery` | Host dependent | `"name"`, `"link"` or `"embed"` selects [font delivery](../rendering/fonts.md). |
| `font_license` | Omitted | `"fonts/OFL.txt"` accompanies the default family. |
| `contrast_check` | `"warn"` | `"error"` rejects a low ratio. `"off"` disables [checking](../styling/contrast.md). |
| `[canvas]` | Paper | `background = "none"` with `surface = "paper"` gives a transparent drawing. |
| `[title]` | Bold in `ink` | Set the [diagram title](#diagram-title) size, colour and font. |
| `[fonts.key]` | Only `default` registered | Add a [font pair](../styling/typography.md) for a specific text field. |
| `[role_styles.node]` | Built-in defaults | `radius = 0` squares all nodes unless overridden. |
| `[kind_styles.component]` | Inherit | `radius = 8` sets the radius for one alias. |
| `[styles.highlight]` | No named styles | `stroke_width = 3` applies to items carrying `@highlight`. |

## Diagram title

The optional `[title]` table styles a [title statement](../language/titles.md). It does not add a title. Every setting is optional. The title always uses the bold face.

| Key | Default | Values |
| --- | --- | --- |
| `size` | `title_px` + 4, limited to 8–72 px | Integer from 8 to 72 |
| `colour` | `"ink"` | `"#RRGGBB"`, `"#RRGGBBAA"`, `"none"`, `"paper"`, `"fill"`, `"ink"`, `"line"` or `"canvas"` |
| `font` | `"default"` | `"default"` or a [registered family key](../styling/typography.md#register-another-family) |

Append these tables to the starter project to draw a 24 px title with a separate colour for each mode.

```toml
[title]
size = 24
font = "default"

[title.light]
colour = "#2f5d8a"

[title.dark]
colour = "#9cc4ff"
```

Only `colour` can vary by mode. Each mode inherits the shared colour unless overridden. A non-table `title`, an unknown key, an invalid value, an unregistered font or a mode-specific size or font gives [CONFIG](../diagnostics/index.md#config). A character missing from the bold face gives [GLYPH](../diagnostics/index.md#glyph) at that character.

## Complete starter project

Save {download}`the starter TOML <../gallery/core/portable.toml>` as `diagram.toml` beside the starter's `fonts/` directory. For a single render, CLI, Python or MyST [options](../reference.md#cli-python-and-myst) override corresponding project settings without modifying the file.

```{literalinclude} ../gallery/core/portable.toml
:language: toml
```
