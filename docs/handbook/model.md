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
[`parse`](../../dsl_diagram/_parser.py#L805) can record the two
names now and leave their meaning to [`resolve`](../../dsl_diagram/_resolution.py#L54).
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
Messages, placements, the diagram title and the key belong at the root.
`Document.title` holds the title statement and `ResolvedDiagram.title`
keeps its text. A frame defaults to `down`. Braces determine the tree.
There is no comment syntax.

The parser collects a whole `key {` block in `Document.key`, one entry per
line. Resolution checks kinds, roles and named styles.
[`matches`](../../dsl_diagram/_key.py) compares kind, style name and,
for messages, `Message.dashed`. The first match supplies the look.
Without a match, resolve the style outside all frames. The entry's
own `KeyEntry.headless` flag controls the sample.

In [`dsl_diagram.model`](../../dsl_diagram/model.py), `DiagramKey.entries`
and `SceneKey.entries` are flat tuples in source order. For each
`KeyGroup` or `SceneKeyGroup` in `groups`, slice `entries[group.start:group.stop]`.
A note or term has `KeyEntry.role` set to `None`, an empty `kind` and
no `SceneKeyEntry.sample`. Read `term` for the bold text and `label` for
its meaning or for a standalone note.

The parser first collects line errors. Only after those clear does it check
brace balance, empty frames and statements inside the wrong block. A second
run after a syntax fix can therefore reveal a new error. See the
[malformed input tests](../../tests/test_language.py).

The [string reader](../../dsl_diagram/_parser.py) decodes
`\"` and `\\`. For the label above, `Text.raw` contains the two spaces in
`Fetch  moves`, while `Text.display` contains one. The span still refers to
the original quoted string. This lets measurement use normalised text and
a [glyph diagnostic](../../dsl_diagram/metrics.py) point to the
offending character in the source.

## What resolution adds

The project supplies the vocabulary. In [build.toml](../examples/build.toml)
both `job` and `artifact` select `box`. In the chess project `component`
selects it. A **kind** is the author's word, a **provider** implements it,
and a **role** determines where it can appear. An element can be a node
or a transit. A frame needs a container and a message needs a message
provider. See the [role checks](../../dsl_diagram/_resolution.py).

The [configuration reader](../../dsl_diagram/_project_toml.py)
requires the width, font family, regular and bold paths, title and label
sizes, wrap target, kinds and both palettes. Numbering is optional and off
by default. Relative font paths start at the TOML file. Kind aliases follow the same
[identifier rules](../../dsl_diagram/_lexical.py) as names in the
diagram. For example, `under` is reserved in both places.

The [registry](providers.md#how-a-name-reaches-python) checks every
configured provider before parsing. Even the small example above needs
the elbow provider because the chess vocabulary includes
`port = "elbow.transit"`. To locate a bad mapping, look up `kinds.port` in
[`ProjectConfig.value_spans`](../../dsl_diagram/_project.py).
The [TOML scanner](../../dsl_diagram/_project_toml.py) records
locations for bare keys and their values. A quoted key can lack a span.

Resolution walks the declarations first. An ID must be unique across the
whole diagram, even in separate frames. It then checks each message. The
two ends must be distinct ordinary nodes. A `via` reference must name a
transit. An omitted kind looks up `call`. In our example the result is
`Message` key 1, source `a`, target `b`, kind `call`, provider `solid`,
with both `kind_span` and `via` set to `None`.

Changing `->` to `-->` sets `Message.dashed` and leaves the provider
as `solid`. Changing either arrow to `-` or `--` sets `Message.headless`.
Both flags record the spelling. Read `SceneEdge.dash` for the resolved
pattern. A style or provider can give a `->` message a dashed line.

`returns "Rows"` fills `Message.result`. It stays part of the same
message, so it adds no key. The resolved edge style then has a `result`
text style. It is `None` for every other message.

A declaration also keeps the alias, style reference and individual
content spans. [Style resolution](../../dsl_diagram/_style_resolution.py)
computes immutable shape and edge looks before layout. Follow the
[precedence rules](../spec.md#theme-settings) separately for light and
dark. Inspect `sources` for the winning TOML spans. A colour set for one
mode only is under `light.<key>` or `dark.<key>`. Fallback values
have no author span. Equal looks can share an entry in `Scene.looks`
even when they came from different lines. Use the scene item's `look`
index and `Scene.canvas` for painting. Compare `geometry_key()` when
testing a paint change, since markup includes instance IDs and colours.

## Which key should I use?

The [resolved records](../../dsl_diagram/_diagram.py) use three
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

Follow those keys from the [`ResolvedDiagram`](../../dsl_diagram/_diagram.py)
to the [`Scene`](../../dsl_diagram/_scene.py). For example,
`diagram.element("results")` gives you the declaration and
`scene.node("results")` gives you its rectangle and drawing commands.
The model records are frozen. Ordered collections use tuples and mapping
fields such as `ProjectConfig.kinds` hold [read-only copies](../../dsl_diagram/_readonly.py).

## Where placement becomes geometry

In [`adapter under port`](../examples/opening.diagram#L13-L17), moving
`adapter` moves the whole Data frame. [Resolution](../../dsl_diagram/_resolution.py)
first rules out children of a top-level `across` frame. For a root leaf
or a top-level `down` frame, the [placement rule](../../dsl_diagram/_placement.py)
checks three things [in order](../../tests/test_language.py).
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
