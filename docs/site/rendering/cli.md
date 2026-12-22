# Command line (`dsl-diagram`)

`dsl-diagram SOURCE --alt TEXT [options]` renders one input. Run the examples after [creating the starter project](../quickstart.md). In a checkout, prefix the command with `uv run --locked --extra sphinx` if the environment is inactive.

```sh
dsl-diagram demo/starter.diagram --alt "Client sends a request and Server replies" --width 360 --wrap-px 92 -o demo/narrow.svg
```

This writes a 324 × 256 SVG. Without `--wrap-px 92` the width cap is too small and the command exits 1.

## Input and output

| Argument | Meaning and example |
| --- | --- |
| `source` | Required UTF-8 file path such as `demo/starter.diagram`. Use `-` for stdin. |
| `--alt` | Required nonblank description of the relationship shown. |
| `-o`, `--output` | Write a file, for example `-o demo/result.svg`. Omit to write SVG to stdout. |
| `--config` | Select a [project file](../configuration/discovery.md), for example `--config demo/diagram.toml`. |
| `--provider` | Enable an installed entry point. Repeat for additional providers, as in `--provider elbow --provider pulse`. |
| `-h`, `--help` | Print usage and exit. |
| `--version` | Print the installed program version and exit. |

## Per-render overrides

| Option | Example and effect |
| --- | --- |
| `--width` | `--width 360` sets the whole drawing cap in pixels. |
| `--wrap-px` | `--wrap-px 92` sets the message wrap target. Both pixel options require a positive integer. |
| `--numbered`, `--unnumbered` | Show or hide ordinal prefixes. Without either, the project decides, and its default is hidden. Choose at most one. |
| `--mode` | `--mode dark` forces dark. Other choices are `light` and `auto`. |
| `--fonts` | `--fonts embed` includes font data. Other choices are `link` and `name`. |
| `--instance` | `--instance flow2` sets a nonempty key for inline SVG IDs. Defaults to `diagram`. |
| `--scheme-attribute` | `--scheme-attribute data-theme` selects an ancestor attribute in auto mode. |
| `--scheme-light`, `--scheme-dark` | `--scheme-light day --scheme-dark night` maps values. Repeat a flag to accept multiple values. |

## Exit status

The CLI writes diagnostics to stderr. Exit **0** means success, including contrast warnings. Exit **1** means a diagram or provider execution failure. Exit **2** means a usage, I/O, project, font or provider loading error. The highest applicable status wins. A failed render leaves an existing output file unchanged. See the [diagnostic index](../diagnostics/index.md).
