# Palettes and canvas

Each of `[light]` and `[dark]` must define exactly four opaque `#RRGGBB` colours. The starter's values are shown below.

| Token | Light | Dark | Default use |
| --- | --- | --- | --- |
| `paper` | `#ffffff` | `#121821` | Canvas, which frames show unless they set a `fill` |
| `fill` | `#e8f0fb` | `#1d2e45` | Box interiors |
| `ink` | `#16263d` | `#e6efff` | Text |
| `line` | `#2f5d8a` | `#9cc4ff` | Outlines, shafts, arrowheads and dividers |

## Light mode

:::{container} comparison

```{literalinclude} plain.diagram
:language: text
```

```{diagram}
:alt: Client reads from API on a fixed white background.
:mode: light

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
```

:::

## Dark mode

:::{container} comparison

```{literalinclude} plain.diagram
:language: text
```

```{diagram}
:alt: The same two boxes and arrow appear on a fixed dark background.
:mode: dark

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
```

:::

Only `mode` changed. Both results measure 290 × 116 px. See [automatic mode and host attributes](../rendering/svg.md).

## Canvas

```toml
[canvas]
background = "none"
surface = "paper"
```

`background` defaults to `paper`. A transparent background requires an opaque `surface` to represent the page underneath for contrast checks. An opaque background supplies its own default surface.

Style colours accept palette names, `#RRGGBB`, `#RRGGBBAA`, `none` and `canvas`. The last token resolves to the surface and cannot be used to define the canvas itself. For example, `label_backing = "canvas"` puts the surface colour behind the text.
