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

The [Sphinx extension](../../dsl_diagram/sphinx.py#L243) calls the public
[Python function](../../dsl_diagram/__init__.py#L38). That function and the
[command line](../../dsl_diagram/cli.py#L116) share
[`_pipeline`](../../dsl_diagram/__init__.py#L182-L214).

```mermaid
flowchart TD
    Sphinx --> Python["Python render"]
    Python --> P["_pipeline"]
    CLI --> P
    P --> C["Load project, apply overrides, load fonts and providers"]
    C --> A["Parse statements"]
    T["Diagram text"] --> A
    A -->|Document| R["Resolve names and kinds"]
    C -. "project and providers" .-> R
    R -->|ResolvedDiagram| D{"Does _stack.supports accept it?"}
    D -->|Yes| S["_stack.layout"]
    D -->|No| G["_Layout.run"]
    C -. "fonts, project and providers" .-> D
    S --> M["Scene"]
    G --> M
    M --> V["render_svg"]
    M -->|geometry| O["RenderResult"]
    V -->|svg| O
```

**Text becomes a model.** [Parsing](../../dsl_diagram/language.py#L315)
keeps statements and their source locations.
[Resolution](../../dsl_diagram/language.py#L381) connects names to declarations
and looks up kinds in the project's vocabulary. For example,
[the chess configuration](../examples/chess.toml#L10-L16) maps
`notification` to `dashed`. The author can use a word that describes the
interaction while the renderer knows how to draw it.

**The model takes one of two routes through layout.**
[`layout`](../../dsl_diagram/layout.py#L56-L61) chooses before placing anything.

| What the diagram contains | Where to look |
| --- | --- |
| Only ordinary nodes at the root, no placements and no `via` | [`_stack.supports` and `_stack.layout`](../../dsl_diagram/_stack.py#L52-L190) place a vertical stack. Adjacent messages use the gaps. Longer jumps go round the right side. |
| A frame, a transit element, a placement or a `via` | [`_Layout.run`](../../dsl_diagram/layout.py#L132-L142) groups items into rows, splits messages into legs, measures labels, allocates space and joins the routes. Opening Explorer takes this path. |

The stack can route a message past intervening boxes by nesting bypasses
on the right. The general path requires adjacent legs. [The worked
examples](layout.md) show why adding a frame can change which arrows fit.

**Both paths produce a drawing you can inspect.** A
[`Scene`](../../dsl_diagram/model.py#L618-L644) holds the boxes, text and
arrow geometry that [`render_svg`](../../dsl_diagram/svg.py#L298) serialises.
The SVG also uses the project's palettes and font family. The Python
result keeps both geometry and markup. If an arrow looks wrong, compare
`result.geometry.edge(3).points` with the group marked `data-edge="3"` in
`result.svg`. A bend already in the wrong place in the scene takes you back
to layout. If only the SVG is wrong, start with [`_edge`](../../dsl_diagram/svg.py#L271).

## Find the next chapter

| Question | Read |
| --- | --- |
| How does a source line acquire an identity and a meaning? | [Language and model](model.md) |
| What moves when a label grows? | [Layout](layout.md) |
| Who decides whether an arrow can turn inside a shape? | [Providers](providers.md) |
| How does a scene reach a file or a Sphinx page? | [Output](output.md) |
| Which choices are documented and which can we only infer? | [Decisions](decisions.md) |
| Where should I make and test a change? | [Changes](changes.md) |
