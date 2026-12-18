(package-the-source)=
# Kind defaults — source package

The [kind styles](../../styling/precedence.md) set the job and artifact colours without any annotations on the diagram.

<!-- preview -->

```{diagram}
:alt: Fetch sources archives a source bundle inside the Package stage.

stage "Package" {
    fetch = job "Fetch sources"
    bundle = artifact "Source bundle"
}
fetch -> bundle "archives"
```

<!-- /preview -->

Package stacks the job above the bundle. The stage has no direction on
its opening line, so the default `down` applies. Look for the square
corners on Source bundle.

## Source

```{literalinclude} package.diagram
:language: text
```

## Render it locally

Save {download}`package.diagram <package.diagram>` and
{download}`portable.toml <portable.toml>` beside the fonts in your
[gallery folder](../../quickstart.md#try-a-gallery-example).

```sh
uv run --locked --extra sphinx dsl-diagram gallery/package.diagram --config gallery/portable.toml --alt "Fetch sources archives a source bundle inside the Package stage." -o gallery/package.svg
```

<span id="try-one-change"></span>

## Change the frame direction

Put `across` between `"Package"` and `{` on the first line. The arrow
now runs left to right. The artifact keeps its shape because `artifact`
still selects the same style.

Use [the same theme in a laboratory](lab.md).
