# Kind definitions (`[kinds]`)

A kind is a project-defined alias for a provider. The left side of the mapping supplies a name for diagram authors. The right side selects the implementation and therefore the permitted role.

| Starter alias | Provider | Role | Example |
| --- | --- | --- | --- |
| `component` | `box` | Node | `a = component "API"` |
| `group` | `frame` | Container | `group "App" {` |
| `call` | `solid` | Message | `a -> b "Read"` |
| `notification` | `dashed` | Message | `b -> a "Done" notification` |

## Add an alias

Add the following entry inside the existing `[kinds]` table.

```toml
service = "box"
```

`a = service "API"` now uses the same box provider as `component`. The two aliases can have different [kind styles](../styling/precedence.md). A bare message still needs an alias called `call`. Its implementation comes from this project's mapping.

An unmapped alias produces `KIND`. Using `group` where a node is expected produces `ROLE`. To add a transit, map an alias to an [enabled provider](../extensions/providers.md) such as `elbow.transit`. A TOML mapping alone cannot load Python code.
