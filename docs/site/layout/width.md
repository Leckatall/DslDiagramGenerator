# Width limits (`width`)

`width` is a positive integer cap in CSS pixels for the entire SVG, including the diagram title, frames, labels, routes and [key](../language/keys.md#wrapping-and-width). A smaller drawing keeps its measured size. The renderer preserves font size and tries to fit the geometry inside the cap.

## A drawing below the limit

The starter cap is 480 px. This drawing needs 338 px.

:::{container} comparison

```{literalinclude} wrap.diagram
:language: text
```

```{diagram}
:alt: Load customer profile fits on two lines between the two boxes.
:width: 480

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Load customer profile"
```

:::

## A drawing above the limit

Changing only the cap to 320 px leaves the measured width at 338 px. The CLI reports `WIDTH` with a shortfall of 18 px. Changing the label wrap target to 65 px produces a 302 × 156 drawing within that same cap.

:::{container} comparison

```{literalinclude} wrap.diagram
:language: text
```

```{diagram}
:alt: The same message occupies three lines and fits within 320 pixels.
:width: 320
:wrap-px: 65

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Load customer profile"
```

:::

```sh
dsl-diagram wrap.diagram --alt "Client loads a customer profile from API" --width 320 --wrap-px 65 -o profile.svg
```

Save {download}`wrap.diagram <wrap.diagram>` in the [starter folder](../quickstart.md) and run the command there with the installed CLI. A width diagnostic may suggest a tested override. If a [diagram title](../language/titles.md#wrapping) contains a word wider than the cap, shorten the word, reduce the title size or increase the cap.
