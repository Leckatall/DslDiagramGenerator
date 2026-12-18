(document-approval)=
# Placement constraints — document approval

[`editor under cms`](../../layout/under.md) centres Editor beneath Editorial system. The approval request and reply use the gap between them.

<!-- preview -->

```{diagram}
:alt: A writer submits an article to the editorial system. The editor approves it and the system notifies the writer.

group "Publishing" across {
    writer = component "Writer"
    cms = component "Editorial system" type "CMS"
}
editor = component "Editor"
editor under cms
writer -> cms "Submits article"
cms -> editor "Requests approval"
editor -> cms "Approves" notification
cms -> writer "Article scheduled" notification
```

<!-- /preview -->

`editor under cms` aligns their centres. It appears after the group
because placement statements belong at the top level. The `type` keyword
shows CMS without adding a description.

## Source

```{literalinclude} approval.diagram
:language: text
```

## Render it locally

Save {download}`approval.diagram <approval.diagram>` and
{download}`portable.toml <portable.toml>` beside the fonts in your
[gallery folder](../../quickstart.md#try-a-gallery-example).

```sh
uv run --locked --extra sphinx dsl-diagram gallery/approval.diagram --config gallery/portable.toml --alt "A writer submits an article to the editorial system. The editor approves it and the system notifies the writer." -o gallery/approval.svg
```

<span id="try-one-change"></span>

## Remove the placement constraint

Delete `editor under cms` and render again. With these labels and fonts
the renderer reports [ROUTE](../../diagnostics/index.md#route) at line 8 on the approval request. Centring the editor
under the whole row leaves too little space for the arrows. Restore
`editor under cms` to bring the two ends of the review loop back into line.

Compare [placement with a route through a gate](../warehouse/pickup.md).
