# Providers and the bundled elbow

A provider supplies the behaviour of a kind. Built-in `box`, `frame`, `solid` and `dashed` are available without installation. The package also includes an optional entry point named `elbow`.

## Enable a transit

1. Add `gate = "elbow.transit"` inside `[kinds]`.
2. Enable `elbow` with `--provider elbow`, Python `providers=["elbow"]` or Sphinx `diagram_providers = ["elbow"]`.
3. Declare `dock = gate "Port"` and route a message through it with `via dock`. See the [complete working input](../routing/via.md).

All mapped providers must be available when the project loads, even if one diagram omits the transit. Missing registration produces `PROVIDER`.

## Supported directions

The elbow accepts west ↔ south, east ↔ south and straight west ↔ east passages. Reverse travel uses the same two sides in the opposite order. A port above a destination can turn a horizontal approach downwards. A vertical north ↔ south passage is unsupported. Move one endpoint beside the port.

A transit can take an optional subtitle, as in `dock = gate "Port" "External traffic"`. More messages require space for separate lanes below the heading.

## Registration and trust

Only the host can enable installed entry points. Loading one runs Python code with host privileges. A project file selects registered names and cannot supply a module path or executable command. Missing or ambiguous entry points, incompatible API versions and duplicate registrations fail before layout. See [custom providers](custom.md).
