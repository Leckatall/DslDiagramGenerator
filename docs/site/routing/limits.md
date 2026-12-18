# Routing limits and conflicts

The renderer reserves space for each arrow, its head and its label. A line can cross an enclosing frame boundary, but must clear its heading. Lines cannot cross other routes, pass through unrelated boxes or cover text.

| Arrangement | Supported route | If it fails |
| --- | --- | --- |
| Horizontal neighbours | Facing sides, including a neighbouring stack | Reorder the nodes to make the endpoints adjacent |
| Vertical neighbours | Up to two free vertical lanes between a pair | Reduce parallel messages or regroup |
| Nonadjacent vertical siblings | [Bypass](bypass.md) on a clear side | Place the endpoints in the same stack and free a side |
| Passage through a shape | [Transit](via.md) with compatible entry and exit sides | Check the provider and both legs of the route |

## Horizontal skip

```text
group "App" across {
    a = component "A"
    b = component "B"
    c = component "C"
}
a -> c "Read"
```

A direct horizontal skip over B has no supported route. Change `across` to `down` to permit a vertical bypass, or move the declaration of B below C to make A and C neighbours.

## Three alternating bypasses

Stack A through F in alphabetical order. A → D, B → E and C → F each require the opposite side from both of the others. The stack has only two sides. Moving D directly after A removes one bypass.

A [ROUTE](../diagnostics/index.md#route) diagnostic can also mean the renderer exhausted its search for the current layout. Regroup the endpoints or change the label breaks. A larger width cannot resolve contradictory side requirements.
