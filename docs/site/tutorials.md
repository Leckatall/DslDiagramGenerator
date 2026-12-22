(from-a-sketch-to-a-page)=
# The same diagram in three interfaces

Use the unmodified [starter project](quickstart.md) in `demo/`. In each interface the input below produces the same 366 × 216 drawing. All commands run from the checkout root.

(give-a-message-a-direction)=
## Command line

```sh
uv run --locked --extra sphinx dsl-diagram demo/starter.diagram --alt "Client sends a request to Server, which returns the result." -o demo/starter.svg
```

## Draw the service boundary

:::{container} comparison

```{literalinclude} gallery/core/starter.diagram
:language: text
```

```{diagram}
:alt: Client sends a request to Server, which returns the result.

group "Starter" across {
    client = component "Client"
    group "Service" {
        server = component "Server" @highlight
    }
}
client -> server "Sends request"
server -> client "Returns result" notification
```

:::

The inner frame surrounds Server. The message IDs still reference the boxes across that boundary. Compare [flat and nested frames](gallery/core/cache.md).

## Use the same input from Python

```python
from pathlib import Path
from dsl_diagram import render

path = Path("demo/starter.diagram")
result = render(
    path.read_text(encoding="utf-8"),
    source=str(path),
    alt="Client sends a request to Server, which returns the result.",
    font_base=path.parent,
)
print(result.geometry.width, result.geometry.height)
path.with_suffix(".svg").write_text(result.svg, encoding="utf-8")
```

The printed dimensions are `366 216`. The [Python API](rendering/python.md) uses `source` to find the project and `font_base` to calculate font URLs for the saved SVG.

## Put the exchange in MyST

Use the [Sphinx configuration](rendering/sphinx.md) in `demo/conf.py`. Copy the following into `demo/index.md`.

```text
# Client and service

~~~{diagram}
:alt: Client sends a request to Server, which returns the result.

group "Starter" across {
    client = component "Client"
    group "Service" {
        server = component "Server" @highlight
    }
}
client -> server "Sends request"
server -> client "Returns result" notification
~~~
```

```sh
uv run --locked --extra sphinx sphinx-build -E -W -b html demo build/manual
```

Open `build/manual/index.html`. The figure is inline. Sphinx assigns its instance key and copies the linked font files into the build.

## Give several diagrams a common style

All three renders selected `demo/diagram.toml`. Change `stroke_width` in `[styles.highlight]` from 3 to 4 and repeat the renders. Only the highlighted server receives the new border width. See [style precedence](styling/precedence.md).
