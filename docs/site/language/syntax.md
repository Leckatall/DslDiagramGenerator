# Grammar, identifiers and strings

A diagram is a UTF-8 text file with one statement or key entry per line. Use LF or CRLF line endings. Spaces and tabs separate words. Indentation and blank lines have no effect. Put each closing brace on a separate line. The language has no comments, interpolation, includes or multiline strings.

## Statements

Square brackets below mark optional parts. A vertical bar separates alternatives. Quoted symbols are literal tokens.

```text
title     = "title" string
element   = id "=" kind string [ string [ string ] | [ string ] "type" string ] [ style ]
open      = kind string [ "across" | "down" ] [ style ] "{"
close     = "}"
message   = id ( "->" | "-->" ) id string [ "returns" string ] [ kind ] [ "via" id ] [ style ]
placement = id "under" id
key       = "key" "{" newline ( entry newline )+ "}"
entry     = ( "->" | "-->" ) [ kind ] [ style ] string | kind [ style ] string
style     = "@" id
kind      = id
id        = [A-Za-z_][A-Za-z0-9_]*
```

Only [elements](nodes.md) and [frames](frames.md) can occur inside frames. Write the optional [diagram title](titles.md), [key](keys.md), [messages](messages.md) and [placement constraints](../layout/under.md) at the outermost level. Messages and placements can refer to elements declared later. Every frame needs at least one child.

In a key, `newline` marks a line break and `+` means one or more entries. Put the label last.

## Identifiers

Identifiers are case-sensitive. `log_1` and `Log_1` name different elements. `1log` fails at the first character. Reserve `via`, `under`, `across` and `down`. `type`, `title`, `key` and `returns` can be identifiers.

An element ID must be unique throughout the file, even across separate frames. Two elements may have identical titles. A [kind](../configuration/kinds.md) belongs to a different namespace, so `component = component "API"` is valid with the starter settings.

## Quoting and escaping

Strings need double quotes and visible text. Use `\"` for a literal quote and `\\` for a backslash. Display trims and collapses runs of ordinary spaces.

:::{container} comparison

```{literalinclude} escape.diagram
:language: text
```

```{diagram}
:alt: Log displays Open followed by a quoted Windows path with one backslash.

log_1 = component "Log" "Open \"C:\\data\""
```

:::

The output contains one backslash before `data`. A single backslash followed by `d` would produce [ESCAPE](../diagnostics/index.md#escape). Control characters and line breaks are invalid inside strings.
