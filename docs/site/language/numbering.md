# Message numbering

Only the order of message statements determines their numbers. The first message has ordinal 1. Moving a declaration changes the layout without renumbering messages. A [result](messages.md#result-on-the-same-arrow) has no number of its own.

## Numbered

:::{container} comparison

```{literalinclude} reply.diagram
:language: text
```

```{diagram}
:alt: Read is step 1 and Result is step 2.
:numbered:

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
b -> a "Result" notification
```

:::

## Unnumbered

:::{container} comparison

```{literalinclude} reply.diagram
:language: text
```

```{diagram}
:alt: Read and Result keep their directions without numeric prefixes.
:unnumbered:

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
b -> a "Result" notification
```

:::

`numbered = false` in the project hides the prefixes. The renderer still uses the original ordinals for lane order. Removing the prefix also removes its measured width, so a label can wrap differently.

Override the project with `--numbered` or `--unnumbered`, Python `numbered=True` or `False`, or the MyST flags `:numbered:` or `:unnumbered:`. Supplying both flags is an [OPTIONS](../diagnostics/index.md#options) error.
