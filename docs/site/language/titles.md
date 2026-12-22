# Diagram titles

Write `title "Release pipeline"` on its own line anywhere outside all frames. A diagram can have one title. It appears in bold, centred 16 px above the drawing. The boxes, labels and routes move together.

:::{container} comparison

```{literalinclude} title.diagram
:language: text
```

```{diagram}
:alt: Release pipeline fits on one line above Builder and Registry. Builder publishes to Registry.

title "Release pipeline"
group "Build" across {
    a = component "Builder"
    b = component "Registry"
}
a -> b "Publish"
```

:::

The starter draws the title at 20 px in the palette's `ink` colour. Set its [size, colour and font](../configuration/settings.md#diagram-title) in `[title]`. Role and kind styles do not affect it.

## Wrapping

Stack the same components and the drawing narrows from 304 px to 120 px. The title now takes two lines even though the project allows 480 px.

:::{container} comparison

```{literalinclude} title-wrap.diagram
:language: text
```

```{diagram}
:alt: Release pipeline wraps to two lines above Builder, which publishes to Registry below it.

title "Release pipeline"
a = component "Builder"
b = component "Registry"
a -> b "Publish"
```

:::

A title wraps to the drawing's own width. A narrow drawing can give you a tall title. Lines can break at spaces or before a `(` that follows a letter. `wrap_px` controls message labels only.

A word wider than the drawing widens the page. The drawing stays centred and the other lines still wrap to the original drawing width. If a word exceeds the [width cap](../layout/width.md), the renderer reports [WIDTH](../diagnostics/index.md#width) at the title before laying out the drawing. Shorten the word, reduce `size` under `[title]` or raise the cap. A width problem in the drawing can appear once the title fits.

## Alternative text

Keep supplying alt text. It names the image. The SVG description starts with the diagram title, followed by the messages in order. For both examples it reads `Release pipeline. 1. Builder to Registry: Publish.`

## Syntax errors

A second title gives [SYNTAX](../diagnostics/index.md#syntax) and points back to the first. A title inside a frame, a second string, an `@style` or any other trailing token also gives `SYNTAX`. A file containing only a title also fails. Declare an element.

You can still use `title` as an ID, as in `title = component "Builder"`. If your project maps `title` to a frame kind, keep the opening brace on the same line. `title "Build" {` opens a frame. Without `{`, the line declares a diagram title and the closing `}` can give "Unmatched closing brace".
