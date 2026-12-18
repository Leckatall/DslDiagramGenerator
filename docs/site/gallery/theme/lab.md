(water-testing)=
# Kind aliases — water testing

The project maps [two aliases](../../configuration/kinds.md), `station` and `sample`, to the same box provider.

<!-- preview -->

```{diagram}
:alt: The water lab tests a sample of river water.

lab = station "Water lab"
vial = sample "River water"
lab -> vial "tests"
```

<!-- /preview -->

Look under `[kinds]` in the project file. Both `station` and `sample`
map to `box`. Neither inherits the blue job style from [Build](build.md),
even though a job also uses a box.

## Source

```{literalinclude} lab.diagram
:language: text
```

## Render it locally

Save {download}`lab.diagram <lab.diagram>` and
{download}`portable.toml <portable.toml>` beside the fonts in your
[gallery folder](../../quickstart.md#try-a-gallery-example).

```sh
uv run --locked --extra sphinx dsl-diagram gallery/lab.diagram --config gallery/portable.toml --alt "The water lab tests a sample of river water." -o gallery/lab.svg
```

<span id="try-one-change"></span>

## Style one alias

In `portable.toml`, append a `[kind_styles.sample]` table with
`radius = 0` on the next line. Only River water gets square corners.
The shared shape still lets you style its two uses independently.

Read [the rules for combining styles](../../reference.md#style-order).
