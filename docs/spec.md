# DslDiagramGenerator v1 specification

## 1. Write a lookup

Session announces a change. Follow steps 1, 2 and 5 down the gap between the use
case and Sessions. At step 3 the request turns inside OpeningExplorer on the way
to Data. The reply comes back through that same port at step 4. Each trip has one
number, one label and one arrowhead. Steps 6 and 7 publish the result and update
the table.

```{diagram}
:alt: Session announces a move. ExplorePosition asks ExplorerSession for statistics. The request and reply pass through OpeningExplorer to Data and back. The result reaches the view model and table.
:numbered:
:width: 693

layer "App" across {
    explore = component "ExplorePosition"
    group "Sessions" down {
        session = component "Session"
        results = component "ExplorerSession"
    }
    port = port "OpeningExplorer"
}
layer "Presentation" {
    vm = component "ExplorerViewModel"
    table = component "ExplorerTableModel"
}
layer "Data" {
    adapter = component "LichessExplorerService"
}
vm under explore
adapter under port

session -> explore "Announces position change" notification
explore -> results "explore(position)"
results -> adapter "explore(position)" via port
adapter -> results "explored(position)" notification via port
results -> explore "resultReady(position)" notification
explore -> vm "Publishes current result" notification
vm -> table "Updates move table"
```

Save just the body, from `layer` to the last message, as
[opening.diagram](examples/opening.diagram). The [MyST page](examples/page.md)
contains the same body and a second figure. Both use [chess.toml](examples/chess.toml).
The block supplies its own alt text and overrides numbering and width.
A file gets alt text from its caller. Both inherit project settings unless
the host overrides them.
[Section 6](#6-render-the-same-input) shows all three calls.

![Layout study of the seven steps through App, Presentation and Data](examples/opening.svg)

**Status.** This specification describes the target behaviour. The SVG
above is a measured sketch. The [acceptance matrix](examples/README.md)
compares studies with generated results. See the [handbook](handbook/decisions.md)
for implementation limits and the [case study](chess-diagrams.md) for
earlier failures. Page migration, editors, imports from other DSLs,
automatic graph arrangement and alternative engines are out of scope.

## 2. Read the source

### A. Statements

Input is UTF-8 with LF or CRLF. One statement or key entry per line.
Ignore blank lines and indentation. Spaces or tabs separate words. Punctuation
outside strings delimits tokens. No comments, interpolation, includes or code.

```text
body      = ( statement | key )+
statement = element | open | "}" | message | placement | title
title     = "title" string
key       = "key" "{" newline ( ( entry | key_group ) newline )+ "}"
entry     = line [ kind ] [ style ] string | kind [ style ] string | string [ string ]
key_group = string [ "across" | "down" ] "{" newline ( entry newline )+ "}"
line      = "->" | "-->" | "-" | "--"
element   = id "=" kind string [ string [ string ] | [ string ] "type" string ] [ style ]
open      = kind string [ "across" | "down" ] [ style ] "{"
message   = id line id string [ "returns" string ] [ kind ] [ "via" id ] [ style ]
style     = "@" id
placement = id "under" id
kind      = id
id        = [A-Za-z_][A-Za-z0-9_]*
```

Braces balance and each frame contains at least one element or frame. Only
elements and frames nest. Messages and placements occur at root, even before
the declarations they reference. Identifiers are case sensitive. Reserve
`via`, `under`, `across` and `down`. Strings are double quoted and nonblank.
Only `\"` and `\\` escape a quote and backslash. Reject control characters,
invalid escapes and multiline strings. Collapse runs of ASCII spaces and trim
them for display. Preserve the decoded original and source span.

Allow one optional diagram title anywhere at root. It takes one string
and no style. A title alone is a `SYNTAX` error. A second cites the first.
`title` remains a legal ID and kind. With `{`, `title "Build" {` opens a frame.

Allow one optional key anywhere at root. Put each opener, entry and
closing brace on its own line. Require at least one entry in the key
and in each group. Groups cannot nest. Loose entries may appear before,
between or after groups. One string gives a note, two a term and meaning.
No styles on text entries or groups. A key alone is a `SYNTAX` error.
`key` remains a legal ID and kind. `key "Build" {` opens a frame.
Inside a key, `key` and `title` can name shape kinds.

### B. Meaning and order

For nodes the strings mean title, optional description and optional type.
Use `type "Job"` to skip a description or explicitly introduce the last
field. Type text is literal, including any brackets. A transit takes
title and optional subtitle only. A frame has one heading. `type` remains
a legal ID. Use at most one named style in the position shown.
See [field tests](../tests/test_content_fields.py).

Use one element namespace across the diagram. Resolve all references after
collecting declarations. Repeated titles are fine. A second declaration of an
ID fails with both locations. Frames have titles and no addressable ID. Kinds
have a separate project namespace, so `port = port "OpeningExplorer"` is legal.
The configuration maps each kind to a provider of the required role. Unknown
kinds and role mismatches fail. The default message kind is `call`.

Both endpoints must be distinct ordinary nodes. A single optional `via` names a
transit shape, which cannot be an endpoint. A transit may serve multiple messages.
A reverse message is a new edge. Relationship order alone assigns ordinals
starting at 1, including when numbers are hidden. Show the prefix `N. ` only
when numbered. Spaces around a line are optional. Read `a-b "x"` as a
message. Names cannot contain hyphens. Keep arrow tokens together.

Draw `->` and `-->` with a head, `-` and `--` without. The first ID is
always the source. Keep the same numbering, route, label position and
room for a head. Without a head, extend the shaft to the destination.
`-->` and `--` always draw dashed. See [line tests](../tests/test_headless.py).

Place `returns "text"` directly after the label. Any message may have
one result. It adds no edge and no ordinal. Without
a string after it, `returns` is an ordinary kind, and it remains a legal ID.
A result before the label, after the kind, `via` or style, or a second one
is a `SYNTAX` error. Key entries match messages with and without a result.

Start a message sample with a line and a shape sample with a kind.
Check kind (`KIND`), role (`ROLE`) and named style
(`UNKNOWN` if undefined). Allow repeated entries. Omit IDs and routes.

Copy the first item in declaration order with the same kind, named style
or absence of one, and dash as written. Pair `->` with `-` and `-->` with
`--`, regardless of the drawn pattern. An omitted message kind means
`call`. The entry decides whether to draw a head. With no match resolve
the kind and style outside all frames. Draw a shape from that style.

Placement follows **element and frame declaration order** within each parent.
In [build.diagram](examples/build.diagram), swap the declarations to put the
artifact first. The single edge now points up. For a numbered example swap the
two declarations in [flat.diagram](examples/flat.diagram) and enable numbering.
The two messages remain 1 and 2 and the first points left. No hidden links,
coordinates or persisted positions participate.

## 3. Lay out the diagram

### C. Rows and columns

1. Start with an invisible `down` root. Each frame defaults independently to
   `down`. Stack children top to bottom on a common vertical centre line.
   `across` places children left to right, initially top aligned. Keep that
   order even for disconnected children. A nested frame occupies one slot.
2. `child under anchor` centres the child on the anchor's x coordinate. In v1
   the child must be the first leaf of a later top-level item (a leaf or a
   down stack). The anchor is a leaf, including a transit, in an earlier
   top-level item. Move the child's entire top-level item with it.
3. Scan root items in order. An unanchored item starts the next row. An
   anchored item starts the row following its anchor's row or joins that row
   while it is current. Joined items share a top and must respect left-to-right
   source order. Reject a second anchor on one item, backtracking, reversed
   centres or conflicting equalities. Never silently drop an instruction.
4. In an across row, associate facing sides with the vertical intervals of
   their neighbours. Stretch a box to span the rows it serves. A single
   neighbour in a stack can align to that member, below any intervening frame
   header. Keep the earliest admissible top and extend bottoms for attachment
   clearance. Titles stay centred in boxes and at the top of frames and transits.

Thus the first root item is App. Both other items refer into App and share
row two. Presentation centres on ExplorePosition, Data on OpeningExplorer.
Within App the middle slot contains two rows. ExplorePosition serves both,
the port only the lower one. No independent alignment statement is needed.

An endpoint can widen to reach a lane through a transit. Choose the lane
inside the slot range while respecting attachment clearances. A forced
offset can still fail. See [lane reach](../tests/test_lane_reach.py),
[slot legs](../tests/test_slot_legs.py) and the [alignment rewrites](authoring.md#move-an-existing-site).

### D. Measurement

Use CSS px at 1:1. Resolve both exact font files relative to the project file,
check family, weight and glyph coverage, then measure before layout.
[metrics.json](examples/metrics.json) records the test faces and hashes.
The v1 metric profile supports horizontal left-to-right text with one glyph per
code point. Reject unsupported shaping, missing glyphs and missing faces. Never
silently substitute metrics. Disable kerning and ligatures in measurement and SVG.
Sum unhinted horizontal advances in font units, multiply by size, divide by units
per em and round the **line** up once. Reserve ink overhang if present.

Load all registered pairs. Keep node and transit titles and frame headings on one line.
Wrap descriptions, types and subtitles to `content_wrap_px` (default 150).
An unbreakable token can widen the item. Keep every measured line and
protect the entire block including its ink. See [fitting tests](../tests/test_text_fitting.py).
Greedily take the longest label prefix fitting
`wrap_px`, breaking at a space (discard it) or immediately before `(` after
a letter (preserve it). Bind the number to the first fragment. An indivisible
fragment wider than the target sets its own minimum. Line height is at least
20 and at least the size plus 2, enlarged for the face's actual ink. Once
wrapped, lines are fixed for width fitting. A changed label can change both axes.
No clipping, ellipsis, font reduction or whole-diagram scaling.

### E. Route topology before coordinates

Choose sides, lane order, label side and frame crossings from the tree and
message sequence. Reserve these spaces before finalising boxes. A lane is an
exclusive strip for a route. The following families define v1 support.

| Arrangement | Required construction |
| --- | --- |
| Adjacent across slots, including a down stack | Use the facing sides. Sweep stacked children top to bottom. Within each child's interval sort horizontal attachments by ordinal across both faces. Match the slots at the other end. Keep each label above its line in the clear gap outside frames. |
| Adjacent down slots | Use bottom and top. Sort parallel messages by ordinal left to right, independent of direction. Centre a single lane with its label on the left. For a pair put labels on the outside. Within or between aligned frames offset a lane within the shared span to clear headers and fit labels. |
| Transit to a lower row | Ask the registered provider for its ordered entry and exit slots, label pockets and internal paths. Join the two exterior runs continuously. Only the provider may open a corridor through its shape. |
| Nonadjacent nodes in one vertical stack | Reserve an exterior channel beyond the stack and its adjacent labels. Travel out, along the stack, then in. Include the source label in the horizontal lead. |

A vertical bypass joins ordinary nodes directly in the same down frame
or at the root, each alone in its endpoint row. It cannot use a transit
or join different stacks. Allow up to two free vertical lanes per adjacent
pair. See [the nested example](handbook/layout.md#when-a-bypass-fits).

For bypasses, project each pair onto its closed interval of row indices.
Link bypasses whose endpoints alternate strictly. With A, B, C, D in
order, A → C and B → D must use opposite sides. Start each connected
group's earliest message on the right and alternate sides across links.
An isolated bypass starts on the right. An odd cycle makes this impossible.
Report `ROUTE` with the [cycle's messages](examples/errors.md#interleaving-bypasses).

Assign both ends before measurement. On each side, disjoint intervals
can reuse a lane. Containing intervals go outside contained ones.
For equal spans, earlier messages take outer lanes. On the upper box
order attachments outer to inner from top to bottom. Reverse that order on the
lower box. This avoids crossing the nearer turn. Reserve extra height for a
source label above its lead. [BoardSharedPosition](examples/shared.diagram)
exercises both directions.

Try greedy bypass flips first, then enumerate remaining choices in
canonical order, including ordered transit alternatives. Allow 64 layouts,
or 16 per wrap advice trial. A proved contradiction (such as an odd cycle),
running out of alternatives for fixed breaks and stopping at the search
budget have different remedies. For the last two try regrouping or
rewrapping. Neither proves a global minimum. Horizontal skips with no
routing rule remain unsupported. See [search tests](../tests/test_search.py).

### F. Fit and failure

**Hard constraints.** Honour order, anchors, containment, title and label
bounds, legible type and distinct lanes. Keep unrelated siblings disjoint.
Orthogonal paths cannot overlap, cross, double back, enter an unrelated box
or touch text. Keep the line end and any terminal head clear of frames. Cross
a frame transversely once when leaving or entering an ancestor of the current
leg's endpoints, up to their least common ancestor. Never cross its title or
an unrelated frame. Only an assigned transit corridor can pierce a leaf.
The entire label projects onto the first straight segment before its first
turn, with clear space on the chosen side. Include stroke, heads and dividers
in collision checks. Paint cannot mask a violation. Draw each turn as a
circular arc no larger than its segments allow, shrunk until it clears
everything a path must avoid. Rounding never moves geometry.

Draw a result on its own lines below the label, in one reserved box with it.
Start it with an arrow opposite to the first straight segment: left, right,
up or down. Wrap at `wrap_px`, arrow included, and indent later lines to
the start of the text. A face without the arrow is a `GLYPH` error at the
result. Rows, gaps, pockets and channels make room for the whole box. See
[result tests](../tests/test_result.py).

For the original unstyled reference profile the following minima are part of the layout inputs.
All lengths include strokes. Use integer coordinates for box edges and lanes.

| Space | Minimum in px |
| --- | --- |
| Box | Even width at least 96 and title width + 24, height 60 or title line + 24 if larger |
| Frame | 16 each side and below, header 40 or title line + 20 if larger. Widen for title + 32. |
| Horizontal gap | 12 clear, or widest assigned label + 16 if labelled |
| Vertical gap in a stack | 32 plus tallest assigned label. Use 16 inside an across slot with no vertical routes. |
| Lane | Offset text 8 from centreline, keep 8 at ends of label pockets, 16 between horizontal lines and 24 between parallel vertical lines. Increase for labels. |
| Attachment | At least 16 from corners. Use a 2 px stroke and a terminal triangle 10 px long and 10 px wide. |

Styled built-ins increase padding and minima for heavy strokes. Count
odd widths outwards for clearance, inset paint by half the stroke and
reserve space at rounded corners. One wide shaft or large head can
increase spacing diagram-wide. Include label padding in the reservation.
See [stroke tests](../tests/test_strokes.py) and [geometry](../tests/test_style_geometry.py).

**Diagram title.** Before layout, check the bold face for missing glyphs
(`GLYPH`) and each title word against the width cap (`WIDTH` at the title).
After layout, wrap the title to the drawing's measured width using the
label break points, independent of `wrap_px`. Centre each line above the
drawing with a 16 px gap below the block. A wider word widens the page
without rewrapping other lines. Centre the drawing and translate all its
geometry together. See [title tests](../tests/test_title.py).

**Diagram key.** Draw a 1 px rule in `line` 16 px below the drawing.
Start 12 px below it. Use `default` at `label_px` in `ink`, bold for terms
and headings, regular for other text. Never number entries.

Stack blocks in source order, 16 px apart. A block is a run of loose
entries, an `across` group (the default) or a row of adjacent `down`
groups. Put the heading 8 px above the entries. Flow loose and `across`
entries left to right, starting a row when the next entry would overflow.
Leave 24 px between entries and 8 px between rows. Align a sample with
the first label line. Put a term on that baseline and keep it on one line.
Leave 8 px after a sample or term.

In a `down` group put one entry per row. Align all label and meaning
lines after the widest sample or term. Align notes at the group's left.
Allow for ink overhang. Add the next `down` group 24 px to the right if
it fits unwrapped. A group that wraps takes the whole row.

Use a 40 px shaft with the line's colour, width and dash. Add the head
if requested. For a matching shape copy the largest rectangle visible in
either mode (first on a tie), or its resolved style if none. Keep fill,
outline and dash. Use a 32 px wide sample with radius capped at 6 px.
Reserve room for outlines and any heads from all matches, even if hidden.

Wrap headings, notes, meanings and labels to the remaining drawing width,
independent of `wrap_px` and the title. Widen the page only as needed for
unbreakable text and the space before it. Centre the drawing. Routes only
translate. Before layout reject missing glyphs (`GLYPH`) and any heading
or entry whose minimum width exceeds the cap (`WIDTH`). Cite another
entry if it sets the label column. See [sample tests](../tests/test_key.py)
and [group tests](../tests/test_key_groups.py).

**Width is a cap.** If the measured arrangement exceeds it,
report the requested cap, measured width, shortfall and contributing
source locations. Claim a minimum only when proved. A `WIDTH` diagnostic
may suggest a smaller `wrap_px` for this diagram. Try at most eight
distinct changes to label breaks at the same cap, only on width failure.
For a verified fit, give the current value and its source, the local
override, resulting size and change in line count. Leave the project and
requested output untouched. If removing the cap cannot help, report
conflicting statements or an unsupported route. Do not emit partial SVG.

Use deterministic declaration and candidate order. A successful result
need not minimise bends, length or area. The [worked bound](examples/README.md#opening-explorer)
concerns a single profile.

## 4. Extend a project

### G. Configuration only

[build.toml](examples/build.toml) is a complete second project. `job` and
`artifact` are its own names for the built-in box. It uses a 360 px cap,
Consolas, amber on cream in light mode and cream on plum in dark mode.
No Python plugin is enabled. A project can add another alias with one entry
under `[kinds]`. For example, add `package = "box"` and substitute `package`
for `artifact` in the file. Geometry and paint stay the same.

```text
source = job "Compile"
output = artifact "CLI & SDK"
source -> output "emit \"a<b\""
```

The TOML schema is closed. Require the scalar keys shown in the two fixtures
except `numbered`, a nonempty `kinds` table and both palettes. Width, sizes
and wrapping target are positive integers, numbering is Boolean, font and
paths are nonblank strings. Each palette supplies exactly `paper`, `fill`, `ink`, `line` as
`#RRGGBB`. Use paper for the canvas, fill in shapes, ink for text and line
for strokes and heads. The core supplies `box` (node), `frame` (container),
`solid` and `dashed` (message). Only mapped aliases are legal in the DSL.

#### Theme settings

Required top-level fields are `width`, `font`, `regular`, `bold`,
`title_px`, `label_px` and `wrap_px`. The following additions are optional. See [schema tests](../tests/test_theme_schema.py) and
[a complete project](examples/themed/theme.toml).

* `numbered` is `false` (default) or `true`, which shows every message's
  ordinal.
* `mode` is `auto` (default), `light` or `dark`. `font_delivery` is
  `name`, `link` or `embed` (host default below). `contrast_check`
  is `warn` (default), `error` or `off`.
* `font_license` is the licence path for the `default` family.
  Register another key under `[fonts.<key>]` with `family`, `regular`,
  `bold` and optional `license`. Resolve all paths beside the TOML.
* `[canvas]` takes `background` (default `paper`) and opaque `surface`
  (defaults to the resolved background, required for transparency).
  Style colours take `#RRGGBB`, `#RRGGBBAA`, `none`, a palette token
  or `canvas` (the surface). Canvas settings themselves omit that last token.
* `[title]` sets the diagram title's `size` (integer 8–72 px, default
  `title_px` + 4 clamped to that range), `colour` (style colour, default
  `ink`) and `font` (registered key, default `default`). Only `colour` may
  vary under `[title.light]` and `[title.dark]`. Weight is always 700.
  Role, kind and named styles do not apply to the diagram title.

Resolve **each property in each mode** from low to high priority.

1. Palette, typography and provider defaults.
2. `[role_styles.<role>]` then `[kind_styles.<alias>]`.
3. Each enclosing frame from outside in. Apply
   `[kind_styles.<alias>.descendants]` before
   `[styles.<name>.descendants]`. Within each, apply general
   defaults before its `.<role>` subtable.
   Include nested containers. A message inherits only from frames
   containing source, destination and any transit together.
4. The item's `@name` selects `[styles.<name>]`.

Within a layer, `.light` and `.dark` override shared colours only.
Omissions inherit. Zero is a real setting where allowed. A mixed
named style applies its relevant properties. A frame can supply just
descendant defaults. See [resolution tests](../tests/test_style_resolution.py)
and [the Build contract](../tests/test_theming_contract.py).

| Role | Text prefixes | Other keys |
| --- | --- | --- |
| `node` | `title`, `description`, `type` | shape keys and `content_wrap_px` |
| `transit` | `title`, `subtitle` | shape keys and `content_wrap_px` |
| `container` | `heading` | shape keys |
| `message` | `label`, `result` | `head`, `head_size`, `head_style`, `label_backing`, `label_padding`, `turn_radius` |

Use integer CSS px. All roles accept `stroke` (line), `stroke_width`
(default 2, 0–8 for shapes, 1–8 for messages) and `dash` (`solid`,
`dashed` or 2–8 integers each 1–64). Frames default to [4, 4],
other shapes solid and messages to provider dashes. Shape keys are
`fill` (the canvas surface on frames, fill otherwise), `header_fill` (none),
`divider` (line) and `radius` (0–32, default 8). Header and divider
paint requires a provider drawing those parts. `content_wrap_px` is 40–1000.

Append `_colour` (ink), `_font` (registered key, default `default`),
`_size` (8–72) or `_weight` (400 or 700) to a text prefix.
Node and transit titles and frame headings default to `title_px` and 700, others to `label_px`
and 400. For instance `description_size` changes measurement. A `result`
defaults to line colour, weight 400 and the font and size of its label.

Heads default to line colour, size 10 (even 6–24, length equals width),
style `filled` or optionally `hollow`. A hollow ring needs room inside
the triangle. Try size 18 for a 4 px shaft. Label backing defaults to
none and padding to 0 (0–8). Turns default to a 6 px `turn_radius`
(0–32; 0 draws square corners). Colours, dash and head style affect paint
alone. Other style keys affect geometry and must work in both modes.

For `->` and `-`, use the style's `dash` if set, otherwise the message provider's
pattern. For `-->` and `--`, keep that pattern if nonempty. Replace a solid line,
even an explicit `dash = "solid"`, with `[7, 4]`, the pattern for `"dashed"`.

For dashed shafts without a head, including key samples, scale the SVG
pattern to start and end with its first dash. Keep the scene pattern.
Check head fit only for messages and samples with a head.

### H. Installed providers

The host explicitly allowlists installed Python entry points in group
`dsl_diagram.providers`. Resolve each by exact name. The entry point returns
a descriptor with integer `api = 1` and a map of local names to providers.
Register as `entry.local`. Reject missing or ambiguous entries, duplicate
registrations, incompatible APIs and unknown aliases before layout. No
last-writer wins. Only trusted code belongs on this list. Loading it runs
Python with host privileges. Project files only select registered names.
Neither the diagram nor TOML can supply an import path, command or expression.

A provider declares a role and implements these API 1 operations. Values are
immutable records. Distances are in local CSS px, sides are north/east/south/west.
Each operation receives the source ID and span. Results must be deterministic.

| Operation | Inputs and result |
| --- | --- |
| `measure` | Given title line bounds, minimum spacing, ordered incident IDs, their directions, opposite sides and measured label blocks, return minimum width/height, padding, protected regions and named corridors including any first-segment label pockets. |
| `slots` | Given the measurement and incident IDs, return ordered, named boundary slots per edge with side, allowed offset range from top or left, minimum separation and shared-axis equalities. Reserve one terminal slot for an endpoint or an entry/exit pair for transit. |
| `route` | Given allocated local bounds, resolved slots, label reservations and forbidden rectangles, return ordered candidate orthogonal point lists and label rectangles for the owned passage, or a conflict with edge IDs and needed space. A node can constrain its outgoing lead. The core joins exterior segments and validates the full route. |
| `paint` | Given final local geometry and palette tokens, return bounded rectangle, line, path and measured text commands. The core checks containment, transforms them, draws messages over fills and serialises safe SVG. No raw markup, new metrics, external resources or extra arrowheads. |

API 1 supports optional `content` and `styles` capabilities and declared
direction pairs in `passages`. Legacy providers retain title and token
paint. The core routes ordinary leads and reads message dashes. See
[provider migration and validation](handbook/providers.md#try-a-small-extension),
[slots](../tests/test_slots.py) and [candidate tests](../tests/test_search.py).

### I. A turning passthrough

In [chess.toml](examples/chess.toml), the author chose `port` for the
`elbow.transit` provider. Here is the API 1 recipe for a west/south elbow.
This worked calculation uses default spacing. The provider also supports
east/south and straight west/east, each in either direction. For a north
side or vertical passage [rewrite the group](authoring.md#move-an-existing-site).
See [direction tests](../tests/test_transit_directions.py).

1. **Measure.** Protect the title band and its bottom divider. Reserve at
   least the normal title width and padding. Below it request one horizontal
   track per incident. For a west entry, reserve its label height plus 8
   above the track, starting 8 inside the west wall and ending at least 8
   before the turn. For a south entry request that the core reserve its
   label to the left of its vertical approach in the external row gap.
   Reserve 16 at corners and grow both dimensions for all slots.
2. **Slots.** Pair west slots top to bottom with south slots right to left
   in ordinal order. For zero-based rank `k`, the south offset is
   `width - 16 - 24*k`. Require that each west pocket fits before this
   offset. Match west y to the adjacent attachment and south x to the
   attachment below. The upper track takes the outer turn. Reverse entry
   and exit for travel from the south.
3. **Route.** In local coordinates join `(0,y) → (x,y) → (x,height)` or
   its reverse. Return the reserved pocket for the west entry. Reject a
   divider collision or an obstructed turn. The core checks the external
   label and concatenates the legs, merging collinear points.
4. **Paint.** Draw the outline, fill, centred title and divider inside the
   allocated bounds. Leave the corridor transparent to route painting.
   The core owns the label, line and optional destination head for the entire edge.

### J. Trace one edge

**Worked study.** These coordinates belong to the independent sketch.
IDs below are model keys. Element IDs survive declaration moves. Frame keys
are tree index paths and edge keys are relationship ordinals, stable through
all phases of one render. Preserve 1-based spans of statements and tokens,
including related declarations. Keep layout coordinates separate from identity.

| Boundary | Opening request in the measured sketch | Invariant |
| --- | --- | --- |
| UTF-8 to statements | [opening.diagram](examples/opening.diagram) line 21, column 1 becomes `e3`, from `results` via `port` to `adapter` | Retain tokens and span through SVG or failure. |
| Statements + registry to model | Resolve two nodes, one transit and default `call` | One edge, ordinal 3, independent of tree traversal. |
| Model + metrics to measured requests | Label lines `3. explore` and `(position)` need 66 × 40. Transit title needs 130 before padding. | Include prefix before wrapping. All requests keyed to their owners. |
| Requests + rows + lanes to boxes | Transit occupies (496,176)–(650,408). Divider y = 216. | Reservations fit before drawing. |
| Boxes + slots to route | (468,304) → (634,304) → (634,552), label (504,256)–(570,296) | West entry (496,304), south exit (634,408), clear first turn. |
| Scene + palette + instance to SVG | One group for `e3`, two label lines and a single solid arrow ending at the adapter | Rendering never moves a box or splits a step. |

The reverse edge `e4` on line 22 begins at (610,552), enters at (610,408),
turns at (610,320), exits at (496,320) and ends at (468,320). Its label lies
at (527,456)–(602,496) before the turn. The same operations handle both
directions. Changing all aliases, element IDs and project names requires no
branch in the core.

## 5. Report problems

### K. Diagnostics

A fatal diagnostic carries a stable code, message, source name, 1-based line
and Unicode code-point column, exclusive end, related spans and a suggested
fix. Count a tab as one source character. Point at the offending token or
statement, including for delayed failures. For host-only settings name the
option. Order errors by stage, source position and code. Suppress dependent
errors after a failed stage. [Negative cases](examples/errors.md) specify
locations and remedies. A host may change the presentation of an error and
map its span, never its underlying cause.

[Diagnostic categories](../tests/test_diagnostic_categories.py) distinguish
unknown styles (`UNKNOWN`), ineffective references or missing content
capability (`KIND`), incompatible fields (`ROLE`), unsupported or
impossible style geometry (`CONFIG` at the winning TOML value) and
delivery problems (`FONT`). Contrast reports `CONFIG` with the ratio
at the setting that gave the failing mode its colour. Cite the winning
setting itself, even if it names a palette token. Without one, cite that
mode's `ink` (text) or `line` (message lines and heads). Never cite a
setting for the other mode. Check diagram titles against the canvas
surface and cite the title statement if the default colour applies. Check
key text at regular weight against the same surface. Check line samples
and any heads, including those drawn only in the key. Skip shape samples.
Check a frame heading against the fills painted behind it. Both schemes are checked. Text needs 4.5:1, or
3:1 at 24 px and above (19 px for bold integer sizes). Message lines and
heads need 3:1 against the canvas surface. Check the actual composition
visually too, especially over nested fills. Under `warn` this enters `RenderResult.diagnostics`,
CLI stderr with success and the Sphinx log (fatal under `-W`).
`error` rejects the render and `off` skips the check.

## 6. Render the same input

### L. Hosts

Install the package as in the [quick start](../README.md#render-your-first-diagram).
The package includes the elbow provider. Enable it for the chess examples.
Include the Sphinx extra for the page build. Lock dependencies and hashes
together and provision the [reference fonts](examples/metrics.json)
under the configured paths.
Commands below assume the [examples directory](examples/README.md).

```python
from pathlib import Path
from dsl_diagram import render

path = Path("opening.diagram")
result = render(path.read_text(encoding="utf-8"), source=str(path),
                config="chess.toml", providers=["elbow"], instance="lookup",
                alt="Session announces a move. ExplorePosition asks ExplorerSession for statistics. The request and reply pass through OpeningExplorer to Data and back. The result reaches the view model and table.")
Path("lookup.svg").write_text(result.svg, encoding="utf-8")
```

```sh
dsl-diagram opening.diagram --config chess.toml --provider elbow --alt "Session announces a move. ExplorePosition asks ExplorerSession for statistics. The request and reply pass through OpeningExplorer to Data and back. The result reaches the view model and table." -o lookup.svg
```

For Sphinx, put [page.md](examples/page.md) alongside the following `conf.py`.
The first fence starts on line 3. Its first body line is page line 8.

```python
project = "Lookup example"
root_doc = "page"
extensions = ["myst_parser", "dsl_diagram.sphinx"]
diagram_config = "chess.toml"
diagram_providers = ["elbow"]
```

Resolve explicit config paths from the caller's working directory or the
Sphinx configuration directory. Otherwise look for `diagram.toml` beside the
named source, or in the working directory for stdin or anonymous text.
Do not walk parents. A missing file is an error. Load exactly one project.
Apply overrides to this render only, after validating the project.

| Setting | Python | CLI | Sphinx / MyST |
| --- | --- | --- | --- |
| Scheme | `mode="dark"` | `--mode dark` | `:mode: dark` |
| Fonts | `fonts="embed"` | `--fonts embed` | `:fonts: embed` |
| Drawing cap | `width=691` | `--width 691` | `:width: 691` |
| Message label target | `wrap_px=105` | `--wrap-px 105` | `:wrap-px: 105` |
| Numbering | `numbered=True` or `False` | `--numbered` or `--unnumbered` | `:numbered:` or `:unnumbered:` |

Both pixel values must be positive integers. Reject booleans for these
values in Python. Omit an option or pass `None` in Python to inherit it.
Reject contradictory flags. Require nonblank alt text from the host.
Providers are a host setting only.

* The library returns SVG text, geometry by model key and diagnostics.
  On failure raise `DiagramError` with the diagnostics and no result.
* The CLI accepts `-` for stdin. Write UTF-8 SVG to stdout by default or
  atomically replace the requested file on success. Diagnostics go to stderr.
  Exit 0 on success, 1 on diagram or provider failure, 2 on usage, I/O or
  configuration failure. Leave existing output untouched on failure.
* MyST embeds inline HTML figures and maps diagnostics to original page
  coordinates. With `diagram_on_error = "log"` (default) a failed fence
  becomes a visible placeholder with alt text and the build continues.
  Strict `-W` fails. `"raise"` aborts. Non-HTML builders get alt text
  and one warning except for analysis builders. See [host tests](../tests/test_host_theming.py)
  and [incremental builds](handbook/output.md#what-sphinx-adds).

### M. SVG and accessibility

Keep natural size, matching viewBox, selectable text, messages in order,
`role="img"` and `aria-labelledby` referencing a unique title with the
host alt. Begin the SVG description with the diagram title if present,
then list messages in order. Join endpoints with "to" for an arrow and
"and" for a line without a head. After a message with a result, write
`Returns` and the result text without its arrow. Finish with the key in
source order, prefixed by `Key: `. Give headings and notes their own sentences.
Write `term: meaning` or `sample: label`. Draw each title and key text
line as a separate `<text>`. Key samples have no `data-edge`.
Provide keyboard scrolling and non-colour cues. Scope rules
to each instance and support forced colours. Inline style elements need
a compatible CSP. See [SVG checks](../tests/test_svg_style.py).

A render override wins over project mode. In auto, use the host attribute
(`data-dsl-color-scheme` with `light` or `dark`), then OS preference,
then light. Forced figures ignore toggles. Set `scheme_attribute` and
`scheme_values={"light": ["day"], "dark": ["night"]}` in Python,
`--scheme-attribute`, repeatable `--scheme-light` and `--scheme-dark`
on the CLI, or `diagram_scheme_attribute` and `diagram_scheme_values`
in Sphinx. See [mode tests](../tests/test_svg_modes.py).

Python without `font_base` and CLI stdout default to `name`, which
relies on installed or site faces.
Substitution can break fit. `link` (CLI file and Sphinx default) uses
relative URLs and private aliases. Supply `font_base` as the output
directory for Python links (selects link by default). Sphinx copies faces and supplied licences
under `_static/dsl-diagram/fonts/<sha12>/`. `embed` includes full
face data, increasing size but supporting isolated images. Check rights,
keep attribution and distribute required licence files. See
[delivery checks](../tests/test_font_delivery.py).

The host supplies a page-unique instance key (Sphinx uses document identity
and fence ordinal, standalone defaults to `diagram`, overridden by `instance` or `--instance`). The core encodes
it injectively into a safe prefix and allocates all IDs and references,
including clip paths and markers. Embedders must assign distinct keys even
for identical input. The core XML-escapes text, alt and attributes once,
quotes CSS strings, validates colour values and accepts no script, event
attributes or raw SVG from authors. Changing only valid instance keys, alt text or paint preserves geometry.

Use the [review matrix](examples/README.md#acceptance-matrix) for sign-off.
