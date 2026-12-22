# Custom providers (API 1)

An installed entry point in `dsl_diagram.providers` returns a `ProviderDescriptor`. Each local provider becomes available as `entry.local`. This example registers a message kind that alternates 2 px of stroke with a 6 px gap.

## Package files

Save {download}`pulse.py <pulse/pulse.py>` and {download}`pyproject.toml <pulse/pyproject.toml>` together in a directory named `pulse/`.

```{literalinclude} pulse/pulse.py
:language: python
```

```{literalinclude} pulse/pyproject.toml
:language: toml
```

The factory supplies integer API version 1 and a nonempty mapping. `MessageProvider` supplies the message role and the standard layout operations. Its dash tuple gives the default pattern. A [message style](../styling/messages.md#dash-patterns) can override it.

## Install and render

Use an activated environment containing the [installed tool](../quickstart.md). Install this local package into that environment. Run the installed executable directly so a project sync cannot remove the extra distribution.

```sh
uv pip install --no-deps ./pulse
```

Add `signal = "pulse.signal"` to the starter's `[kinds]` table. In `demo/starter.diagram` replace the last word `notification` with `signal`.

```sh
dsl-diagram demo/starter.diagram --provider pulse --alt "Client sends a request and Server replies" -o demo/pulse.svg
```

The reply now has `stroke-dasharray="2 6"`. The request remains solid. Omitting `--provider pulse` produces [PROVIDER](../diagnostics/index.md#provider).

## Implementing a role

Each provider declares a `Role` and implements four operations. Use immutable request and result records from `dsl_diagram.providers`. Coordinates are local CSS pixels. A message provider must also supply a dash tuple.

| Operation | Responsibility |
| --- | --- |
| `measure` | Use text bounds and incident messages to return minimum dimensions, padding and protected regions. |
| `slots` | Allocate attachment sides and offset ranges. A transit needs paired entry and exit slots. |
| `route` | Return ordered passage candidates with reserved label space, or identify the affected messages in a route conflict. |
| `paint` | Return bounded drawing commands for lines, rectangles, polygons and measured text. The renderer owns SVG serialisation and message heads. |

Use the `content` capability for additional text fields and `styles` for resolved styling. A transit can declare `passages` as ordered pairs of distinct `Side` values. Include each permitted reverse direction. Providers must produce deterministic results. A malformed result or a raised exception during execution produces [PLUGIN](../diagnostics/index.md#plugin).
