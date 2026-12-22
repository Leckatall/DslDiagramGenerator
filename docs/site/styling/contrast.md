# Contrast checking

`contrast_check` controls what happens when a measured colour pair falls below its required ratio. The renderer checks both schemes. It checks diagram titles, key text, message shafts and heads against the canvas surface. Message labels and results are checked against their backing, or the canvas surface without one. It checks a frame's heading against the fills painted behind it, including those of the frames around it. Review other nested fills visually too.

| Content | Minimum ratio |
| --- | --- |
| Ordinary text | 4.5 to 1 |
| Text at least 24 px, or bold text at least 19 px | 3 to 1 |
| Message lines and heads | 3 to 1 |

A [diagram title](../language/titles.md) is always bold. The starter's 20 px title needs 3 to 1. Below 19 px it needs 4.5 to 1. A `CONFIG` finding points to the title colour in the project file, or to the title statement when the default colour applies.

For text in nodes, transits and frames, message labels and results, message lines and heads, the finding points to the setting that gave the affected mode its colour. That is the setting for that mode, or the shared one. If neither exists, it is `ink` (text) or `line` (results, lines and heads) under `[light]` or `[dark]`. A setting that names a palette colour, such as `title_colour = "ink"`, is reported itself.

The [key](../language/keys.md) uses the regular text threshold for all its text, including bold terms and headings. It needs 4.5 to 1 below 24 px and 3 to 1 at 24 px or above. A "Diagram key text" finding points to `light.ink` or `dark.ink` for the affected mode.

Line samples in a key are checked even when they match no message. Only lines and samples with a head get an arrowhead check. Shape samples get no contrast check.

## Low contrast example

Add this table to the starter configuration. Render a message in light mode. White text on the white label backing has a ratio of 1 to 1.

```toml
[role_styles.message.light]
label_colour = "#ffffff"
```

| Top-level value | Result |
| --- | --- |
| `"warn"` (default) | `CONFIG` warning. The CLI writes the SVG and exits 0. Python includes it in `result.diagnostics`. Sphinx logs it and `-W` fails the build. |
| `"error"` | The render fails with `CONFIG`. The CLI exits 2. |
| `"off"` | The contrast check is skipped. |

Set `label_colour = "ink"` to restore the light palette's text colour. Use arrowheads, explicit labels or dash patterns as additional cues when colour conveys meaning.
