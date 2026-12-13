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
[`parse`](../../dsl_diagram/language.py#L315-L367) can record the two
names now and leave their meaning to [`resolve`](../../dsl_diagram/language.py#L381-L526).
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
[malformed input tests](../../tests/test_language.py#L219-L264).

The [string reader](../../dsl_diagram/language.py#L178-L202) decodes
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
provider. See the [role checks](../../dsl_diagram/language.py#L387-L416).

The [configuration reader](../../dsl_diagram/language.py#L612-L714)
requires the width, numbering choice, font family, regular and bold paths,
title and label sizes, wrap target, kinds and both palettes. Relative font
paths start at the TOML file. The [registry](providers.md) checks every
configured provider before parsing. A missing elbow provider can stop
even the small example above because the chess vocabulary includes
`port = "elbow.transit"`.

Resolution walks the declarations first. An ID must be unique across the
whole diagram, even in separate frames. It then checks each message. The
two ends must be distinct ordinary nodes. A `via` reference must name a
transit. An omitted kind looks up `call`. In our example the result is
`Message` key 1, source `a`, target `b`, kind `call`, provider `solid`,
with both `kind_span` and `via` set to `None`.

## Which key should I use?

The [model records](../../dsl_diagram/model.py#L284-L362) use three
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

## Where placement becomes geometry

In `adapter under port`, the first name identifies the first leaf of the
Data frame. The whole frame will move with it. [Resolution](../../dsl_diagram/language.py#L529-L555)
accepts a root leaf or a top-level down frame, requires the first leaf,
checks that the anchor belongs to an earlier root item and allows one
anchor per item. [Row construction](../../dsl_diagram/layout.py#L186-L221)
rechecks several of these rules and decides whether the row is still
available. Two individually valid placements can still ask for overlapping
boxes. [Horizontal placement](../../dsl_diagram/layout.py#L457-L483)
rejects that combination with `PLACEMENT`.

At this point the model can tell you who talks to whom and what belongs
together. To find the first pixel coordinate, continue to [layout](layout.md).
For edits to the grammar or configuration, see [changes](changes.md).
