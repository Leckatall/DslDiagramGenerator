# SVG output and colour modes

The SVG keeps its measured width, height and viewBox. Text stays selectable. The root has `role="img"` and an accessible name supplied by the host's alternative text. Describe what changes hands and in which direction. Use labels and line styles when readers need to distinguish steps without colour.

With a [diagram title](../language/titles.md), the SVG draws each line as selectable text. The `<desc>` starts with the full title, then lists the messages. The SVG `<title>` still contains the required alt text.

A [line without a head](../language/messages.md#lines-without-a-head) joins the titles with "and" in `<desc>`, for example `1. API and Worker: Shared cache.` Its `<g data-edge="1">` contains the shaft without a head polygon or hollow head path.

A [diagram key](../language/keys.md) comes last in the drawing and in `<desc>`. For example, the description of a key with two arrows can end with `Key: solid arrow: Request. Dashed arrow: Reply.` Samples have no message numbers or `data-edge` attributes.

In a [grouped key](../language/keys.md#grouping-entries), each heading and note gets its own sentence. A term precedes its meaning, as in `PGN: Portable Game Notation.` The SVG uses `<text>` with class `diagram-key` for each line of key text. Terms and headings have `font-weight="700"`. Notes and terms have no sample.

A [result](../language/messages.md#result-on-the-same-arrow) follows its message in `<desc>` without the arrow, for example `1. Client to API: Place order. Returns Order ID.`

## Inline instances

Each inline figure needs its own instance key so its IDs and style rules remain distinct. For example, render the same input twice with `instance="before"` and `instance="after"` or with the corresponding `--instance` values. The default key is `diagram`. Sphinx assigns keys automatically.

Preserve the inline style elements when embedding SVG. The host's content security policy must permit them. For wide figures, provide a focusable scroll region. In the Sphinx HTML output, press Tab to focus it and use the arrow keys to scroll.

## Mode selection

A render override takes precedence over project `mode`. Forced `light` and `dark` modes ignore page toggles. In `auto`, inline SVG uses a matching ancestor attribute, then the operating system scheme, then light. An external image cannot inspect attributes on its surrounding page.

## Host attributes

The default attribute is `data-dsl-color-scheme` with values `light` and `dark`. For a site that sets `data-theme="night"` on its root element, generate an inline figure with these options.

```sh
dsl-diagram demo/starter.diagram --alt "Client requests a result from Server" --mode auto --scheme-attribute data-theme --scheme-light day --scheme-dark night --scheme-dark dim --instance request -o demo/request.svg
```

With the SVG inserted inline, `day` forces light, while `night` and `dim` force dark. The attribute must match `[a-z][a-z0-9-]*`. Use one or more values per scheme matching `[A-Za-z0-9_-]+`. Values match exactly and cannot belong to both sets. See [equivalent interface options](../reference.md#cli-python-and-myst).
