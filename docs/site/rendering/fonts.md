# Font delivery (`fonts` and `font_base`)

The renderer measures the same project font files in all three modes. Delivery controls how the viewer obtains them. A host override wins over the project setting `font_delivery`.

| Value | Default when unspecified | Effect |
| --- | --- | --- |
| `name` | CLI stdout and Python without `font_base` | Uses family names. The viewer needs matching installed or site fonts. Substitution can change the fit. |
| `link` | CLI file output, Sphinx and Python with `font_base` | Uses relative URLs. Keep the files reachable from the output directory. |
| `embed` | Explicit only | Includes full font data. The SVG grows but can be viewed without a separate font folder. |

## Linked fonts from Python

```python
from pathlib import Path
from dsl_diagram import render

path = Path("demo/starter.diagram")
out = path.with_suffix(".svg")
figure = render(path.read_text(encoding="utf-8"), source=str(path),
                alt="Client sends a request and Server replies",
                fonts="link", font_base=out.parent)
out.write_text(figure.svg, encoding="utf-8")
```

`font_base` is the output directory. The input fonts still resolve against the [project file](../configuration/discovery.md). With `fonts="link"` and no `font_base`, Python falls back to family names. The SVG then contains no `@font-face` rules. Linking also falls back to names when a relative path cannot be formed, for example across two Windows drives.

## Compare standalone files

```sh
dsl-diagram demo/starter.diagram --alt "Client requests a result" --fonts name -o demo/named.svg
dsl-diagram demo/starter.diagram --alt "Client requests a result" --fonts embed -o demo/embedded.svg
```

The first SVG relies on Lato being available to the viewer. The second contains the font data. Set `font_license = "fonts/OFL.txt"` for the starter family and use `license` inside additional font tables. Check redistribution rights and keep supplied licence and attribution files with distributed faces.
