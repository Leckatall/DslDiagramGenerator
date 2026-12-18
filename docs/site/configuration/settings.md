# Project settings

A project is a closed TOML document. Unknown keys, duplicate assignments and values of the wrong type fail validation. Put scalar settings before the first table header. Pixel values are integers in CSS pixels.

## Required settings

| Key | Starter value | Type and effect |
| --- | --- | --- |
| `width` | `480` | Positive integer. [Maximum drawing width](../layout/width.md). |
| `wrap_px` | `120` | Positive integer. [Message wrap target](../layout/wrapping.md). |
| `numbered` | `true` | Boolean. Display the ordinal on each message. |
| `title_px` | `16` | Positive integer. Base size for titles and headings. |
| `label_px` | `15` | Positive integer. Base size for other text. |
| `font` | `"Lato"` | Nonblank family name matching the faces. |
| `regular` | `"fonts/Lato-Regular.ttf"` | Nonblank path to the 400 face. |
| `bold` | `"fonts/Lato-Bold.ttf"` | Nonblank path to the 700 face. |

Supply a nonempty [kinds table](kinds.md) and complete [light and dark palettes](../styling/palette.md). The values above come from the starter. Omitting a required key is an error.

## Optional settings

| Key or table | Default | Example and effect |
| --- | --- | --- |
| `mode` | `"auto"` | `"light"` or `"dark"` fixes the [colour scheme](../rendering/svg.md). |
| `font_delivery` | Host dependent | `"name"`, `"link"` or `"embed"` selects [font delivery](../rendering/fonts.md). |
| `font_license` | Omitted | `"fonts/OFL.txt"` accompanies the default family. |
| `contrast_check` | `"warn"` | `"error"` rejects a low ratio. `"off"` disables [checking](../styling/contrast.md). |
| `[canvas]` | Paper | `background = "none"` with `surface = "paper"` gives a transparent drawing. |
| `[fonts.key]` | Only `default` registered | Add a [font pair](../styling/typography.md) for a specific text field. |
| `[role_styles.node]` | Built-in defaults | `radius = 0` squares all nodes unless overridden. |
| `[kind_styles.component]` | Inherit | `radius = 8` sets the radius for one alias. |
| `[styles.highlight]` | No named styles | `stroke_width = 3` applies to items carrying `@highlight`. |

## Complete starter project

Save {download}`the starter TOML <../gallery/core/portable.toml>` as `diagram.toml` beside the starter's `fonts/` directory. For a single render, CLI, Python or MyST [options](../reference.md#cli-python-and-myst) override corresponding project settings without modifying the file.

```{literalinclude} ../gallery/core/portable.toml
:language: toml
```
