(author-reference)=
# Syntax and option index

Use the [grammar](language/syntax.md) to check a statement or the [settings reference](configuration/settings.md) to check a project key. Examples below use the starter vocabulary unless otherwise indicated.

## Statements

| Form | Reference |
| --- | --- |
| `title "Release pipeline"` | [Diagram titles](language/titles.md) and [title settings](configuration/settings.md#diagram-title) |
| `a = component "API"` | [Nodes](language/nodes.md), [identifiers and escaping](language/syntax.md) |
| `a = component "API" "Handles requests" type "Service"` | [Description and type](language/nodes.md#description-and-type) |
| `group "App" across {` … `}` | [Frames](language/frames.md) and [nesting](layout/nesting.md) |
| `a -> b "Read"` | [Messages and default kind](language/messages.md) |
| `a -> b "Read" returns "Rows"` | [Results on the same arrow](language/messages.md#result-on-the-same-arrow) |
| `b --> a "Result"` | [Dashed messages](language/messages.md#dashed-arrow) |
| `a - b "Shared"` or `a -- b "Shared"` | [Lines without a head](language/messages.md#lines-without-a-head) |
| `b -> a "Done" notification` | [Replies](routing/direct.md) and [numbering](language/numbering.md) |
| `key {` … `}` | [Diagram keys, samples, terms and notes](language/keys.md) and [groups](language/keys.md#grouping-entries) |
| `a = component "API" @highlight` | [Named styles](language/styles.md) |

## Placement and routes

| Keyword or topic | Meaning |
| --- | --- |
| [`across`](layout/across.md) / [`down`](layout/down.md) | Horizontal row / vertical stack |
| [`b under a`](layout/under.md) | Align b's column with a |
| [`a -> b "Read" via dock`](routing/via.md) | Pass through a transit defined in the routing project |
| [Bypass](routing/bypass.md) | Skip a vertical sibling |
| [Limits](routing/limits.md) | Unsupported routes and conflicting constraints |

## Project file

Find [which file is selected](configuration/discovery.md), [all TOML settings](configuration/settings.md), the [complete starter](configuration/settings.md#complete-starter-project) and the [kind definitions](configuration/kinds.md). The [provider reference](extensions/providers.md) covers external names.

## Style order

[Inheritance and precedence](styling/precedence.md) · [Shapes](styling/shapes.md) · [Lines and labels](styling/messages.md) · [Arrowheads and `head_size`](styling/arrowheads.md#head-size) · [Text fields](styling/typography.md)

## CLI, Python and MyST

| Purpose | [CLI](rendering/cli.md) | [Python](rendering/python.md) | [MyST or conf.py](rendering/sphinx.md) |
| --- | --- | --- | --- |
| Alternative text | `--alt "…"` | `alt="…"` | `:alt: …` |
| Project path | `--config` | `config` | `diagram_config` |
| Enabled providers | `--provider elbow` | `providers=["elbow"]` | `diagram_providers` |
| [Width](layout/width.md) | `--width 360` | `width=360` | `:width: 360` |
| [Wrap](layout/wrapping.md) | `--wrap-px 92` | `wrap_px=92` | `:wrap-px: 92` |
| [Numbering](language/numbering.md) | `--numbered` / `--unnumbered` | `numbered=True` / `False` | `:numbered:` / `:unnumbered:` |
| Mode | `--mode dark` | `mode="dark"` | `:mode: dark` |
| Delivery | `--fonts embed` | `fonts="embed"` | `:fonts: embed` |
| Instance key | `--instance fig1` | `instance="fig1"` | Assigned automatically |
| Host attribute | `--scheme-attribute` | `scheme_attribute` | `diagram_scheme_attribute` |
| Scheme values | `--scheme-light` / `--scheme-dark` | `scheme_values` | `diagram_scheme_values` |

### Colours and fonts

[Palette tokens](styling/palette.md) · [Contrast](styling/contrast.md) · [SVG colour modes](rendering/svg.md) · [Font delivery and `font_base`](rendering/fonts.md)

## Diagnostics

Find the [code, location and correction](diagnostics/index.md) or go directly to [PLACEMENT](diagnostics/index.md#placement), [ROUTE](diagnostics/index.md#route) or [WIDTH](diagnostics/index.md#width).
