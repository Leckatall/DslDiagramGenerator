# Bypass routing

A direct message can skip an intervening node in a vertical stack. A bypass runs outside the stack and turns back towards its destination. The bypassed node receives no message.

## Adjacent endpoints

:::{container} comparison

```{literalinclude} beside.diagram
:language: text
```

```{diagram}
:alt: Client sends Read directly down to API. Cache sits below API.

a = component "Client"
b = component "API"
c = component "Cache"
a -> b "Read"
```

:::

## Intervening node

:::{container} comparison

```{literalinclude} bypass.diagram
:language: text
```

```{diagram}
:alt: The Read route leaves Client, passes Cache on the outside and turns into API.

a = component "Client"
c = component "Cache"
b = component "API"
a -> b "Read"
```

:::

Only the declaration of Cache moved. The source and destination remain Client and API. The label needs space on the first horizontal segment before the turn.

## Overlapping routes

With A, B, C and D in order, A → C and B → D have alternating endpoints. They must use opposite sides. Routes with disjoint spans can reuse a lane. A containing route runs outside the route it encloses. For equal spans, the earlier message takes the outer lane.

The endpoints must be direct children of one vertical frame or root nodes each occupying a row of its own. A bypass cannot include a transit. See [routing limits](limits.md) and [two opposite bypasses](../gallery/core/job.md).
