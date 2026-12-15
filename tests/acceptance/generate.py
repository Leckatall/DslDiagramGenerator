"""F-scale (G18): a deterministic stack of N boxes in K nested frames with
alternating opposing messages and one transit, themed by fulfilment.toml.

Usage: python tests/acceptance/generate.py N [K]  (prints the diagram)
"""

from __future__ import annotations

import sys


def scale(n: int, k: int = 3) -> str:
    """Boxes ``b0..b{n-1}`` split evenly over ``k`` nested ``zone`` frames
    (the outermost is a ``site``); consecutive boxes exchange one message,
    alternating direction. A Hub frame above holds a gate and a courier;
    a root dispatcher below it assigns ``b0`` and ships to the courier
    through the gate (south to east)."""
    if n < 2 or not 1 <= k <= n:
        raise ValueError("need n >= 2 and 1 <= k <= n")
    per = -(-n // k)
    lines = ['site "Hub" across {', '    gate0 = gate "Dispatch"', '    out = vehicle "Courier"', "}",
             'desk0 = desk "Dispatcher"']
    for level in range(k):
        indent = "    " * level
        kind = "site" if level == 0 else "zone"
        style = " @cold" if level == k - 1 and k > 1 else ""
        lines.append(f'{indent}{kind} "Zone {level}" down{style} {{')
        for i in range(level * per, min(n, (level + 1) * per)):
            lines.append(f'{indent}    b{i} = worker "Step {i}"')
    for level in reversed(range(k)):
        lines.append("    " * level + "}")
    lines.append("")
    for i in range(n - 1):
        a, b = (i, i + 1) if i % 2 == 0 else (i + 1, i)
        kind = "" if i % 2 == 0 else " signal"
        lines.append(f'b{a} -> b{b} "hands over {i}"{kind}')
    lines.append('desk0 -> b0 "Assigns work"')
    lines.append('desk0 -> out "Ships" via gate0 @urgent')
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(scale(*map(int, sys.argv[1:])), end="")
