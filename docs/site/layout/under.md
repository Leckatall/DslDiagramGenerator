# Placement constraints (`under`)

`child under anchor` centres the child horizontally beneath the anchor. The child's entire top-level item moves with it. Write the constraint outside all frames, on its own line.

| Operand | What it names |
| --- | --- |
| `child` | A top-level element or the first leaf of a top-level `down` frame. Follow the first child through any nested frames to find that leaf. |
| `anchor` | An element in an earlier top-level item. This can be a node or a transit. |

## Default position

With no constraint, the root centres Data beneath App. Cache sits halfway between UI and API.

:::{container} comparison

```{literalinclude} under-default.diagram
:language: text
```

```{diagram}
:alt: Cache and Database form a column centred between UI and API.

group "App" across {
    ui = component "UI"
    api = component "API"
}
group "Data" {
    cache = component "Cache"
    db = component "Database"
}
```

:::

## Align the stack with API

Add `cache under api`. Cache and Database now share the horizontal centre of API. The Data frame encloses both at the new position.

:::{container} comparison

```{literalinclude} under-api.diagram
:language: text
```

```{diagram}
:alt: Cache and Database both line up below API on the right.

group "App" across {
    ui = component "UI"
    api = component "API"
}
group "Data" {
    cache = component "Cache"
    db = component "Database"
}
cache under api
```

:::

## Change the anchor to UI

Change only the final identifier to `ui`. Both elements move left. Their order and their distance from one another stay the same.

:::{container} comparison

```{literalinclude} under-ui.diagram
:language: text
```

```{diagram}
:alt: The Data frame has moved left so Cache and Database line up below UI.

group "App" across {
    ui = component "UI"
    api = component "API"
}
group "Data" {
    cache = component "Cache"
    db = component "Database"
}
cache under ui
```

:::

## Row order and competing anchors

An unanchored top-level item starts a new row. An anchored item starts or joins the row immediately following its anchor while that row is current. Declare items that share a row from left to right. A constraint cannot move back to a completed row, reverse that order or assign a second anchor to the same item.

An `across` frame can contain the anchor. If the item being moved is itself an `across` frame, wrap it in a `down` frame first and name the first leaf in that wrapper.

## Invalid child

```{literalinclude} under-invalid.diagram
:language: text
```

```text
PLACEMENT under-invalid.diagram:9:1: 'db' is not the first leaf of its root item.
```

Replace the last line with `cache under api`. Naming Cache moves Database too. In the [warehouse example](../gallery/warehouse/pickup.md), two separate constraints place Office and Carrier in one row. The [`via` clauses](../routing/via.md) determine which messages pass through the dock.

See [PLACEMENT](../diagnostics/index.md#placement) for the diagnostic and [vertical layout](down.md) for the default stack direction.
