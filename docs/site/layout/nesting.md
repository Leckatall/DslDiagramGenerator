# Nested layouts

A frame occupies one slot in its parent. Its own direction controls the arrangement inside that slot. The parent direction does not propagate to the child.

:::{container} comparison

```{literalinclude} nested.diagram
:language: text
```

```{diagram}
:alt: The App row contains Client and Service. Service stacks API above Cache.

group "App" across {
    a = component "Client"
    group "Service" {
        b = component "API"
        c = component "Cache"
    }
}
```

:::

App has two direct children. Service also has two children. Adding `down` after `"Service"` leaves the result unchanged. Using `across` there puts API and Cache beside one another while Client stays outside Service.

An arrow to API can cross the Service boundary. The heading remains clear of the route. See [messages across a frame boundary](../gallery/core/cache.md) and [routing limits](../routing/limits.md).
