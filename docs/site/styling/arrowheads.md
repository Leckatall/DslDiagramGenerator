# Arrowheads

`head` sets the arrowhead colour independently of the shaft. It defaults to the palette token `line`. To colour both parts together, set both `stroke` and `head` to the same value, for example `"ink"`.

## Head size

`head_size` is the triangle's length and width in CSS pixels. Accepted values are even integers from **6 to 24**. The default is **10**.

:::{container} comparison

```{literalinclude} plain.diagram
:language: text
```

```{diagram}
:alt: Read ends in the default filled 10 pixel arrowhead.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
```

:::

Use the {download}`styling project <portable.toml>` beside the [starter fonts](../quickstart.md) as `diagram.toml` to reproduce these examples.

```toml
[styles.large]
head_size = 18
```

:::{container} comparison

```{literalinclude} large.diagram
:language: text
```

```{diagram}
:alt: The filled head is now 18 pixels long and wide.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read" @large
```

:::

The wider head increases the measured drawing from 290 × 116 to 298 × 122 px. A size of 17 fails with `CONFIG` because it is odd.

## Head style

`head_style` accepts `"filled"` (default) and `"hollow"`. The outline of a hollow head needs room around its opening. For a thick shaft, increase the head size or reduce the stroke width.

```toml
[styles.hollow]
head_size = 18
head_style = "hollow"
```

:::{container} comparison

```{literalinclude} hollow.diagram
:language: text
```

```{diagram}
:alt: The 18 pixel head is hollow. The boxes and shaft retain their positions.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read" @hollow
```

:::

Changing only the fill style preserves the 298 × 122 layout.
