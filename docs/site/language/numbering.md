# Message numbering

Messages are unnumbered by default. Add `:numbered:` to a diagram whose steps the reader should follow in order.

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

Without the flag, the same source draws no prefixes.

:::{container} comparison

```{literalinclude} reply.diagram
:language: text
```

```{diagram}
:alt: Read and Result keep their directions without numeric prefixes.

group "App" across {
    a = component "Client"
    b = component "API"
}
a -> b "Read"
b -> a "Result" notification
```

:::

The renderer still uses the original ordinals for lane order. A prefix adds measured width, so a label can wrap differently with numbers on.

## Number a whole project

If most diagrams in a project are step-by-step, set `numbered = true` in its [settings](../configuration/settings.md#optional-settings). Mark the exceptions with `:unnumbered:`.

The command line takes `--numbered` or `--unnumbered`, and Python takes `numbered=True` or `False`. Each overrides the project for one render. Supplying both flags is an [OPTIONS](../diagnostics/index.md#options) error.
