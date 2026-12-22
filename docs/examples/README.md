# Layout studies and acceptance checks

Start with the [v1 contract](../spec.md) and [failure cases](errors.md).
The linked SVGs are independent layout studies. The render column records
the renderer at `d341c85` with the [reference fonts](metrics.json). The studies
remain useful for checking how much space a route needs.

## Portable renders

Follow [the guide](../authoring.md) with [theme.toml](themed/theme.toml)
and the starter fonts. The [snippet checker](check_snippets.py) exercises
these renders with strict contrast checks. At `739c884`, in CSS px,
using the documented options, the results were

| Input | Size | Check |
| --- | --- | --- |
| [Starter](../../dsl_diagram/starter_data/starter.diagram) | 382 × 216 | Two messages, highlighted Server. 366 × 216 from 1.4.0, which hides numbers by default |
| [Build](themed/styled.diagram) | 362 × 148 | Highlighted edge and square Release |
| [Package](themed/plain.diagram) | 158 × 228 | Kind defaults without annotations |
| [Lab](themed/lab.diagram) | 108 × 172 | Same theme in a second domain |

SHA-256 for Lato Regular is `d636e4683231f931eda222d588e944d082bfd3bdba02f928bee461c0f185b251`
and Bold is `8a0aace75d33794eece4b28187bfc1df0bbd2888b5d8a56e01788c8d65d16be1`.
Check geometry and accessible names in [the page](themed/page.md).
These structural checks leave actual font loading, zoom, toggling and
assistive technology to [visual review](#visual-review-and-remaining-tests).

## Inputs and observed results

Use [chess.toml](chess.toml) and the elbow provider for the first six rows.
Use [build.toml](build.toml) with no providers for the last. The host supplies
alt text describing the flow. The first and fourth examples use the alt text
in [page.md](page.md). Width is a maximum in CSS px.

| Body | Numbering | Measured sketch | Render | What to follow |
| --- | --- | --- | --- | --- |
| [Opening Explorer](opening.diagram) | On | [692 × 760](opening.svg) | 692 × 755 | Three columns, two lower frames, seven heads |
| [Opening with longer message](#changed-inputs) | On | [691 × 780](long.svg) | 691 × 775 | A third line in the first label |
| [BoardSharedPosition](shared.diagram) | Off | [366 × 544](shared.svg) | 319 × 544 | Both bypasses clear two unrelated boxes |
| [Opposing arrows, nested](pair.diagram) | Off | [339 × 216](pair.svg) | 339 × 218 | Two separate paths and labels across a frame |
| [Opposing arrows, flat](flat.diagram) | Off | [307 × 160](flat.svg) | 307 × 161 | Same order without the inner frame |
| [BoardMove](board-move.diagram) | On | [316 × 456](board-move.svg) | 282 × 456 | Three downward messages and three upward notifications |
| [Build pipeline](build.diagram) | Off | [208 × 172](build.svg) | 153 × 172 | A job produces an artifact, with a distinct typeface and palette |

The messages come from the chess project's committed
[lookup](https://github.com/Leckatall/ChessStrategyReviewTool/blob/341964a38e4ba9b571586fa35289457bc8b9712f/docs/design/features/opening-explorer/workspace.dsl)
and [board views](https://github.com/Leckatall/ChessStrategyReviewTool/blob/341964a38e4ba9b571586fa35289457bc8b9712f/docs/design/features/chessboard/workspace.dsl).
The examples keep titles and messages, omitting component descriptions.
The shared-position view is static. Its statement order here groups the two
features' commands before notifications. The numbers in the two opposing
labels are literal text from the [regression case](../chess-diagrams.md).
No chess checkout is needed.

The [renderer tests](../../tests/test_examples.py) use the original inputs.
After [setting up the fonts](../handbook/changes.md#establish-a-baseline),
run this from the repository root.

```sh
uv run --locked --extra sphinx python -m unittest discover -s tests -p test_examples.py -v
```

The stack widths reflect [independent left and right bounds](../handbook/layout.md#make-room-between-neighbours)
and the stroke at the outermost bypass. The sketches use symmetric bands.
For the frame examples, compare the [vertical metrics](../handbook/decisions.md#which-measurements-should-a-test-trust).

## How to check the evidence

Use the [development commands](../../README.md#development).
[The checker](check.py) uses only the Python 3.11+ standard library.
It checks the two fenced bodies, sizes, IDs across sketches, message text,
dashes, endpoints, port turns, head counts, title and label rectangles, first-segment projection,
orthogonality, path separation and avoidance of ordinary box interiors.
It uses bounding rectangles, including the heads for path separation.
It does not implement the grammar, resolve providers or prove a global optimum.

[metrics.json](metrics.json) stores SHA-256, units per em and horizontal
advances for U+0020 through U+007E followed by U+2192, in that order. Keys
are font filenames without extensions. A disposable Python sketch read the
TrueType character map and horizontal metrics from the four named faces,
wrapped labels and sized the bands with integer arithmetic. It used separate
constructions for an anchored row, an exchange and a stack. It derived slots
from the incident edges, with no per-element coordinate inputs. For label
checks the first baseline is 15 px below the top of a 20 px line. Title
baselines are 16 px below the line top. The metric slice is sufficient for
these fixtures. It cannot draw glyphs or cover arbitrary inputs.

The earlier solver trial described in the case study supplied outer rows
and three routes' order by hand. Its 693 × 786 result is independent of
these measurements. Neither experiment establishes general solver coverage.

## How the sketches fit

### Opening Explorer

The two `under` references point into the first root item. They put both
lower frames on the next row. In the middle stack, the upper node has one
incident edge. The lower node has four. Sorting each set by message ordinal
gives **1 | 2, 3, 4, 5**. Projecting the events onto the left gap gives
1, 2, 5. Projecting onto the right gives 3, 4. Continuing through the
elbow maps the upper line to the rightmost exit. The remaining two edges
join aligned items vertically.

| Step | Source → destination | First segment | Label rectangle (left, top) to (right, bottom) |
| --- | --- | --- | --- |
| 1 | Session → ExplorePosition | left at y 144 | (186,96) to (292,136) |
| 2 | ExplorePosition → ExplorerSession | right at y 240 | (186,192) to (252,232) |
| 3 | ExplorerSession → adapter via port | right at y 304 | (504,256) to (570,296) |
| 4 | adapter → ExplorerSession via port | up at x 610 | (527,456) to (602,496) |
| 5 | ExplorerSession → ExplorePosition | left at y 392 | (186,344) to (283,384) |
| 6 | ExplorePosition → view model | down at x 162 | (66,456) to (154,496) |
| 7 | view model → table | down at x 175 | (93,628) to (167,668) |

The first bend of step 3 is 64 px beyond its label's right edge. The
reply turns at y 320 after passing its label's top at y 456. The 16 px
inset inside Sessions accommodates the 10 px heads. The routes into the
lower row clear the frame titles. Labels are 15 px regular and titles
16 px bold, with no rescaling at the 693 px cap.

**Width proof for this profile.** The widest Presentation and Data nodes
measure 178 and 206 including padding. Their frame widths are 210 and 238.
The upper outer boxes measure 146 and 154. The middle needs 152 + 32.
The widest left-gap line is `position change`, 106 px. The port holds the
outbound label, leaving an unlabelled 12 px gap on the right.

| From left to right | Required extent |
| --- | ---: |
| Presentation left edge to its centre | 105 |
| ExplorePosition centre to its right edge | 73 |
| Label plus two clearances | 122 |
| Sessions including frame padding | 184 |
| Gap to transit | 12 |
| Transit left edge to its centre | 77 |
| Data centre to its right edge | 119 |
| **Sum** | **692** |

All terms are simultaneous lower bounds because the centres are tied.
Both outer frames extend beyond the 16 px App padding. The sketch attains
the sum, so it is also an upper bound on the minimum. The calculation
depends on fixed wrapping, one-line titles, centred stacks and this font
profile. It makes no claim for different metrics or different placement rules.

### BoardSharedPosition

![Two nested bypass routes between ExplorePosition and Session](shared.svg)

Stack the five nodes in file order. The adjacent pairs receive edges
1, (3, 6) and (4, 5). The unused gap separates the two feature stacks.
Edges 2 and 7 have equal spans from row 2 to row 5. The earlier edge takes
the outer lane, so the upper attachment order is 2, 7 and the lower order
is 7, 2. This reversal is essential. Preserving the same order at both
ends would cross the return path.

The adjacent routes and labels fit in a symmetric band of radius
12 + 8 + 113 + 8 = 141. The inner lane must clear that band by 16 and
allow both labels plus end clearances. Its x is the maximum of 282 + 16,
214 + 96 + 16 and 189 + 113 + 16, which is 326. The outer lane is 24
further right. Thus the request follows (214,160) → (350,160) → (350,528)
→ (189,528). The reply follows (189,504) → (326,504) → (326,184) → (214,184).
Both vertical runs clear BoardViewModel and PlayOnBoard, whose right edges
are 218 and 204. Both labels finish before the first bend. See the
[interleaving examples](errors.md#interleaving-bypasses) for spans that
need opposite sides.

### Other geometries

* In the nested exchange the two tracks are at y 124 and 168. Their
  20 px labels occupy y 96–116 and 140–160. Removing the nested frame
  translates both tracks up 40 px. Both centres stay distinct.
* BoardMove pairs incident ordinals (1, 6), (2, 5), (3, 4) in declaration
  order. The two lanes are x 146 and 170. The indivisible numbered
  `positionChanged` labels require 130 px despite the 112 px wrap target.
* The pipeline needs a single vertical lane. Both project kinds use
  the built-in box. The 88 px message prints `emit "a<b"`
  literally and the artifact title displays an ampersand.

### Changed inputs

| Independent edit to [opening.diagram](opening.diagram) | Evidence and expected behaviour |
| --- | --- |
| Prefix all seven element IDs and references with `x_`, preserving kinds and strings | The sketch rerun produced identical SVG geometry. Model IDs and token spans change. |
| On line 19 replace `Announces position change` with `Announces a new position change` | Measured lines are `1. Announces a`, `new position`, `change`. Maximum width drops to 105. The label corridor shrinks by 1 and height grows by 20. See [long.svg](long.svg). |
| Set the cap to 692, then 691 on the original | The first fits exactly. The second is below the minimum for those line breaks. Expect [WIDTH](errors.md#layout-and-source-maps) with no SVG. The [renderer test](../../tests/test_examples.py) checks both caps. |

## Acceptance matrix

Each letter refers to the corresponding requirement in the [specification](../spec.md).
These are acceptance criteria. For current limits, see the [handbook](../handbook/decisions.md#where-the-specification-goes-further).

| Requirement | Example and observable pass condition |
| --- | --- |
| A · Grammar | Run [source cases](errors.md#source-and-resolution) and build. LF, CRLF, indentation and valid escapes preserve the model. Reject malformed lines and unbalanced braces at the offending token or unmatched opener. |
| B · Resolution and order | Run the forward-reference control, ID rename and declaration swap in §2. Titles may repeat. Wrong roles, duplicates and invalid endpoints report the indicated spans. Only exchanging message statements exchanges ordinals. |
| C · Rows | Check the three App slots, two centres and shared lower top. Remove both placements and get three successive root rows. Reject conflicting anchors. |
| D · Type | Recompute advances with the recorded hashes. Check all seven wraps, BoardMove's long fragment and the changed input. Missing fonts or glyphs fail explicitly at render time. Run [portable checks](../handbook/changes.md#establish-a-baseline) with Lato alone. |
| E · Routes | Check both exchanges, BoardMove and the shared bypasses. Repeat the [nested bypass](../handbook/layout.md#when-a-bypass-fits) with one and both sides blocked. Route [A → C and B → D](errors.md#interleaving-bypasses) on opposite sides. Reject the six-node odd cycle, cross-stack jumps, horizontal skips and a third free vertical lane. No shared segments, extra heads or crossings. |
| F · Constraints | Check [legal and unrelated crossings](../../tests/test_frame_safety.py), text and head clearance. Build fits at 180 and 153 px and fails at 152. Check the Opening caps above. Repeated renders and an ID rename preserve points including when candidate lengths tie. |
| G · Configuration | Render build with only its TOML. Try the [package alias](../spec.md#4-extend-a-project). Compare bounds and both palettes. Reject invalid keys and colours. |
| H · Providers | Distinguish malformed results (`PLUGIN`) from blocked passages (`ROUTE`) in [provider failures](errors.md#project-and-host), then register a second name for the same provider. A configuration alias change alone preserves geometry. No text-triggered import. |
| I · Transit | Check the request's west/south slots and the reverse pair. A longer outbound label must increase its pocket or fail with the required width. One head at each final destination. |
| J · Pipeline | Inspect the [e3 trace](../spec.md#j-trace-one-edge) at every boundary. The same e3 span survives a forced route failure. Painting dark mode leaves all points unchanged. |
| K · Diagnostics | Compare [errors](errors.md) by code and spans. At 691 px verify that the [suggested wrap](../handbook/walkthrough.md#keep-the-original-words) of 105 px gives 683 × 775. Check that a sibling fence still inherits 112 px. Keep the original output intact on failure. |
| L · Delivery | Copy and render the [starter](../../README.md#render-your-first-diagram) offline after installation. Verify both faces and refusal to overwrite. Run [the host checks](../spec.md#l-hosts). Compare geometry and mapped diagnostics. Exercise stdin/stdout and file replacement. Remove Sphinx for CLI and library. Override a 691 project cap to 693 in each host. |
| M · SVG | Embed [both fences](page.md), then duplicate the first. Check distinct IDs, local references, accessible names, literal XML text, selector isolation, selectable text and DOM message order. Open standalone with site CSS removed. |

### Visual review and remaining tests

Inspect the sketches at native size with the test faces available. In a
local headless Chrome review the three columns, opposing heads and bypasses
were distinguishable in both palettes. The dark rules were selected explicitly.
The lowest calculated ink/background and line/background contrast ratios
across the four palettes are 10.49 and 6.63 respectively, using relative
luminance against both fill and paper. These checks do not establish how
assistive technology or a documentation theme will present the result.

* **Author walkthrough.** Copy the first fence, trace 1–7 without reading
  the code, then move the lower frames by editing the placements. Verify a
  failed edit points into the page. Restore the original and rebuild.
* **Provider walkthrough.** Bind a new box alias first. Then trace the elbow
  using only title bounds, incident directions, IDs, measured labels and the
  allocated box. Reversing a journey swaps entry and exit. Check that no
  provider needs a project class or message number.
* **Open verification.** Exercise one installed test provider returning a
  blocked corridor and another returning an out-of-bounds path. Render one
  page with duplicate blocks under an actual Sphinx theme, toggle the OS
  palette and inspect the accessibility tree. Compare the same font hashes
  in two SVG viewers for glyph overhang and baseline drift. For unequal spans, check
  [the nested bypass test](../../tests/test_stack.py) for
  attachment order and clearance.
