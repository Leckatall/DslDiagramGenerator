# Transit routing (`via`)

`source -> destination "Label" via transit` routes a message through a named passage. The transit is an element with a title and optional subtitle. Only ordinary nodes can be endpoints.

## Project settings

Add `gate = "elbow.transit"` under `[kinds]` in the starter and enable the [elbow provider](../extensions/providers.md). Alternatively, save {download}`portable.toml <portable.toml>` and {download}`via.diagram <via.diagram>` beside the starter's `fonts/` folder and run this inside the project.

```sh
dsl-diagram via.diagram --config portable.toml --provider elbow --alt "Client reads from API through Port" -o via.svg
```

## One turn

:::{container} comparison

```{literalinclude} via.diagram
:language: text
```

```{diagram}
:alt: Read enters Port from the left, turns down and ends at API.

group "App" across {
    a = component "Client"
    dock = gate "Port"
}
b = component "API"
b under dock
a -> b "Read" via dock
```

:::

`b under dock` places API below Port. `via dock` requests the passage. A placement alone cannot open a route through another element. Compare the [direct connection](direct.md) and [placement rules](../layout/under.md).

## Reuse a transit

:::{container} comparison

```{literalinclude} ports.diagram
:language: text
```

```{diagram}
:alt: Read turns down through Port. Result travels back up and exits to the left.

group "App" across {
    a = component "Client"
    dock = gate "Port"
}
b = component "API"
b under dock
a -> b "Read" via dock
b -> a "Result" notification via dock
```

:::

A transit may serve several messages. Each message can name at most one transit. Write a kind before `via` and a style after the transit ID. See [two routes through a loading dock](../gallery/warehouse/pickup.md).
