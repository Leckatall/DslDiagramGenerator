# Diagnostic codes and corrections

Start with the code and first location. File locations use one-based line and column numbers. A related location can identify an earlier declaration or a conflicting constraint. Host errors may name an option instead. MyST reports positions in the Markdown page.

The source edits below each start with a fresh copy of the [starter project](../quickstart.md), unless a different input is shown. Undo each edit before testing another.

```{literalinclude} ../gallery/core/starter.diagram
:language: text
:linenos:
```

A [key sample](../language/keys.md#matching-items) can repeat or match no item. If it looks unexpected, check the first matching declaration and the style name.

## Syntax and names

### SYNTAX

An identifier cannot start with a digit. Change `client` to `1client` on line 2. The first error is at **2:5**. Restore `client`. Check the [grammar](../language/syntax.md) for missing quotes, braces or incomplete statements.

Use `my_service` in a declaration such as `my_service = component "API"`. A hyphen can join two IDs in a [line without a head](../language/messages.md#lines-without-a-head). Keep `->` together when drawing an arrow.

Inside a key, write `"Links" {` to open a group. Include at least one entry and close the group before closing the key. A note or term takes no style.

### ESCAPE

Replace the title on line 2 with `"bad\q"`. The backslash at **2:28** starts an invalid escape. Write `"bad\\q"` to display a literal backslash before q.

### DUPLICATE

Append `server = component "Server"`. The second declaration at **9:1** conflicts with the ID on line 4. Change the new ID to `worker`. The two displayed titles can match.

### UNKNOWN

Change the destination on line 7 to `missing`. The reference at **7:11** has no declaration. Restore `server`. A missing named style, such as `@missing` on line 4, produces the same code. Restore `@highlight` or define the style.

A key entry also needs a defined style if it names one.

### KIND

Replace `component` on line 2 with `widget`. The alias at **2:14** is absent from `[kinds]`. Restore `component` or map `widget = "box"`. Also check that a named style applies to its target and that the provider supports the requested text fields.

### ROLE

Replace `component` on line 2 with `group`. At **2:14** the renderer finds a container where an element is required. Restore `component`, or use the [frame syntax](../language/frames.md) to enclose a node.

## Placement and routing

### ENDPOINT

Change the destination on line 8 to `server`. The message at **8:11** would return to its own source. Restore `client`. Both endpoints must be distinct ordinary nodes.

### TRANSIT

Append `via client` to line 7. The node at **7:38** cannot provide a passage. Remove the clause or refer to a configured [transit](../routing/via.md).

### PLACEMENT

In the [Data stack](../layout/under.md#invalid-child), `db under api` fails at **9:1** because Database follows Cache. Use `cache under api` to align the whole frame. Also check for competing anchors or an anchor in a later item.

### ROUTE

In the [horizontal skip example](../routing/limits.md#horizontal-skip), the message on line 6 cannot reach the far box through the middle one. Move the destination beside the source or use a down stack. Extra width cannot create a missing routing rule.

### WIDTH

Render the starter with `--width 360`. The drawing needs 366 px, a shortfall of 6 px reported at **1:1**. Add `--wrap-px 92` to produce [a 324 × 256 result](../gallery/core/starter.md#fit-the-same-words-into-360-pixels).

In a key, check the widest word and any term or sample before it. A [`down` group](../language/keys.md#grouping-entries) can set the label position from a different entry. The related location identifies that entry.

## Project and providers

### CONFIG

Set `width = 0` at **diagram.toml:1:1**. Restore a positive integer such as `480`. Also check for duplicate keys, invalid style values and [low contrast](../styling/contrast.md). A contrast warning permits output unless the policy is `"error"`.

### PROVIDER

Add `gate = "elbow.transit"` to `[kinds]` without enabling its entry point. The configuration identifies an unregistered provider. Add `--provider elbow` or remove the mapping. A missing or incompatible installed provider must be fixed before rendering.

### PLUGIN

A provider loaded successfully but failed during use. For example, a message provider returning a dash tuple of `(0, 4)` fails at the message using it. The [pulse example](../extensions/custom.md) uses the valid tuple `(2, 6)`. Disable the failing provider and remove its mappings, or correct its implementation.

### FONT

Set `regular = "fonts/Missing.ttf"` on line 4 of the starter TOML. Restore `"fonts/Lato-Regular.ttf"`. Check that both faces exist relative to the project file and match the configured family and weights.

### GLYPH

Replace the line 7 label with `"Sends ✓"`. At **7:25** the bundled regular face lacks U+2713. Use `"Sends OK"` instead, or select fonts that cover the required text.

Check the bold face for a key heading or term and the regular face for notes, meanings and labels.

## Host options and files

### ALT

Omitting alternative text or supplying only spaces fails the render. Provide a description such as `--alt "Client requests a result and Server replies"`. Pass that text as `alt` in Python or `:alt:` in MyST. A missing MyST description points to the directive's opening line.

### OPTIONS

`--wrap-px 0` is invalid. Use a positive value such as `--wrap-px 92`. Passing both `--numbered` and `--unnumbered` also fails. Choose one.

### IO

`dsl-diagram missing.diagram --alt "Request"` fails when the source cannot be read. Supply the existing `demo/starter.diagram` and check that the output directory is writable. A failure leaves any previous output intact.

## Failure handling

Check the [CLI exit status](../rendering/cli.md#exit-status), catch [DiagramError](../rendering/python.md) in Python, or set [diagram_on_error](../rendering/sphinx.md#build-settings) in Sphinx. Warnings appear in Python's `diagnostics`, on CLI stderr or in the Sphinx build log.
