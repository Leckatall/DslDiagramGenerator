# Sphinx and MyST (`diagram`)

Install the [Sphinx extra](../quickstart.md) and add these settings to `conf.py`. Use Markdown pages with the MyST parser.

```python
project = "Service manual"
extensions = ["myst_parser", "dsl_diagram.sphinx"]
```

## Directive options

A `diagram` fence takes no positional argument. Place each option on its own line, followed by a blank line and the diagram source. With a starter `diagram.toml` and `fonts/` beside the page, this renders a single arrow.

```text
~~~{diagram}
:alt: Client reads from API
:width: 360
:wrap-px: 108
:mode: light
:fonts: link

a = component "Client"
b = component "API"
a -> b "Read"
~~~
```

| Option | Behaviour |
| --- | --- |
| `:alt:` | Required, nonblank figure description. |
| `:numbered:` or `:unnumbered:` | Valueless flags. `:numbered:` shows [step numbers](../language/numbering.md), which are off by default. `:unnumbered:` hides them in a project that sets `numbered = true`. Choose at most one. |
| `:width:` and `:wrap-px:` | Positive integers for total width and label wrapping in CSS pixels. |
| `:mode:` | `auto`, `light` or `dark`. |
| `:fonts:` | `link`, `embed` or `name`. Defaults to linked files unless the project specifies otherwise. |

## Build settings

Set the following in `conf.py`. They apply to every page. The example assumes `shared/project.toml` exists in the configuration directory.

```python
diagram_config = "shared/project.toml"
diagram_providers = ["elbow"]
diagram_scheme_attribute = "data-theme"
diagram_scheme_values = {"light": ["day"], "dark": ["night"]}
diagram_on_error = "raise"
```

| Setting | Default and effect |
| --- | --- |
| `diagram_config` | `None`. Use the project beside each page. An explicit path replaces page lookup. |
| `diagram_providers` | Empty list. Enable only trusted installed providers. |
| `diagram_scheme_attribute` | `None` uses `data-dsl-color-scheme` for auto mode. |
| `diagram_scheme_values` | `None` recognises `light` and `dark`. The example maps `day` and `night` instead. |
| `diagram_on_error` | `"log"` logs a warning with the page location and leaves an alt-text placeholder. `"raise"` stops the build. |

## Build and error handling

```sh
uv run --locked --extra sphinx sphinx-build -E -W --keep-going -b html demo build/manual
```

HTML embeds inline SVG with a unique instance key per fence. Linked fonts and supplied licences are copied under `_static/dsl-diagram/fonts/`. Sphinx tracks project and font dependencies for rebuilds. Other output formats can fall back to alt text.

Change `b` to an undeclared `c` on the message line to see `UNKNOWN` at the page's line and column. With `-W` a warning fails the build. Restore `b` and rebuild. See [one input through all three interfaces](../tutorials.md).
