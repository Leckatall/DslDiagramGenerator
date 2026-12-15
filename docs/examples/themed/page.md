# One theme, three flows

```{diagram}
:alt: Compile builds and publishes Release

stage "Build" across @internal {
    compile = job "Compile" "Build the distributable" "CI job"
    output = artifact "Release" @highlight
}
compile -> output "publishes" @highlight
```

```{diagram}
:alt: Fetch sources archives a source bundle

stage "Package" {
    fetch = job "Fetch sources"
    bundle = artifact "Source bundle"
}
fetch -> bundle "archives"
```

```{diagram}
:alt: The water lab tests a river water sample

lab = station "Water lab"
vial = sample "River water"
lab -> vial "tests"
```
