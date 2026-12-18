(request-and-reply)=
# Width and wrapping — request and reply

The [width cap](../../layout/width.md) applies to the complete figure. Compare two wrap targets for the same pair of messages.

<!-- preview -->

```{diagram}
:alt: Client sends a request to Server, which returns the result.

group "Starter" across {
    client = component "Client"
    group "Service" {
        server = component "Server" @highlight
    }
}
client -> server "Sends request"
server -> client "Returns result" notification
```

<!-- /preview -->

The solid arrow crosses into Service. Read the dashed one from right to
left. Both labels have room because the renderer assigns the messages
separate paths.

## Source

```{literalinclude} starter.diagram
:language: text
```

## Fit the same words into 360 pixels

<!-- compact -->

```{diagram}
:alt: The same request and reply wrap onto shorter lines to fit a narrow column.
:width: 360
:wrap-px: 108

group "Starter" across {
    client = component "Client"
    group "Service" {
        server = component "Server" @highlight
    }
}
client -> server "Sends request"
server -> client "Returns result" notification
```

<!-- /compact -->

The original measures **382 × 216**. Add `--width 360` to the command
below and the renderer reports `WIDTH`. Its suggested `--wrap-px 108`
lets each message use another line. With both options the result is
**340 × 256**. The letters stay the same size.

For a MyST fence, add `:width: 360` and `:wrap-px: 108` on separate
lines above the blank line. Neither change edits the project defaults.

## Render it locally

Save {download}`starter.diagram <starter.diagram>` and
{download}`portable.toml <portable.toml>` beside the fonts in your
[gallery folder](../../quickstart.md#try-a-gallery-example).

```sh
uv run --locked --extra sphinx dsl-diagram gallery/starter.diagram --config gallery/portable.toml --alt "Client sends a request to Server, which returns the result." -o gallery/starter.svg
```

<span id="try-one-change"></span>

## Hide the step numbers

Add `--unnumbered` to the original command. The prefixes disappear.
The solid request and dashed reply still run in opposite directions.

Next, [move the service boundary](cache.md) around an existing participant.
