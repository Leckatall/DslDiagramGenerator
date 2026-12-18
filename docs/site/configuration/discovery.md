# Project lookup (`diagram.toml`)

Each render uses exactly one project file. Without an explicit path the renderer looks for `diagram.toml` in the directory listed below. It never walks up to a parent directory.

| Input | Default directory | Explicit override |
| --- | --- | --- |
| CLI file | Directory of the input file | `--config` from the working directory |
| CLI stdin (`-`) | Working directory | `--config` from the working directory |
| Python text | Working directory, or directory of the file named by `source` | `config` from the working directory |
| MyST fence | Directory of the source page | `diagram_config` from the directory containing `conf.py` |

## Path example

```text
manual/
    conf.py
    shared/project.toml
    shared/fonts/
    guides/diagram.toml
    guides/page.md
    guides/request.diagram
```

From `manual/`, `dsl-diagram guides/request.diagram --alt "A request"` and a diagram in `guides/page.md` both select `guides/diagram.toml`. The CLI option `--config shared/project.toml` changes that invocation. Setting `diagram_config = "shared/project.toml"` in `conf.py` changes every page in the build.

Paths inside the selected file, including `regular = "fonts/Lato-Regular.ttf"`, are relative to that file. In the shared project this resolves inside `shared/fonts/`. A missing file produces [CONFIG](../diagnostics/index.md#config). The project must validate before any render overrides take effect.
