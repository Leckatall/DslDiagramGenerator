# From statements to a diagram

[Handbook](README.md) · [Opening Explorer](walkthrough.md) · [Next – Layout](layout.md)

A diagram has three kinds of order. Declaration order puts boxes in a
frame. Message order numbers the arrows. A placement refers back to an
earlier item in the drawing. Moving a line can change one of these orders
while leaving the others intact.

## Read a small input

Using [the chess vocabulary](../examples/chess.toml), try reading this
from the point of view of the parser.

```text
a -> b "Fetch  moves"
group "Lookup" across {
    a = component "Session"
    b = component "Explorer"
}
```

The first line is legal even though neither name has been declared yet.
[`parse`](../../dsl_diagram/_parser.py#L288-L344) can record the two
names now and leave their meaning to [`resolve`](../../dsl_diagram/_resolution.py#L42-L188).
Inside the braces, `a` comes before `b`, so it goes on the left.
Move the message below the closing brace and it still has key 1. Swap
the declarations and the arrow now points left.

```mermaid
flowchart TD
    D["Document"] --> B["Root block and nested declarations"]
    D --> S["Message and placement statements"]
    B --> R["resolve"]
    S --> R
    K["Project kinds and provider registry"] --> R
    R --> M["ResolvedDiagram"]
    M --> F["Root Frame, key ()"]
    F --> G["Lookup frame, key (0,)"]
    G --> A["Element a"]
    G --> E["Element b"]
    M --> L["Elements in declaration order"]
    L -.-> A
    L -.-> E
    M --> N["Message 1"]
    N -. source .-> A
    N -. target .-> E
    M --> P["Placements, empty here"]
```

*The tree answers “what contains this box?” The flat lists answer “which
element did the author declare first?” and “which arrow comes next?” The
dotted message links represent lookups by ID.*

## What survives parsing

The [statement grammar](../spec.md#a-statements) is line-based.
Each line holds one statement, including a closing brace. Only declarations
and frames nest. Messages and placements belong at the root. A frame
defaults to `down`. Indentation helps the reader, while braces determine
the tree. There is no comment syntax.

The parser first collects line errors. Only after those clear does it check
brace balance, empty frames and statements inside the wrong block. A second
run after a syntax fix can therefore reveal a new error. See the
[malformed input tests](../../tests/test_language.py#L338-L382).

The [string reader](../../dsl_diagram/_parser.py#L151-L185) decodes
`\"` and `\\`. For the label above, `Text.raw` contains the two spaces in
`Fetch  moves`, while `Text.display` contains one. The span still refers to
the original quoted string. This lets measurement use normalised text and
a [glyph diagnostic](../../dsl_diagram/metrics.py#L255-L291) point to the
offending character in the source.

## What resolution adds

The project supplies the vocabulary. In [build.toml](../examples/build.toml)
both `job` and `artifact` select `box`. In the chess project `component`
selects it. A **kind** is the author's word, a **provider** implements it,
and a **role** determines where it can appear. An element can be a node
or a transit. A frame needs a container and a message needs a message
provider. See the [role checks](../../dsl_diagram/_resolution.py#L48-L76).

The [configuration reader](../../dsl_diagram/_project_toml.py#L85-L192)
requires the width, numbering choice, font family, regular and bold paths,
title and label sizes, wrap target, kinds and both palettes. Relative font
paths start at the TOML file. Kind aliases follow the same
[identifier rules](../../dsl_diagram/_lexical.py#L5-L23) as names in the
diagram. For example, `under` is reserved in both places.

The [registry](providers.md#how-a-name-reaches-python) checks every
configured provider before parsing. Even the small example above needs
the elbow provider because the chess vocabulary includes
`port = "elbow.transit"`. To locate a bad mapping, look up `kinds.port` in
[`ProjectConfig.value_spans`](../../dsl_diagram/_project.py#L25-L61).
The [TOML scanner](../../dsl_diagram/_project_toml.py#L47-L82) records
locations for bare keys and their values. A quoted key can lack a span.

Resolution walks the declarations first. An ID must be unique across the
whole diagram, even in separate frames. It then checks each message. The
two ends must be distinct ordinary nodes. A `via` reference must name a
transit. An omitted kind looks up `call`. In our example the result is
`Message` key 1, source `a`, target `b`, kind `call`, provider `solid`,
with both `kind_span` and `via` set to `None`.

## Which key should I use?

The [resolved records](../../dsl_diagram/_diagram.py#L43-L112) use three
different keys. Here are examples from [Opening Explorer](../examples/opening.diagram).

| Object | Example | What changes it |
| --- | --- | --- |
| Element | `results` | Renaming the declared ID and its references |
| Frame | Sessions is `(0, 1)`, the second child of the first root item | Inserting a sibling before either step in that path |
| Message | `3` for the request on line 21 | Inserting another message before it, even with numbering off |

The invisible root has key `()`. Child indices start at zero and count
both frames and leaves. Message keys start at one. A frame title is for
display. When tracing a move, follow the element ID and recalculate the
frame path. When comparing two renders after inserting a message, check
the endpoints and label before assuming e3 is still the same request.

Follow those keys from the [`ResolvedDiagram`](../../dsl_diagram/_diagram.py#L107-L140)
to the [`Scene`](../../dsl_diagram/_scene.py#L179-L196). For example,
`diagram.element("results")` gives you the declaration and
`scene.node("results")` gives you its rectangle and drawing commands.
The model records are frozen. Ordered collections use tuples and mapping
fields such as `ProjectConfig.kinds` hold [read-only copies](../../dsl_diagram/_readonly.py#L13-L22).

## Where placement becomes geometry

In [`adapter under port`](../examples/opening.diagram#L13-L17), moving
`adapter` moves the whole Data frame. [Resolution](../../dsl_diagram/_resolution.py#L191-L226)
first rules out children of a top-level `across` frame. For a root leaf
or a top-level `down` frame, the [placement rule](../../dsl_diagram/_placement.py#L18-L40)
checks three things [in order](../../tests/test_language.py#L232-L255).
The child must be the first leaf of its root item, the anchor must
belong to an earlier root item and the child's item must still be
unanchored. The resolver uses the failed rule to cite the relevant
declaration or the first placement.

For callers that construct a `ResolvedDiagram` directly,
[`plan_rows`](../../dsl_diagram/_topology.py) checks for a second anchor
before checking the first leaf and declaration order.
[Row construction](layout.md#how-opening-explorer-combines-the-rules)
also checks whether the row is still available. Even then, two placements
can ask for the same centre. Try [anchoring both frames under `explore`](output.md#read-a-diagnostic).
Both pass resolution. [Horizontal placement](../../dsl_diagram/_horizontal.py)
reports `PLACEMENT` when the frames would overlap.

At this point the model can tell you who talks to whom and what belongs
together. To find the first pixel coordinate, continue to [layout](layout.md).
For edits to the grammar or configuration, see [changes](changes.md).
