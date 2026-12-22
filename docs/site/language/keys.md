# Diagram keys

Use a `key` block to explain lines, shapes and terms in a diagram. Choose the items to show and add notes where needed.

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

A diagram can have at most one key. Put it anywhere outside all frames. Write `key {` and `}` on separate lines, with at least one entry between them. Give each entry its own line. For a sample, put the quoted label last.

| Entry | Form | Example |
| --- | --- | --- |
| Message | `line [kind] [@style] "Label"` | `-> notification @highlight "Alert"` |
| Node, transit or frame | `kind [@style] "Label"` | `component @highlight "Partner API"` |
| Term and meaning | `"Term" "Meaning"` | `"PGN" "Portable Game Notation"` |
| Note | `"Text"` | `"All calls use HTTPS"` |

For `line`, write `->`, `-->`, `-` or `--`. Leave out IDs, routes and results. For example, the [message](messages.md) `api -> app "Result" notification @highlight` takes the entry `-> notification @highlight "Alert"`.

A note stands alone. A term takes the place of a sample. Neither takes a style.

The word `key` is available as an ID or kind. `key = component "K"` declares a node. `key "Build" {` opens a frame if the project maps `key` to a frame kind.

## Grouping entries

Put a quoted heading before `{` and close the group with `}` on its own line. Give each group at least one entry. Groups cannot nest or take a style.

:::{container} comparison

```{literalinclude} key-groups.diagram
:language: text
```

```{diagram}
:alt: Board saves games to Archive and shares an index with it. The key shows both links, defines PGN and FEN and notes that the index stores positions in FEN.

group "Chess library" across {
    app = component "Board"
    store = component "Archive"
}
app -> store "Save PGN"
app -- store "Shared index"

key {
    "Links" {
        -> "Save game"
        -- "Shared data"
    }
    "File formats" down {
        "PGN" "Portable Game Notation"
        "FEN" "Forsyth-Edwards Notation"
    }
    "The index stores positions in FEN."
}
```

:::

Under **Links**, entries flow left to right and start a new row when the next one does not fit. Writing `"Links" across {` gives the same result.

Under **File formats**, `down` puts one entry on each row. Meanings and labels line up after the widest term or sample, even when they wrap. Notes start at the left of the group.

Neighbouring `down` groups sit side by side if they fit without wrapping. A group that wraps gets a row to itself. You can use just groups or put loose entries before, between or after them. The note here follows both groups.

## Matching items

Each sample copies the **first matching item in declaration order**. Match the kind and the named style. Omit the style to match items with no `@name`. For messages, an omitted kind means `call`.

Match the dash as written. `->` and `-` match each other, as do `-->` and `--`. For example, `-> notification` draws dashed in the starter project, but it matches `- notification` and misses `--> notification`. The key entry decides whether the sample has a head.

Entries can repeat. If nothing matches, the sample shows the kind and style outside all frames. No frame defaults apply. A shape then uses its style even if its provider would draw it differently.

Check the result when [frame defaults](../styling/precedence.md) give two components different outlines. Only the first appears in the key. Give one a named style and its own entry to show both. A valid style name that matches no item also draws a sample without warning.

## Reading the samples

- A line copies the colour, width and dash pattern. The shaft is 40 px long. An arrow adds the head. A line without a head fits its dashes to the shaft.
- A shape uses a 32 px wide rectangle with the item's fill, outline and dash. Corner radii stop at 6 px. A translucent fill appears over the canvas, so it can look different inside a frame.

A thin rule in the palette's `line` colour separates the key from the drawing. All text uses the `default` font at `label_px` in `ink`. Headings and terms are bold. Labels, meanings and notes use the regular face. The [SVG description](../rendering/svg.md) ends with the key in source order.

## Wrapping and width

Loose entries flow like an `across` group. Headings, notes, labels and meanings wrap. A term stays on one line. Allow 8 px between a term or sample and its label. The key and [title](titles.md) wrap independently to the drawing's original width. Neither changes the routes. `wrap_px` controls message text only.

If a word and the space before it need more room, the page widens around the centred drawing. In a `down` group, a long term can push another entry's label past the [width cap](../layout/width.md). [WIDTH](../diagnostics/index.md#width) points to the entry and cites what sets the column. Shorten the term or word, reduce `label_px` or raise the cap.

## Other errors

| Code | What to check |
| --- | --- |
| [SYNTAX](../diagnostics/index.md#syntax) | Use one key outside all frames. Include a diagram and at least one entry. Write `"Links" {` without a kind. Close the group and key on separate lines. |
| [KIND](../diagnostics/index.md#kind) | Check the kind is mapped and the named style applies to its role. |
| [ROLE](../diagnostics/index.md#role) | Start a message sample with an arrow or line. If you omit the kind, `call` must map to a message provider. |
| [UNKNOWN](../diagnostics/index.md#unknown) | Check the named style exists. |
| [GLYPH](../diagnostics/index.md#glyph) | Check the bold face for headings and terms, the regular face for other text. |
| [CONFIG](../diagnostics/index.md#config) | Check [contrast](../styling/contrast.md), line width and [head size](../styling/arrowheads.md#head-size). An arrow sample needs room for its head even if it copies a line without one. |
