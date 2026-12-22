(warehouse-pickup)=
# Transit routing — warehouse pickup

The [placement constraints](../../layout/under.md) align two lower frames. Steps 3 and 4 use [`via dock`](../../routing/via.md) to traverse the same passage in opposite directions.

<!-- preview -->

```{diagram}
:alt: The packer hands a parcel to the carrier through the loading dock. Confirmation returns through the dock and the office archives the order status.
:numbered:

site "Warehouse" across @floor {
    intake = desk "Order desk" "Receives and books orders" "Front office"
    zone "Packing" down @cold {
        checker = worker "Checker" type "Quality"
        packer = worker "Packer" "Seals and labels parcels" @urgent
    }
    dock = gate "Loading dock" "Carrier handover"
}
site "Office" {
    portal = screen "Order status"
    ledger = screen "Order status"
}
site "Carrier" {
    van = vehicle "Parcel carrier service"
}
portal under intake
van under dock

checker -> intake "Reports order packed" signal
intake -> packer "Books a collection"
packer -> van "Hands over parcel" via dock @urgent
van -> packer "Confirms pickup" signal via dock
packer -> intake "Collection booked" signal
intake -> portal "Publishes status" signal
portal -> ledger "Archives status"
```

<!-- /preview -->

`van under dock` places the carrier. Each `via dock` routes one message.
The loading dock is a passage, so the arrow belongs to Packer and Parcel
carrier service. The two Order status screens also have separate IDs,
`portal` and `ledger`, despite their identical titles.

## Source

```{literalinclude} pickup.diagram
:language: text
```

## Render it locally

Save {download}`pickup.diagram <pickup.diagram>` and
{download}`portable.toml <portable.toml>` beside the fonts in your
[gallery folder](../../quickstart.md#try-a-gallery-example). The settings use the bundled
`elbow` provider, so enable it even when a diagram has no gate.

```sh
uv run --locked --extra sphinx dsl-diagram gallery/pickup.diagram --config gallery/portable.toml --provider elbow --numbered --alt "The packer hands a parcel to the carrier through the loading dock. Confirmation returns through the dock and the office archives the order status." -o gallery/pickup.svg
```

<span id="try-one-change"></span>

## Change the arrowhead

Remove `@urgent` from the handover message only. Its hollow arrowhead
changes, but the route still turns through the dock and the packer
keeps its own highlight.

See [how the same project handles a return](returns.md).
