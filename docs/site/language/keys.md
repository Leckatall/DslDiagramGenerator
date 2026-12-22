# Diagram keys

Use a `key` block to explain the arrows and shapes in a diagram. Each entry pairs a sample with a label. Choose just the items you want to explain.

:::{container} comparison

```{literalinclude} key.diagram
:language: text
```

```{diagram}
:alt: Client sends Read to API and gets Result back. The key identifies the solid request, dashed reply, ordinary service box and highlighted partner API.

group "Lookup" across {
    app = component "Client"
    api = component "API" @highlight
}
app -> api "Read"
api --> app "Result"

key {
    -> "Request"
    --> "Reply"
    component "Our service"
    component @highlight "Partner API"
}
```

:::

The key appears below the drawing. The first row explains the request and reply. The second distinguishes the two boxes. The `Lookup` frame has no entry.

## Writing entries

A diagram can have at most one key. Put it anywhere outside all frames. Write `key {` and `}` on separate lines, with at least one entry between them. Give each entry its own line. **Put the quoted label last**, after the kind and any named style.

| Sample | Form | Example |
| --- | --- | --- |
| Message | `-> [kind] [@style] "Label"` or `--> [kind] [@style] "Label"` | `-> notification @highlight "Alert"` |
| Node, transit or frame | `kind [@style] "Label"` | `component @highlight "Partner API"` |

Leave out element IDs and routes. For example, a [message](messages.md) written as `api -> app "Result" notification @highlight` takes the entry `-> notification @highlight "Alert"`.

The word `key` is still available as an ID or kind. `key = component "K"` declares a node. `key "Build" {` opens a frame if the project maps `key` to a frame kind.

## Matching items

An entry matches every item with the same kind and the same named style. Omit the style to match items with no `@name`. For messages, copy the arrow exactly as written. Even when both lines draw dashed, `-> notification` and `--> notification` need separate entries if you want to explain both.

An arrow without a kind means `call`. Writing both `-> "Request"` and `-> call "Query"` gives [DUPLICATE](../diagnostics/index.md#duplicate) at the second entry and cites the first. Changing the label or adding a [result](messages.md#result-on-the-same-arrow) does not change the match.

### Missing style

```{literalinclude} key-unmatched.diagram
:language: text
```

```text
UNKNOWN key-unmatched.diagram:3:5: This key entry matches nothing in the diagram.
```

Change the entry to `component @highlight "Partner API"`. The diagnostic suggests a match when it finds an item of the same kind.

### Different samples

[Frame defaults](../styling/precedence.md) can give two components different outlines even if neither has an `@style`. If their samples differ in light or dark mode, [KIND](../diagnostics/index.md#kind) names the differing settings and cites two items. Give one component a named style and a separate entry, or make their samples agree.

Only differences visible in the sample count. Label size and header fill can differ. An invisible outline can have a different width or dash. Repeating patterns such as `[4, 4]` and `[4, 4, 4, 4]` count as the same pattern.

## Reading the samples

- An arrow copies the line colour, width, dash pattern and head. Its shaft is 40 px long. If the first dash is 40 px or longer, the sample looks solid.
- A shape uses a 32 px wide rectangle with the item's fill, outline and dash. Corner radii stop at 6 px. A translucent fill appears over the canvas, so it can look different inside a frame.

The key has no heading or settings of its own. A thin rule in the palette's `line` colour separates it from the drawing. Labels use the regular `default` face at `label_px` in `ink`. They are never numbered. The [SVG description](../rendering/svg.md) ends with the samples and their labels in entry order.

## Wrapping and width

Entries run left to right and continue on the next row. Long labels wrap in the space left after the sample and an 8 px gap. The key and [title](titles.md) each use the drawing's original width. Neither changes the other's wrapping or the message routes. `wrap_px` controls message labels only.

If a sample, gap and the widest word need more room, that entry gets its own row and the page widens around the centred drawing. Space is reserved for the largest matching head and outline, even when hidden. Changing colours, including to `none`, leaves the size unchanged.

If the entry exceeds the [width cap](../layout/width.md), [WIDTH](../diagnostics/index.md#width) points to it before layout. Shorten the word, reduce `label_px` or raise the cap. If the drawing itself is too wide and matching shapes also differ, the drawing's width error comes first, without a `wrap_px` suggestion.

## Other errors

| Code | What to check |
| --- | --- |
| [SYNTAX](../diagnostics/index.md#syntax) | A second key cites the first. A key inside a frame, an empty or unclosed key, a nested block or a file with only a key also fails. Check for element IDs, missing labels or tokens after the label. Put the closing brace on its own line. A stray character on either brace line is reported there. |
| [KIND](../diagnostics/index.md#kind) | Check the kind is mapped and the named style applies to its role. |
| [ROLE](../diagnostics/index.md#role) | Use an arrow for a message kind only. If you omit the kind, `call` must map to a message provider. |
| [UNKNOWN](../diagnostics/index.md#unknown) | Check the style exists and the entry matches an item. |
| [GLYPH](../diagnostics/index.md#glyph) | Check the reported character against the regular face of the default font. |
| [CONFIG](../diagnostics/index.md#config) | For a [contrast finding](../styling/contrast.md) starting with "Diagram key text", check `ink` in the indicated palette. |
