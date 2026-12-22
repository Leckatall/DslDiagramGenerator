# Text wrapping

`wrap_px` controls message labels and their [results](../language/messages.md#result-on-the-same-arrow). `content_wrap_px` controls descriptions, types and transit subtitles. Both are targets. An unbreakable word can exceed the target. Node titles, transit titles and frame headings stay on one line. A [diagram title](../language/titles.md#wrapping) wraps to the width of the drawing.

A [key](../language/keys.md#wrapping-and-width) wraps entries into rows. Each label can wrap beside its sample, independently of both wrap targets.

## Message labels

At `wrap_px = 120` the first line ends after “customer”.

:::{container} comparison

```{literalinclude} wrap.diagram
:language: text
```

```{diagram}
:alt: The two label lines read Load customer and profile.
:wrap-px: 120

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Load customer profile"
```

:::

At `wrap_px = 65` each word occupies a separate line. On a [numbered](../language/numbering.md) diagram the step number stays with the first word.

:::{container} comparison

```{literalinclude} wrap.diagram
:language: text
```

```{diagram}
:alt: The label wraps to Load, customer and profile.
:wrap-px: 65

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Load customer profile"
```

:::

The renderer takes the longest fitting prefix. It can break at a space or before an opening parenthesis after a letter. The parenthesis remains visible. Changing line breaks affects both [width](width.md) and height.

## Node and transit content

The default content target is 150 px. Set `content_wrap_px` from 40 to 1000 on a node or transit style. Each field wraps separately. Compare [the same description at two sizes](../styling/typography.md).
