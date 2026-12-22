(order-confirmation)=
# Message kinds — order confirmation

Checkout receives a dashed notification while Mailer receives a solid call. The [kind after the label](../../language/messages.md) selects the pattern.

<!-- preview -->

```{diagram}
:alt: Checkout submits an order. Orders requests a receipt from Mailer and confirms the purchase to Checkout.
:numbered:

checkout = component "Checkout" "Customer's basket"
orders = component "Orders" "Stores each purchase" type "Service"
mailer = component "Mailer"
checkout -> orders "Submits order"
orders -> mailer "Requests receipt"
orders -> checkout "Order confirmed" notification
```

<!-- /preview -->

Step 2 asks Mailer to send a receipt. Step 3 starts at Orders and goes
back to Checkout. The diagram makes no claim about when the email arrives.

## Source

```{literalinclude} order.diagram
:language: text
```

## Render it locally

Save {download}`order.diagram <order.diagram>` and
{download}`portable.toml <portable.toml>` beside the fonts in your
[gallery folder](../../quickstart.md#try-a-gallery-example).

```sh
uv run --locked --extra sphinx dsl-diagram gallery/order.diagram --config gallery/portable.toml --numbered --alt "Checkout submits an order. Orders requests a receipt from Mailer and confirms the purchase to Checkout." -o gallery/order.svg
```

<span id="try-one-change"></span>

## Use the default kind

Remove `notification` from the last line. The return arrow becomes solid
because an omitted kind defaults to `call`. Its direction stays the same.

Compare [a pipeline with two return messages](import.md).
