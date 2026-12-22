# Maintainer handbook

When a service moves or a message changes, a diagram can need several edits.
The label may wrap, the boxes may move and two arrows may now cross. Here the
author records the participants, their grouping and the order of messages in
text. The renderer measures the words, places the boxes and routes the arrows.
If a route cannot fit, a diagnostic can point back to the line that asked for it.

For example, in [Opening Explorer](../examples/opening.diagram#L16-L22),
`adapter under port` places a service below an interface. A message with
`via port` asks for a passage through that interface. One instruction affects
where the service sits. The other affects how an arrow reaches it.

For theme changes, start with the [portable project](../authoring.md)
and the [property table](../../dsl_diagram/_style.py). Trace the
[winning value](model.md#what-resolution-adds) before debugging paint.

## Fast reading path

1. Read the map below to find where a decision is made.
2. Follow [two arrows through Opening Explorer](walkthrough.md). You can
   check the route, the SVG and a surprising one-pixel change in width
   without setting up a debugger.
3. For a first change, read [the change guide](changes.md) and run the
   test closest to the behaviour you want to preserve.

For installation and a first render, use the [quick start](../../README.md#render-your-first-diagram).
The [v1 specification](../spec.md) describes the intended behaviour. The
[example gallery](../examples/README.md) contains design sketches. Use the
[integration tests](../../tests/test_examples.py) to see which properties
the renderer is actually checked against.

## How a render fits together

The [Sphinx extension](../../dsl_diagram/sphinx.py),
[Python function](../../dsl_diagram/__init__.py) and
[command line](../../dsl_diagram/cli.py) share
[`_pipeline`](../../dsl_diagram/__init__.py#L266).

```mermaid
flowchart TD
    Python["Python render"] --> P["_pipeline"]
    Sphinx --> P
    CLI --> P
    P --> C["Load project, apply overrides, load fonts and providers"]
    C --> A["Parse statements"]
    T["Diagram text"] --> A
    A -->|Document| R["Resolve names, content and styles"]
    C -. "project and providers" .-> R
    R -->|ResolvedDiagram| D["Plan rows, legs and bypass sides"]
    D --> B["Measure items and plan labels"]
    C -. "fonts, project and providers" .-> B
    B --> X["Size boxes and place them horizontally"]
    B --> Y["Place rows and horizontal tracks"]
    X --> L["Set final lanes and bypass channels"]
    L --> J["Join legs and transit passages"]
    Y --> J
    J --> G["Draft.scene validates routes and checks width"]
    G --> M["Scene"]
    G -->|WIDTH| W["Check alternative wraps for advice"]
    M --> V["render_svg and font delivery"]
    M -->|geometry| O["RenderResult"]
    V -->|svg| O
```

**Text becomes a model.** [Parsing](../../dsl_diagram/_parser.py)
keeps statements and their source locations.
[Resolution](../../dsl_diagram/_resolution.py) connects names to declarations
and looks up kinds in the project's vocabulary. For example,
[the chess configuration](../examples/chess.toml#L10-L16) maps
`notification` to `dashed`. The author can use a word that describes the
interaction while the renderer knows how to draw it.

**Layout plans each leg before placing it.** Follow one attempt through
[`_Layout.run`](../../dsl_diagram/layout.py). The [topology](../../dsl_diagram/_topology.py)
splits messages at transits and assigns each leg a track, lane or
[bypass](layout.md#when-a-bypass-fits). [Measurement](../../dsl_diagram/_measurement.py)
uses the chosen sides to ask providers for space.
[`place_horizontally`](../../dsl_diagram/_horizontal.py) and
[`place_vertically`](../../dsl_diagram/_vertical.py) read the same
measurements and label plan. [Routing](../../dsl_diagram/_routing.py)
combines the resulting coordinates into rectangles, arrows and label boxes.

**Geometry is checked before output.** [`Draft.scene`](../../dsl_diagram/_geometry.py)
checks the routes, measures the drawing and applies the cap. On `WIDTH`,
[advice](walkthrough.md#keep-the-original-words) can explain how to fit
the diagram. [`check_bands`](../../dsl_diagram/_bands.py) checks title and key
text before layout. [`flow_key`](../../dsl_diagram/_key.py) places the
groups and entries after layout so a shape sample can copy the first
matching item's painted rectangle. `add_bands` fits the title and key
independently to the drawing's width. Width advice includes both in the reported size.
On success, the
[`Scene`](../../dsl_diagram/_scene.py) holds the boxes, text and
arrow geometry that [`render_svg`](../../dsl_diagram/svg.py#L482) serialises.
The SVG also uses the project's palettes and font family. The Python
result keeps both geometry and markup. If an arrow looks wrong, compare
`result.geometry.edge(3).points` with the group marked `data-edge="3"` in
`result.svg`. A bend already in the wrong place in the scene takes you back
to layout. If only the SVG is wrong, start with [`_Writer.edge`](../../dsl_diagram/svg.py).

## Follow an import to its definition

The pipeline calls [`dsl_diagram.language`](../../dsl_diagram/language.py)
to read the project, parse the source and resolve names. Follow each
import to the private module that implements that step. The stages share
records through [`dsl_diagram.model`](../../dsl_diagram/model.py). You can
import a record such as `Scene` without loading the parser or layout.

For a provider, start with the [API 1 protocol](providers.md#what-the-host-asks-for).
Import built-ins such as `BoxProvider` from
[`dsl_diagram.providers`](../../dsl_diagram/providers.py). To trace a rejected
result, follow the [checked call](providers.md#where-to-check-your-own-results)
from layout or geometry.

## Find the next chapter

| Question | Read |
| --- | --- |
| How does a source line acquire an identity and a meaning? | [Language and model](model.md) |
| What moves when a label grows? | [Layout](layout.md) |
| Who decides whether an arrow can turn inside a shape? | [Providers](providers.md) |
| How does a scene reach a file or a Sphinx page? | [Output](output.md) |
| Which choices are documented and which can we only infer? | [Decisions](decisions.md) |
| Where should I make and test a change? | [Changes](changes.md) |
