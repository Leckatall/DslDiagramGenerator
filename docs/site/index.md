(dsldiagramgenerator)=
# DslDiagramGenerator reference

DslDiagramGenerator renders a text diagram as SVG. The diagram defines elements, groups and messages. A TOML project file defines the vocabulary, appearance and size limits.

(choose-a-starting-point)=
## Contents

```{toctree}
:caption: Introduction
:maxdepth: 1

quickstart
reference
```

```{toctree}
:caption: Language reference
:maxdepth: 1

language/syntax
language/titles
language/nodes
language/frames
language/messages
language/keys
language/numbering
language/styles
```

```{toctree}
:caption: Layout
:maxdepth: 1

layout/order
layout/across
layout/down
layout/nesting
layout/under
layout/width
layout/wrapping
```

```{toctree}
:caption: Message routing
:maxdepth: 1

routing/direct
routing/bypass
routing/via
routing/limits
```

```{toctree}
:caption: Configuration
:maxdepth: 1

configuration/discovery
configuration/settings
configuration/kinds
```

```{toctree}
:caption: Styling
:maxdepth: 1

styling/palette
styling/contrast
styling/typography
styling/shapes
styling/messages
styling/arrowheads
styling/precedence
```

```{toctree}
:caption: Rendering
:maxdepth: 1

tutorials
rendering/cli
rendering/python
rendering/sphinx
rendering/svg
rendering/fonts
```

```{toctree}
:caption: Extensions
:maxdepth: 1

extensions/providers
extensions/custom
```

```{toctree}
:caption: Diagnostics
:maxdepth: 1

diagnostics/index
```

```{toctree}
:caption: Worked examples
:maxdepth: 1

gallery/index
```

(read-the-two-arrows)=
## Starter diagram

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

The `across` frame puts Client and Service side by side. The second message reverses the endpoints. In the [starter configuration](reference.md#project-file), `notification` selects a dashed line.

## Inside the project

The [v1 specification](https://github.com/Leckatall/DslDiagramGenerator/blob/main/docs/spec.md) defines the language contract. The [maintainer handbook](https://github.com/Leckatall/DslDiagramGenerator/blob/main/docs/handbook/README.md) describes the implementation. The [layout studies](https://github.com/Leckatall/DslDiagramGenerator/blob/main/docs/examples/README.md) compare early designs and measured drawings.
