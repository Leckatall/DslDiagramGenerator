# Python API (`render`)

`dsl_diagram.render(text, *, …)` renders one diagram from a string. Pass all remaining arguments by keyword. A successful call returns a `RenderResult`. Failures raise `DiagramError` with no partial result.

```python
from pathlib import Path
from dsl_diagram import DiagramError, render

path = Path("demo/starter.diagram")
try:
    result = render(
        path.read_text(encoding="utf-8"),
        source=str(path),
        alt="Client sends a request and Server replies",
        width=360,
        wrap_px=92,
        font_base=path.parent,
    )
except DiagramError as error:
    for problem in error.diagnostics:
        print(problem.code.value, problem.message)
    raise
else:
    print(result.geometry.width, result.geometry.height)
    print(result.geometry.node("server").rect)
    path.with_name("narrow.svg").write_text(result.svg, encoding="utf-8")
```

The [starter project](../quickstart.md) supplies the source, TOML and fonts. With those inputs the first line gives the drawing dimensions and the second gives Server's rectangle.

```text
324 256
Rect(x=196, y=80, width=96, height=144)
```

Removing `wrap_px=92` produces `WIDTH`.

## Parameters

| Parameter | Default | Use |
| --- | --- | --- |
| `text` | Required | The diagram body, without MyST fences. |
| `source` | `None` | String naming the input for diagnostics and project lookup. It does not read the file. |
| `config` | `None` | Explicit string or path such as `Path("demo/diagram.toml")`. |
| `providers` | `()` | Enabled entry names, for example `["elbow"]`. |
| `instance` | `"diagram"` | Nonempty instance key. Use `"flow2"` for a second inline figure. |
| `alt` | `None` | Supply nonblank text on every render. Missing text produces `ALT`. |
| `width`, `wrap_px` | `None` | Positive integer cap and wrap target in pixels. Boolean values are invalid. |
| `numbered` | `None` | `True` shows prefixes, `False` hides them. `None` uses the project setting. |
| `mode` | `None` | `"auto"`, `"light"` or `"dark"`. |
| `scheme_attribute`, `scheme_values` | `None` | [Ancestor attribute and value lists](svg.md), for example `"data-theme"` and `{"light": ["day"], "dark": ["night"]}`. |
| `fonts` | `None` | `"name"`, `"link"` or `"embed"`. |
| `font_base` | `None` | Directory where the SVG will be served. Required for [linked fonts](fonts.md). |

Leave an override at `None` to inherit the project setting or host default.

## RenderResult and Scene

- `svg` contains the complete SVG string.
- `geometry` is a `Scene` with `width`, `height`, `nodes`, `frames`, `edges`, `looks` and `canvas`. Look up `node("server")` by ID, `frame(scene.frames[0].key)` or `edge(scene.edges[0].key)` by model key, where `scene = result.geometry`. Compare `geometry_key()` values to ignore paint-only differences.
- `diagnostics` contains nonfatal `Diagnostic` records. Read their `code`, `message`, `span`, `option`, `related` and `fix` fields where available.
- `dependencies` lists paths read during rendering, including project and font files. Use these paths to invalidate cached output.
