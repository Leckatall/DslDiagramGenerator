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

Input is UTF-8 with LF or CRLF. One statement per line, including a closing brace.
Ignore blank lines and indentation. Spaces or tabs separate words. Punctuation
outside strings delimits tokens. No comments, interpolation, includes or code.

```text
body      = statement+
statement = element | open | "}" | message | placement
element   = id "=" kind string
open      = kind string [ "across" | "down" ] "{"
message   = id "->" id string [ kind ] [ "via" id ]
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

### B. Meaning and order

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
when numbered. Dashed and solid lines have the same layout behaviour.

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

### D. Measurement

Use CSS px at 1:1. Resolve both exact font files relative to the project file,
check family, weight and glyph coverage, then measure before layout.
[metrics.json](examples/metrics.json) records the test faces and hashes.
The v1 metric profile supports horizontal left-to-right text with one glyph per
code point. Reject unsupported shaping, missing glyphs and missing faces. Never
silently substitute metrics. Disable kerning and ligatures in measurement and SVG.
Sum unhinted horizontal advances in font units, multiply by size, divide by units
per em and round the **line** up once. Reserve ink overhang if present.

Keep titles on one line. Greedily take the longest label prefix fitting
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

If placed geometry blocks either side, retry from scratch with the first
implicated group in message order that has yet to flip. Swap the whole
group at most once per layout trial. This can miss a fit requiring
backtracking. If routing stays blocked, report the first obstruction.
Reject unsupported arrangements, including a nonadjacent horizontal skip with
no routing rule, instead of producing an obstructed picture.

### F. Fit and failure

**Hard constraints.** Honour order, anchors, containment, title and label
bounds, legible type and distinct lanes. Keep unrelated siblings disjoint.
Orthogonal paths cannot overlap, cross, double back, enter an unrelated box
or touch text. Each has a single terminal head wholly clear of frames. Cross
a frame transversely once when leaving or entering an ancestor of the current
leg's endpoints, up to their least common ancestor. Never cross its title or
an unrelated frame. Only an assigned transit corridor can pierce a leaf.
The entire label projects onto the first straight segment before its first
turn, with clear space on the chosen side. Include stroke, heads and dividers
in collision checks. Paint cannot mask a violation.

For the reference profile the following minima are part of the layout inputs.
All lengths include strokes. Use integer coordinates for box edges and lanes.

| Space | Minimum in px |
| --- | --- |
| Box | Even width at least 96 and title width + 24, height 60 or title line + 24 if larger |
| Frame | 16 each side and below, header 40 or title line + 20 if larger. Widen for title + 32. |
| Horizontal gap | 12 clear, or widest assigned label + 16 if labelled |
| Vertical gap in a stack | 32 plus tallest assigned label. Use 16 inside an across slot with no vertical routes. |
| Lane | Offset text 8 from centreline, keep 8 at ends of label pockets, 16 between horizontal lines and 24 between parallel vertical lines. Increase for labels. |
| Attachment | At least 16 from corners. Use a 2 px stroke and a terminal triangle 10 px long and 10 px wide. |

Compute the smallest integer bounding width for the supported placements,
wrapped lines, chosen lane rules and provider minima, including overhangs of
anchored rows. **Width is a cap.** If valid geometry exceeds it,
report the requested cap, measured width, shortfall and contributing
source locations. Claim a minimum only when proved. A `WIDTH` diagnostic
may suggest a smaller `wrap_px` for this diagram. Try at most eight
distinct changes to label breaks at the same cap, only on width failure.
For a verified fit, give the current value and its source, the local
override, resulting size and change in line count. Leave the project and
requested output untouched. If removing the cap cannot help, report
conflicting statements or an unsupported route. Do not emit partial SVG.

**Preferences.** Among feasible choices minimise bends, then total Manhattan
length, then excess width and height, then imbalance between equivalent gaps.
Break ties by candidate order above, then lexicographic top/left/bottom/right
in declaration order and route points in traversal order after normalising the
origin. Use no spelling, map iteration order, randomness or solver-specific
tie break. The [worked width bound](examples/README.md#opening-explorer)
is for one profile. A solver and a search strategy are implementation choices.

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

The TOML schema is closed. Require the scalar keys shown in the two fixtures,
a nonempty `kinds` table and both palettes. Width, sizes and wrapping target
are positive integers, numbering is Boolean, font and paths are nonblank
strings. Each palette supplies exactly `paper`, `fill`, `ink`, `line` as
`#RRGGBB`. Use paper behind frames, fill in shapes, ink for text and line
for strokes and heads. The core supplies `box` (node), `frame` (container),
`solid` and `dashed` (message). Only mapped aliases are legal in the DSL.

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

Ordinary boxes can use the core perimeter slots and straight leads. Frames
supply padding and protected title space. Message providers may constrain
lanes in the same measurement and route phases or inherit core routing.
Only measurement, slot and routing constraints can change geometry. Paint,
palette selection and dash patterns cannot. Reject out-of-bounds or invalid
provider results as `PLUGIN` with the provider, operation, reason and
affected span. Preserve exception causes. Check [nested values](handbook/providers.md#where-to-check-your-own-results)
before use. Require one passage per transit edge, each with at least one
candidate. A valid `RouteConflict` names affected edges through this transit
and gives a reason. Report it as `ROUTE` and cite the transit declaration.

### I. A turning passthrough

In [chess.toml](examples/chess.toml), the author chose `port` for the
`elbow.transit` provider. Here is the API 1 recipe for a west/south elbow.
It refers to the directions of travel and ordered incidents alone.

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
   The core owns the label, line and destination head for the entire edge.

### J. Trace one edge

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
* The optional MyST directive embeds the SVG in HTML, recording dependencies
  on config, fonts and provider versions. Fail the build on render errors or
  unsupported builders. Map each body line and removed indentation back to
  its original page location. Core and CLI require only Python dependencies,
  fonts and enabled providers. They never invoke Sphinx or a browser.

### M. SVG and accessibility

Emit a self-contained SVG with natural width, height, matching viewBox,
`role="img"` and `aria-labelledby` pointing to a unique `title` holding
the host alt text. Keep text selectable and message groups in ordinal DOM
order. Include the light palette and a `prefers-color-scheme: dark` override
inside the SVG. Scope every selector and local reference to its instance.
Use the configured family and weights. Viewing requires the same installed
or site-supplied faces. Standalone output includes styles, without copying
licensed font files. Hosts with narrower displays can provide horizontal
scrolling at natural size.

The host supplies a page-unique instance key (Sphinx uses document identity
and fence ordinal, standalone defaults to a single root). The core encodes
it injectively into a safe prefix and allocates all IDs and references,
including clip paths and markers. Embedders must assign distinct keys even
for identical input. The core XML-escapes text, alt and attributes once,
quotes CSS strings, validates colour values and accepts no script, event
attributes or raw SVG from authors. Geometry and diagnostic codes are
independent of instance, alt text, host and palette.

Use the [review matrix](examples/README.md#acceptance-matrix) for sign-off.
