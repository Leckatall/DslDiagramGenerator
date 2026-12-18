(build-a-release)=
# Style overrides — build pipeline

The [style layers](../../styling/precedence.md) supply different parts of the drawing. A kind sets the artifact's shape and an annotation changes its border.

<!-- preview -->

```{diagram}
:alt: Compile publishes the Release artifact. Both the publishing arrow and Release have the highlight style.
:mode: light

stage "Build" across @internal {
    compile = job "Compile" "Build the distributable" "CI job"
    output = artifact "Release" @highlight
}
compile -> output "publishes" @highlight
```

<!-- /preview -->

The `job` and `artifact` kinds supply the blue and amber fills. The
`@internal` frame supplies the dashed outline and label colour. The two
`@highlight` annotations change the arrow and the artifact border.

## Source

```{literalinclude} build.diagram
:language: text
```

## Compare the palettes

```{diagram}
:alt: Compile publishes Release in a fixed dark palette.
:mode: dark

stage "Build" across @internal {
    compile = job "Compile" "Build the distributable" "CI job"
    output = artifact "Release" @highlight
}
compile -> output "publishes" @highlight
```

The upper drawing uses `:mode: light` and the lower one uses `:mode: dark`.
Compare the strokes on Release. The dark palette uses a lighter red to
keep the outline visible. Both drawings measure 362 × 148. Change
`--mode light` to `--mode dark` below to render the second version,
or omit the override to follow the viewer's colour scheme.

## Render it locally

Save {download}`build.diagram <build.diagram>` and
{download}`portable.toml <portable.toml>` beside the fonts in your
[gallery folder](../../quickstart.md#try-a-gallery-example).

```sh
uv run --locked --extra sphinx dsl-diagram gallery/build.diagram --config gallery/portable.toml --mode light --alt "Compile publishes the Release artifact. Both the publishing arrow and Release have the highlight style." -o gallery/build.svg
```

<span id="try-one-change"></span>

## Remove the message override

Remove only the last `@highlight`, on the message. The arrow returns to
its usual weight. Release keeps its red outline because the artifact has
its own annotation.

Compare [a package that uses only kind defaults](package.md).
