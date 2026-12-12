# DslDiagramGenerator

An extensible diagram generator for software documentation. The goal is to let authors
describe relationships in text and let each project define how its diagrams look and behave.

The project is in design. Start with the [proposed v1 specification](docs/spec.md)
to follow a seven-step lookup from source text to SVG. The [worked examples](docs/examples/README.md)
include measured layout sketches, a geometry checker and expected diagnostics.

The [chess case study](docs/chess-diagrams.md) explains why a request and its reply
need to pass through the same port and what broke in earlier renderings.
