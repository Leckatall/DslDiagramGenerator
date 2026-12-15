# Expected diagnostics

These are acceptance inputs for the [v1 contract](../spec.md).
Each row is an independent test. Locations are 1-based `line:column`.
Use [chess.toml](chess.toml), the enabled elbow provider, matching fonts and
a nonblank host alt unless the test changes one of them. Expect no SVG on failure.
Message wording may vary. Check the code, locations and actionable detail.

## Source and resolution

Start each edit with this file, named `small.diagram`.

```text
a = component "A"
b = component "B"
a -> b "go"
```

| Edit | Expected code and primary location | Detail |
| --- | --- | --- |
| Replace line 1 with `1a = component "A"` | `SYNTAX 1:1` | An ID starts with a letter or underscore. |
| Replace line 1 with `a = component "bad\q"` | `ESCAPE 1:19` | Point to the backslash. Only quote and backslash may be escaped. |
| Replace line 2 with `a = component "B"` | `DUPLICATE 2:1` | Cite the previous declaration at 1:1 and request a fresh ID. |
| Replace line 2 with `b = widget "B"` | `KIND 2:5` | Map a node kind or choose a known one. |
| Replace line 3 with `a -> b "go" bogus` | `KIND 3:13` | Unknown message kind. |
| Replace line 2 with `b = group "B"` | `ROLE 2:5` | A frame must open a block. |
| Replace line 3 with `a -> c "go"` | `UNKNOWN 3:6` | No declaration for c. Declare it or correct the reference. |
| Replace line 3 with `a -> a "go"` | `ENDPOINT 3:6` | Self edges are unsupported. |
| Replace line 2 with `b = port "B"` | `ENDPOINT 3:6` | Use b as a transit and supply an ordinary destination. |
| Replace line 3 with `a -> b "go" via a` | `TRANSIT 3:17` | The via target must expose a passage. |
| Append `a under b` | `PLACEMENT 4:1` | The anchor must be in an earlier root item. Cite b at 2:1. |
| Append `import "plugin"` | `SYNTAX 4:1` | No import statement. Do not load anything from source text. |

Positive controls are important. Move line 3 to the beginning and change both
titles to `"A"`. It still resolves to two distinct elements with a single
downward edge. Change the label to `"say \"hi\" at C:\\tmp"`. The decoded
text contains two quotes and one backslash. Replace a or b consistently with
an uppercase spelling and its references still work. Changing only the use
leaves an unresolved reference.

## Layout and source maps

* Give [opening.diagram](opening.diagram) a 691 px override. Expect
  `WIDTH opening.diagram:1:1`. The drawing measures 692 px, 1 px over
  the cap. Check the cap's origin and the related titles, anchors and
  limiting label at 19:20. Raise the cap to 692 or try the verified
  [wrap setting](../handbook/walkthrough.md#keep-the-original-words).
  With the [longer variant](long.svg), 691 already fits.
* Replace `adapter` on line 21 with `missing`. Expect
  `UNKNOWN opening.diagram:21:12`, or `UNKNOWN page.md:28:12` for the same
  edit inside [the first fence](page.md). With two additional spaces of
  directive indentation, the original page column becomes 14.
* Change line 17 to `adapter under explore`. The lower frames would overlap.
  Report `PLACEMENT opening.diagram:17:1` with the competing instruction on
  line 16. More width cannot separate equal centres. Restore the second anchor.
* Make the transit provider reject all west entries with a declared blocked
  corridor. Expect `ROUTE opening.diagram:21:1` with `e3`, the port declaration
  on line 7 and the blocked side. Distinguish this from an exception.

### Interleaving bypasses

As a positive control, render this as `cross.diagram`. Expect A → C on
the right and B → D on the left, with two clear labels and two heads.

```text
a = component "A"
b = component "B"
c = component "C"
d = component "D"
a -> c "first"
b -> d "second"
```

Now try `cycle.diagram`. Every pair needs opposite sides.

```text
a = component "A"
b = component "B"
c = component "C"
d = component "D"
e = component "E"
f = component "F"
a -> d "first"
b -> e "second"
c -> f "third"
```

Expect `ROUTE cycle.diagram:9:1` citing 7:1 and 8:1. More width cannot
give the stack a third side. Move the declaration of D just after A to
make the first pair adjacent. The other two can now use opposite sides.

## Project and host

| Mutation | Expected result |
| --- | --- |
| Omit the config file or give `--config` an unreadable path | `CONFIG` naming the selected path, CLI 2 |
| Set `width = 0` in [chess.toml](chess.toml) | `CONFIG chess.toml:1:1`, require a positive integer, CLI 2 |
| Repeat the `port` key on the following line | `CONFIG chess.toml:15:1`, cite 14:1, CLI 2 |
| Omit the provider allowlist with the original chess config | `PROVIDER chess.toml:14:9` at the quoted value, enable the installed entry or remove the mapping, CLI 2 |
| Request a missing entry, two packages claiming `elbow`, or API 2 | `PROVIDER` at the host's provider option with the requested name and reason, CLI 2 |
| Pass `--wrap-px 0` | `OPTIONS` at `--wrap-px`, CLI 2. A non-integer is also a usage error. |
| Return two passages for e4 in [Opening Explorer](opening.diagram) | `PLUGIN opening.diagram:22:1`, name `elbow.transit`, `route` and e4, cite line 7 |
| Return a conflict with no edges | `PLUGIN` from `route`. A declared blockage must identify a message through the port. |
| Throw while routing e3 or return a path outside the allocated port | `PLUGIN opening.diagram:21:1`, identify `elbow.transit` and `route`, CLI 1 |
| Remove the regular face | `FONT chess.toml:4:1`, name the required file, CLI 2 |
| Use a face missing the arrow in [board-move.diagram](board-move.diagram) | `GLYPH board-move.diagram:11:21`, identify U+2192 and face, CLI 1 |
| Delete the first alt option in [page.md](page.md) | `ALT page.md:3:1` at the directive, log a placeholder and fail a strict build |
| Pass both numbering flags | `OPTIONS` naming both options, CLI 2 |

For each content failure check the library exception, CLI stderr and nonzero
strict docs build against the same diagnostic. Retain any existing output file,
emit no SVG on stdout and do not install a partial replacement.

## Diagnose a theme

Use [the portable project](../authoring.md). Change one thing at a time.

| Change | Result and repair |
| --- | --- |
| Replace `@highlight` on Release with `@missing` | `UNKNOWN` on the reference. Restore the exact name. |
| Apply a label-only style to a job | `KIND`. Add a node property or move the style to a message. |
| Add a type to the gateway transit | `ROLE`. Keep just title and subtitle. A subtitle on a legacy provider without `content` gives `KIND`. |
| Use radius 33 or request geometry from a provider without `styles` | `CONFIG`. Check the nested TOML value, winning layer and provider capabilities. |
| Name a missing licence with embedded faces | `FONT`. Restore the file relative to the project and verify redistribution rights. |
| Set the light message label colour to white on white | `CONFIG` with a measured contrast ratio. Restore dark ink. |

See [host categories](../../tests/test_diagnostic_categories.py). For
contrast, `warn` (default) returns diagnostics and still writes the SVG
(CLI 0), `error` rejects it (CLI 2), `off` skips checking. Both warnings
and logged errors fail a strict Sphinx build. With the default `log`
policy the other fences can still render. For a stale picture check the
exit code and [dependencies](../handbook/output.md#what-sphinx-adds).
