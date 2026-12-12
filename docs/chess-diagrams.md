# What the chess diagrams need

The Opening Explorer diagram in ChessStrategyReviewTool explains a seven-step interaction.
Two steps cross the same application boundary. A request travels through the OpeningExplorer
port to a data adapter, then the reply travels back through that port. A reader should see
two directed messages, each with one number and one arrowhead. Drawing the port as another
service would change the meaning of the diagram.

## Where the work went

**Structurizr.** Authors edited the DSL, arranged boxes, saved the layout in
`workspace.json`, exported SVG and ran a script for the page. The CLI could automate export
in the version tested. The maintenance cost came from what happened afterward.

- [Opening Explorer](https://github.com/Leckatall/ChessStrategyReviewTool/blob/341964a38e4ba9b571586fa35289457bc8b9712f/docs/design/features/opening-explorer/annotate-svg.py#L56-L120)
  checked for a particular canvas size, removed scope frames, shifted selected labels and
  drew the layers and port at fixed positions. A different layout could invalidate the script.
- [Architecture](https://github.com/Leckatall/ChessStrategyReviewTool/blob/341964a38e4ba9b571586fa35289457bc8b9712f/docs/architecture/architecture-overview/prepare-svg.py)
  added concentric frames. [Chessboard](https://github.com/Leckatall/ChessStrategyReviewTool/blob/341964a38e4ba9b571586fa35289457bc8b9712f/docs/design/features/chessboard/prepare-svg.py)
  removed boundaries by matching their text. The scripts maintained separate colour maps
  for dark SVGs. In the project's export tests, dark mode changed the canvas while keeping
  element colours, and element URLs did not survive as clickable SVG links.

**Graphviz.** The experimental Sphinx extension moved diagram text into the page, asked
`dot` for geometry and drew its own SVG. That gave the author control over appearance.
The simple BoardMove chain worked. The Opening Explorer experiments with Graphviz 13.1.1
exposed three problems.

1. The nested Session group landed first in all six declaration orders. Drawing the frame
   after layout restored the desired column order, but the frame crossed labels 1, 2 and 5.
2. Opposing arrows 2 and 5 shared a path and a label position. Step 5 hid step 2.
   Ordering attachment points helped, but rewrapping a label could introduce a loop.
3. A separate left-to-right arrangement was about 1,400 px wide. Scaling it into the
   693 px documentation column reduced the labels to about 7.4 px.

### Reproducing the hidden step

This two-node example isolates the overlap from the chess extension and its renderer.
Save it as `overlap.dot` and run `dot -Tjson overlap.dot`. Compare the `lp` fields
of the two edges, which give their label centres.

```dot
digraph G {
    newrank=true
    a
    subgraph cluster_group { b }
    { rank=same; a; b }
    a -> b [label="2: request"]
    b -> a [label="5: result"]
}
```

On the Windows installation of Graphviz 13.1.1 tested here, both labels landed at
`89.5,45.25`. Replacing `subgraph cluster_group { b }` with `b` separated the centres
to `89.5,34.04` and `89.5,11.54`. The useful regression test is that the labels have
separate, readable space even with a group boundary between the endpoints.

## What the prototypes established

ELK placed the three columns in the intended order when the App container was laid out
separately. Joining the routes from separate runs introduced detours at the boundaries.

A constraint solver placed the boxes in 691 × 786 px. With labels beside the first segment
of each route and a 693 px width limit, a later run used 693 × 786 px. The SVG renderer
accepted that geometry unchanged. The script still supplied the outer rows and the order
of three routes by hand. It could draw straight lines and a turn through a port, and had
no general way to route around obstacles.

## Tests worth carrying forward

| Example | What a reader or author should be able to verify |
| --- | --- |
| Opening Explorer | All seven steps are legible at the page width. The middle group stays between the use case and port. Steps 1, 2 and 5 read top to bottom. Steps 3 and 4 travel through the same port in opposite directions. |
| BoardMove | A simple chain takes little text and needs no manual coordinates. |
| BoardSharedPosition | Several routes branch at a shared component and avoid unrelated boxes and labels. |
| Another project | A project can supply its own vocabulary and visual conventions without editing the generator or depending on chess code. |

The [chessboard workspace](https://github.com/Leckatall/ChessStrategyReviewTool/blob/341964a38e4ba9b571586fa35289457bc8b9712f/docs/design/features/chessboard/workspace.dsl#L61-L73)
defines both board examples. The 693 px width belongs to the chess documentation theme.
Other projects need to choose their own width.

## Evidence and scope

The links above point to committed files. Apart from the two-node reproduction, the
measurements come from the chess project's
local design records, reviewed on 12 December 2026. They describe individual experiments.
The experimental extension and these records were local to the chess checkout at review time.

- `.discussions/2026-12-06/structurizr-diagrams/research.md` covers the workflow and export tests.
- `.notes/explorer-diagram/README.md` records the reading order and scaled text sizes.
- `.discussions/2026-12-11/three-column-diagram/research.md` records the layout experiments,
  including the first-segment label rule and remaining hard-coded choices.
