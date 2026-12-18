(customer-returns)=
# Inherited fills — customer returns

A worker outside the Packing frame receives its [kind defaults](../../styling/precedence.md). Compare the inspector's fill with that of a worker inside Packing.

<!-- preview -->

```{diagram}
:alt: A customer sends an item to the inspector, who approves a refund.

customer = desk "Customer" "Requests a return"
inspector = worker "Inspector" "Checks the returned item"
refunds = screen "Refunds"

customer -> inspector "Sends item"
inspector -> refunds "Approves refund" signal
```

<!-- /preview -->

The inspector uses the `worker` kind. In the warehouse its fill depends
on the surrounding Packing zone. Here the worker stands outside any zone,
so you see its own default fill. The dashed approval is a `signal`.

## Source

```{literalinclude} returns.diagram
:language: text
```

## Render it locally

Save {download}`returns.diagram <returns.diagram>` and
{download}`portable.toml <portable.toml>` beside the fonts in your
[gallery folder](../../quickstart.md#try-a-gallery-example). The settings use the bundled
`elbow` provider, so enable it even when a diagram has no gate.

```sh
uv run --locked --extra sphinx dsl-diagram gallery/returns.diagram --config gallery/portable.toml --provider elbow --alt "A customer sends an item to the inspector, who approves a refund." -o gallery/returns.svg
```

<span id="try-one-change"></span>

## Change the message pattern

Change `signal` to `call` on the last line. The approval now has the
same line pattern as the incoming parcel. The label and endpoints stay the same.

Compare the worker inside [the Packing zone](pickup.md).
